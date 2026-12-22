r"""Portable, user-scoped Windows installer for the built-in Cinema 4D MCP Server.

Maxon's Cinema 4D MCP Server ships inside Cinema 4D 2026.4+ and needs no separate
plugin or Python runtime. This installer detects Cinema 4D, reads the local MCP
token from the preferences folder, and registers an HTTP MCP server in Codex
(config.toml + AGENTS.md). The user still enables Allow MCP Server inside Cinema 4D.
"""
import argparse
import ctypes
from ctypes import wintypes
import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import traceback

HERE = Path(__file__).resolve().parent
STAMP = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
SERVER_NAME = 'cinema4d'
DEFAULT_HOST = '127.0.0.1'
DEFAULT_PORT = 5556
MIN_C4D = (2026, 4)
BEGIN, END = '<!-- c4d-mcp-installer:start -->', '<!-- c4d-mcp-installer:end -->'
PREFS_DIR_RE = re.compile(r'^Maxon Cinema 4D (\d{4})(?:[._-].*)?$', re.I)
YEAR_RE = re.compile(r'(20\d{2})')
TOKEN_NAMES = ('token', 'token.txt', 'auth_token', 'mcp_token')
RULES = '''
## Cinema 4D MCP workflow (portable installer)
For every Cinema 4D task, use the cinema4d MCP server (Maxon's built-in Cinema 4D MCP Server). Cinema 4D must already be running with Allow MCP Server enabled before the client connects. Before modifying a scene, confirm Cinema 4D is reachable; if it is not reachable, ask the user to open the full Cinema 4D application and enable Edit > Preferences > MCP > Allow MCP Server instead of editing .c4d files by other means. Preserve existing scene contents, including unsaved work. Save results as a separate copy unless the user requests overwriting. Never discard unsaved work or close user-owned Cinema 4D sessions. Prefer native Cinema 4D tools; use exec_python only when a native tool cannot do the job and Python is enabled in the MCP security preferences.
'''


# ---------------------------------------------------------------- paths
def c4d_mcp_root():
    return Path(os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData/Local'))) / 'C4DMCP'


def metadata_path():
    return c4d_mcp_root() / 'installed.json'


def codex_home():
    return Path(os.environ.get('CODEX_HOME', str(Path.home() / '.codex')))


def maxon_prefs_root():
    if os.environ.get('C4D_PREFS_ROOT'):
        return Path(os.environ['C4D_PREFS_ROOT'])
    appdata = os.environ.get('APPDATA')
    return (Path(appdata) if appdata else Path.home() / 'AppData/Roaming') / 'Maxon'


def backup(path, dry=False):
    if path.exists():
        copy = path.with_name(path.name + '.before-c4d-mcp-' + STAMP + '.bak')
        if dry:
            print('  [dry-run] would back up:', path)
        else:
            shutil.copy2(path, copy)
            print('  Backup:', copy)


def mask_token(token):
    token = token or ''
    if len(token) <= 4:
        return '****'
    return '****' + token[-4:]


def read_metadata():
    try:
        return json.loads(metadata_path().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def write_metadata(data, dry=False):
    path = metadata_path()
    text = json.dumps(data, indent=2) + '\n'
    old = path.read_text(encoding='utf-8') if path.is_file() else None
    if old == text:
        print('  OK (unchanged): install record', path)
        return
    print('  ' + ('[dry-run] would update: ' if dry else 'Update: ') + 'install record', path)
    if not dry:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')


# ---------------------------------------------------------------- Cinema 4D detection
def windows_file_version(path):
    try:
        size = ctypes.windll.version.GetFileVersionInfoSizeW(str(path), None)
        if not size:
            return None
        buf = ctypes.create_string_buffer(size)
        if not ctypes.windll.version.GetFileVersionInfoW(str(path), 0, size, buf):
            return None
        ptr = ctypes.c_void_p()
        length = wintypes.UINT()
        if not ctypes.windll.version.VerQueryValueW(buf, '\\', ctypes.byref(ptr), ctypes.byref(length)):
            return None

        class VS_FIXEDFILEINFO(ctypes.Structure):
            _fields_ = [
                ('dwSignature', wintypes.DWORD),
                ('dwStrucVersion', wintypes.DWORD),
                ('dwFileVersionMS', wintypes.DWORD),
                ('dwFileVersionLS', wintypes.DWORD),
                ('dwProductVersionMS', wintypes.DWORD),
                ('dwProductVersionLS', wintypes.DWORD),
                ('dwFileFlagsMask', wintypes.DWORD),
                ('dwFileFlags', wintypes.DWORD),
                ('dwFileOS', wintypes.DWORD),
                ('dwFileType', wintypes.DWORD),
                ('dwFileSubtype', wintypes.DWORD),
                ('dwFileDateMS', wintypes.DWORD),
                ('dwFileDateLS', wintypes.DWORD),
            ]

        info = ctypes.cast(ptr, ctypes.POINTER(VS_FIXEDFILEINFO)).contents
        major = info.dwFileVersionMS >> 16
        minor = info.dwFileVersionMS & 0xFFFF
        patch = info.dwFileVersionLS >> 16
        return (major, minor, patch)
    except (AttributeError, OSError, ValueError):
        return None


def normalize_c4d_version(raw, folder_name=''):
    """Return (year, minor) comparable with MIN_C4D."""
    year = 0
    m = YEAR_RE.search(folder_name or '')
    if m:
        year = int(m.group(1))
    if raw:
        major, minor, _patch = raw
        if major >= 2026:
            return (major, minor)
        if major >= 26:
            return (2000 + major, minor)
        if year:
            return (year, minor if major in (0, year) else minor)
    if year:
        return (year, 0)
    return (0, 0)


def version_ok(ver):
    return ver >= MIN_C4D or (ver[0] > MIN_C4D[0])


def cinema4d_exe_in(folder):
    for name in ('Cinema 4D.exe', 'Cinema 4D.EXE'):
        exe = Path(folder) / name
        if exe.is_file():
            return exe
    return None


def candidate_install_roots():
    roots = []
    for key in ('ProgramFiles', 'ProgramW6432', 'ProgramFiles(x86)'):
        if os.environ.get(key):
            roots.append(Path(os.environ[key]))
    extra = os.environ.get('C4D_INSTALL_ROOT')
    if extra:
        roots.append(Path(extra))
    seen, out = set(), []
    for root in roots:
        resolved = root.resolve() if root.exists() else root
        if resolved not in seen:
            seen.add(resolved)
            out.append(root)
    return out


def registry_installs():
    found = []
    try:
        import winreg
    except ImportError:
        return found
    keys = [
        (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall'),
        (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall'),
        (winreg.HKEY_CURRENT_USER, r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall'),
    ]
    for hive, path in keys:
        try:
            with winreg.OpenKey(hive, path) as root:
                for i in range(winreg.QueryInfoKey(root)[0]):
                    try:
                        name = winreg.EnumKey(root, i)
                        with winreg.OpenKey(root, name) as item:
                            display = str(winreg.QueryValueEx(item, 'DisplayName')[0])
                            if 'cinema 4d' not in display.lower():
                                continue
                            loc = ''
                            for value in ('InstallLocation', 'InstallDir', 'DisplayIcon'):
                                try:
                                    loc = str(winreg.QueryValueEx(item, value)[0])
                                    if loc:
                                        break
                                except OSError:
                                    continue
                            if not loc:
                                continue
                            loc_path = Path(loc.strip('"').split(',')[0])
                            folder = loc_path if loc_path.is_dir() else loc_path.parent
                            exe = cinema4d_exe_in(folder)
                            if exe:
                                found.append(exe)
                    except OSError:
                        continue
        except OSError:
            continue
    return found


def detect_c4d_installs():
    """[(version, exe)] for Cinema 4D 2026.4+, newest first."""
    found = {}
    custom = os.environ.get('C4D_EXE')
    candidates = []
    if custom and Path(custom).is_file():
        candidates.append(Path(custom))
    for root in candidate_install_roots():
        if not root.is_dir():
            continue
        for pattern in ('Maxon Cinema 4D *', 'Cinema 4D *', 'Maxon/Cinema 4D *', 'Maxon/Maxon Cinema 4D *'):
            for folder in root.glob(pattern):
                exe = cinema4d_exe_in(folder)
                if exe:
                    candidates.append(exe)
    candidates.extend(registry_installs())
    skipped = []
    for exe in candidates:
        raw = windows_file_version(exe)
        ver = normalize_c4d_version(raw, exe.parent.name)
        if ver[0] >= 2026 and ver[1] == 0 and raw is None:
            print('  NOTE: could not read the file version of', exe, '- accepting folder year', ver[0],
                  '(MCP requires Cinema 4D 2026.4 or later).')
            ver = (ver[0], 4 if ver[0] == 2026 else ver[1])
        if version_ok(ver) or ver[0] > 2026:
            found[ver] = exe
        else:
            skipped.append((ver, exe))
    if skipped and not found:
        for ver, exe in skipped:
            print('  Found unsupported Cinema 4D', f'{ver[0]}.{ver[1]}', exe)
    return sorted(found.items(), reverse=True)


def is_agent_prefs(path):
    return path.name.lower().endswith('_m')


def detect_prefs_dirs():
    """Cinema 4D preference folders that can hold the MCP token (agent *_m folders excluded)."""
    custom = os.environ.get('C4D_PREFS')
    if custom:
        path = Path(custom)
        return [path] if path.is_dir() else []
    root = maxon_prefs_root()
    found = []
    if root.is_dir():
        for child in root.iterdir():
            if child.is_dir() and PREFS_DIR_RE.match(child.name) and not is_agent_prefs(child):
                found.append(child)
    def sort_key(path):
        m = PREFS_DIR_RE.match(path.name)
        year = int(m.group(1)) if m else 0
        token = token_file(path)
        stamp = token.stat().st_mtime if token and token.is_file() else path.stat().st_mtime
        return (year, 1 if token and token.is_file() else 0, stamp)
    return sorted(found, key=sort_key, reverse=True)


def mcp_dir(prefs):
    return Path(prefs) / 'prefs' / 'mcp'


def token_file(prefs):
    folder = mcp_dir(prefs)
    if not folder.is_dir():
        return None
    for name in TOKEN_NAMES:
        path = folder / name
        if path.is_file():
            return path
    extras = sorted(p for p in folder.iterdir() if p.is_file() and 'token' in p.name.lower())
    return extras[0] if extras else None


def read_token(prefs=None):
    env = os.environ.get('C4D_MCP_TOKEN')
    if env and env.strip():
        return env.strip(), None
    dirs = [Path(prefs)] if prefs else detect_prefs_dirs()
    for folder in dirs:
        path = token_file(folder)
        if not path:
            continue
        try:
            text = path.read_text(encoding='utf-8-sig').strip()
        except OSError:
            continue
        if text:
            return text.splitlines()[0].strip(), path
    return None, None


def port_from_url(url):
    m = re.search(r':(\d+)(?:/|$)', url or '')
    return int(m.group(1)) if m else None


def read_port_from_mcp_dir(prefs):
    folder = mcp_dir(prefs)
    if not folder.is_dir():
        return None
    for path in sorted(folder.iterdir()):
        if not path.is_file() or path.stat().st_size > 65536:
            continue
        if path.name.lower() in TOKEN_NAMES or 'token' in path.name.lower():
            continue
        try:
            text = path.read_text(encoding='utf-8-sig', errors='replace')
        except OSError:
            continue
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        if isinstance(data, dict):
            for key in ('port', 'Port', 'mcp_port', 'MCPADAPTERPREFS_PORT'):
                if key in data:
                    try:
                        port = int(data[key])
                    except (TypeError, ValueError):
                        continue
                    if 1 <= port <= 65535:
                        return port
        m = re.search(r'(?i)\bport\b\s*[:=]\s*(\d{2,5})', text)
        if m:
            port = int(m.group(1))
            if 1 <= port <= 65535:
                return port
    return None


def configured_endpoint(home=None):
    host, port, url = DEFAULT_HOST, DEFAULT_PORT, None
    env_host, env_port = os.environ.get('C4D_MCP_HOST'), os.environ.get('C4D_MCP_PORT')
    home = home or codex_home()
    try:
        server = tomllib.loads((home / 'config.toml').read_text(encoding='utf-8-sig')).get('mcp_servers', {}).get(SERVER_NAME, {})
        url = server.get('url')
        parsed_port = port_from_url(url)
        if parsed_port:
            port = parsed_port
        m = re.match(r'https?://([^/:]+)', url or '')
        if m:
            host = m.group(1)
    except (OSError, ValueError):
        pass
    if env_host:
        host = env_host
    if env_port:
        try:
            port = int(env_port)
        except ValueError:
            print(f'WARNING: invalid C4D_MCP_PORT {env_port!r}; using {port}.')
    return host, port, url


def detect_port(prefs_dirs, home=None):
    env_port = os.environ.get('C4D_MCP_PORT')
    if env_port:
        try:
            return int(env_port)
        except ValueError:
            print(f'WARNING: invalid C4D_MCP_PORT {env_port!r}.')
    for prefs in prefs_dirs:
        port = read_port_from_mcp_dir(prefs)
        if port:
            return port
    _host, port, url = configured_endpoint(home)
    if url:
        return port
    return DEFAULT_PORT


def endpoint_url(host, port):
    return f'http://{host}:{port}/mcp'


# ---------------------------------------------------------------- Codex
def write_if_changed(path, text, dry, label):
    raw = path.read_bytes() if path.exists() else None
    old = raw.decode('utf-8-sig') if raw is not None else None
    if old == text:
        print('  OK (unchanged):', label, path)
        return False
    print('  ' + ('[dry-run] would update: ' if dry else 'Update: ') + label, path)
    if not dry:
        path.parent.mkdir(parents=True, exist_ok=True)
        backup(path, dry)
        path.write_text(text, encoding='utf-8', newline='')
    return True


def standard_block(url, token):
    return (
        f'\n[mcp_servers.{SERVER_NAME}]\n'
        f'url = {json.dumps(url)}\n'
        f'http_headers = {{ "Authorization" = {json.dumps("Bearer " + token)} }}\n'
        'startup_timeout_sec = 60\n'
        'tool_timeout_sec = 180\n'
    )


def current_auth_header(server):
    headers = server.get('http_headers') or {}
    if isinstance(headers, dict):
        for key, value in headers.items():
            if str(key).lower() == 'authorization':
                return str(value)
    return None


def refresh_codex(url, token, home, dry, fresh=False):
    """Register/refresh [mcp_servers.cinema4d]. Other servers and custom keys are preserved.

    fresh=True (install): rewrite our own table with the standard values.
    fresh=False (update): fix url / Authorization; keep timeouts and custom keys.
    """
    target = home / 'config.toml'
    old = target.read_text(encoding='utf-8-sig') if target.exists() else ''
    data = tomllib.loads(old)
    servers = data.get('mcp_servers', {})
    server = servers.get(SERVER_NAME)
    want_header = 'Bearer ' + token
    if server is None:
        new = old.rstrip() + '\n' + standard_block(url, token)
    elif fresh:
        pattern = rf'(?ms)^\[mcp_servers\.{SERVER_NAME}(?:\.[^\]\r\n]+)?\][^\r\n]*\r?\n.*?(?=^\[|\Z)'
        new = re.sub(pattern, '', old).rstrip() + '\n' + standard_block(url, token)
    else:
        new = old
        header = rf'(?ms)^\[mcp_servers\.{SERVER_NAME}\][^\r\n]*\r?\n.*?(?=^\[|\Z)'
        m = re.search(header, new)
        needs_url = server.get('url') != url
        needs_auth = current_auth_header(server) != want_header
        if (needs_url or needs_auth) and not m:
            print(f'  WARNING: could not locate [mcp_servers.{SERVER_NAME}] table (inline/dotted form?); left unchanged.')
        elif m and (needs_url or needs_auth):
            fixed = m.group(0)
            if needs_url:
                if re.search(r'(?m)^url\s*=', fixed):
                    fixed = re.sub(r'(?m)^url\s*=\s*[^\r\n]*', lambda _: 'url = ' + json.dumps(url), fixed, count=1)
                else:
                    fixed = fixed.rstrip('\r\n') + '\nurl = ' + json.dumps(url) + '\n'
            if needs_auth:
                header_line = 'http_headers = { "Authorization" = ' + json.dumps(want_header) + ' }'
                if re.search(r'(?m)^http_headers\s*=\s*\{[^}\r\n]*\}', fixed):
                    fixed = re.sub(r'(?m)^http_headers\s*=\s*\{[^}\r\n]*\}', lambda _: header_line, fixed, count=1)
                elif not re.search(r'(?m)^http_headers\s*=', fixed):
                    # drop a nested [mcp_servers.cinema4d.http_headers] table if present
                    nested = rf'(?ms)^\[mcp_servers\.{SERVER_NAME}\.http_headers\][^\r\n]*\r?\n.*?(?=^\[|\Z)'
                    new = re.sub(nested, '', new)
                    m = re.search(header, new)
                    fixed = m.group(0) if m else fixed
                    fixed = fixed.rstrip('\r\n') + '\n' + header_line + '\n'
                else:
                    print('  WARNING: multi-line http_headers in [mcp_servers.cinema4d]; headers left unchanged.')
            if m:
                new = new[:m.start()] + fixed + new[m.end():]
        # timeouts and other keys are preserved verbatim.
    parsed = tomllib.loads(new)
    for key, value in data.items():
        if key != 'mcp_servers':
            assert parsed.get(key) == value, 'unrelated top-level config changed'
    for name, value in servers.items():
        if name != SERVER_NAME:
            assert parsed['mcp_servers'].get(name) == value, f'other MCP server changed: {name}'
    assert parsed['mcp_servers'][SERVER_NAME]['url'] == url
    write_if_changed(target, new, dry, 'Codex config')

    agents = home / 'AGENTS.md'
    text = agents.read_text(encoding='utf-8-sig') if agents.exists() else ''
    stripped = re.sub(re.escape(BEGIN) + r'.*?' + re.escape(END), '', text, flags=re.S).rstrip()
    write_if_changed(agents, (stripped + '\n\n' if stripped else '') + BEGIN + '\n' + RULES + '\n' + END + '\n', dry, 'Codex AGENTS.md rules')


def sanity(installs, prefs_dirs, token, token_path, url, home):
    ok = True
    print('  Cinema 4D:', ', '.join(f'{v[0]}.{v[1]} ({exe})' for v, exe in installs) or 'none')
    if not installs:
        ok = False
    print('  Preferences:', ', '.join(str(p) for p in prefs_dirs) or 'none')
    if token:
        print('  Token file:', token_path or '(C4D_MCP_TOKEN)', 'ending', mask_token(token))
    else:
        print('  Token file: MISSING (start Cinema 4D once so it can create the token)')
        ok = False
    try:
        cfg = tomllib.loads((home / 'config.toml').read_text(encoding='utf-8-sig'))
        server = cfg.get('mcp_servers', {}).get(SERVER_NAME, {})
        state = 'OK' if server.get('url') == url and current_auth_header(server) == 'Bearer ' + (token or '') else 'MISMATCH'
        print('  Codex cinema4d:', state, home / 'config.toml')
        ok &= state == 'OK'
    except (OSError, ValueError) as e:
        print('  Codex cinema4d: unreadable', e)
        ok = False
    agents = home / 'AGENTS.md'
    text = agents.read_text(encoding='utf-8-sig') if agents.is_file() else ''
    print('  Codex AGENTS.md rules:', 'OK' if text.count(BEGIN) == 1 else 'MISSING')
    ok &= text.count(BEGIN) == 1
    return bool(ok)


def configure_all(dry=False, fresh=True):
    installs = detect_c4d_installs()
    prefs_dirs = detect_prefs_dirs()
    print('Detected Cinema 4D installations:', ', '.join(f'{v[0]}.{v[1]} ({e})' for v, e in installs) or 'none')
    print('Cinema 4D preferences:', maxon_prefs_root())
    token, token_path = read_token()
    host = os.environ.get('C4D_MCP_HOST') or DEFAULT_HOST
    port = detect_port(prefs_dirs)
    url = endpoint_url(host, port)
    print('MCP endpoint:', url)
    if token:
        print('Auth token:', mask_token(token), 'from', token_path or 'C4D_MCP_TOKEN')
    else:
        print('Auth token: not found')
    print('\n== Codex configuration ==')
    if not token:
        print('  WARNING: no MCP token yet. Start Cinema 4D 2026.4+ once, then rerun this script.')
        return installs, prefs_dirs, token, token_path, url, False
    refresh_codex(url, token, codex_home(), dry, fresh=fresh)
    meta = {
        'server': SERVER_NAME,
        'url': url,
        'host': host,
        'port': port,
        'prefs': str(token_path.parent.parent.parent) if token_path else (str(prefs_dirs[0]) if prefs_dirs else ''),
        'token_file': str(token_path) if token_path else '',
        'c4d_exe': str(installs[0][1]) if installs else '',
        'c4d_version': f'{installs[0][0][0]}.{installs[0][0][1]}' if installs else '',
        'installed_at': datetime.datetime.now().isoformat(timespec='seconds'),
    }
    write_metadata(meta, dry)
    return installs, prefs_dirs, token, token_path, url, True


NEXT_STEPS = '''
Next steps:
1. Start the full Cinema 4D application (not Commandline / c4dpy / Team Render / Lite).
2. Edit > Preferences > MCP > SERVER: enable Allow MCP Server and confirm the warning.
3. Fully quit Codex (including background processes) and start it again, with Cinema 4D still open.
4. Run check_connection.bat. The check does not modify the scene.
Cinema 4D must be running before Codex starts; otherwise Codex may give up after about 20 seconds.
'''


def main():
    parser = argparse.ArgumentParser(description='Configure the built-in Cinema 4D MCP Server for Codex on Windows.')
    parser.add_argument('--self-test', action='store_true', help='Test config generation in a temporary directory only')
    parser.add_argument('--dry-run', action='store_true', help='Preview the config steps without changing files')
    parser.add_argument('--no-pause', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    if os.name != 'nt':
        raise RuntimeError('This installer targets Windows.')
    installs = detect_c4d_installs()
    if not installs:
        raise RuntimeError('No Cinema 4D 2026.4+ found. Install Cinema 4D 2026.4 or later, or set C4D_EXE to Cinema 4D.exe.')
    if args.dry_run:
        print('[dry-run] Cinema 4D:', ', '.join(str(exe) for _v, exe in installs))
        configure_all(dry=True, fresh=True)
        print('\nDRY RUN: nothing was modified.')
        return 0
    _installs, prefs_dirs, token, token_path, url, configured = configure_all(dry=False, fresh=True)
    print('\n== Sanity check ==')
    ok = configured and sanity(installs, prefs_dirs, token, token_path, url, codex_home())
    print('\n' + ('SUCCESS.' if ok else 'FINISHED WITH WARNINGS (see sanity check above).') +
          ' Enable Allow MCP Server in Cinema 4D, then restart Codex.')
    print(NEXT_STEPS)
    print('Install record:', metadata_path())
    print('You can move/delete the extracted installer after setup. Do not share the Cinema 4D preferences folder or Codex config.toml; they contain the MCP token.')
    return 0 if ok else 1


def self_test():
    with tempfile.TemporaryDirectory(prefix='c4d-mcp-installer-test-') as temp:
        root = Path(temp)
        prefs = root / 'Maxon' / 'Maxon Cinema 4D 2026_TESTHASH'
        mcp = prefs / 'prefs' / 'mcp'
        mcp.mkdir(parents=True)
        (mcp / 'token').write_text('secret-token-xyz9\n', encoding='utf-8')
        (mcp / 'settings.json').write_text('{"port": 5556}\n', encoding='utf-8')
        agent = root / 'Maxon' / 'Maxon Cinema 4D 2026_TESTHASH_m' / 'prefs' / 'mcp'
        agent.mkdir(parents=True)
        (agent / 'token').write_text('agent-token-should-be-ignored\n', encoding='utf-8')
        os.environ['C4D_PREFS_ROOT'] = str(root / 'Maxon')
        os.environ.pop('C4D_PREFS', None)
        os.environ.pop('C4D_MCP_TOKEN', None)
        os.environ.pop('C4D_MCP_PORT', None)
        dirs = detect_prefs_dirs()
        assert dirs and dirs[0] == prefs, dirs
        token, path = read_token()
        assert token == 'secret-token-xyz9' and path == mcp / 'token'
        assert detect_port(dirs) == 5556
        assert mask_token(token) == '****xyz9'
        assert normalize_c4d_version((2026, 4, 0), 'Maxon Cinema 4D 2026') == (2026, 4)
        assert normalize_c4d_version((26, 4, 1), 'Cinema 4D 2026') == (2026, 4)
        assert version_ok((2026, 4)) and not version_ok((2026, 3)) and version_ok((2027, 0))
        codex = root / 'codex'
        codex.mkdir()
        fixture = ('model = "keep-me"\n[mcp_servers.fxhoudini]\ncommand = "C:\\\\fx\\\\python.exe"\nargs = ["-m", "fxhoudinimcp"]\n'
                   '[mcp_servers.blender]\ncommand = "b"\nargs = ["-m", "blender_mcp"]\n'
                   '[mcp_servers.maya]\ncommand = "m"\nargs = ["maya_mcp_server.py"]\n'
                   '[projects."test"]\ntrust_level = "trusted"\n')
        (codex / 'config.toml').write_text(fixture)
        (codex / 'AGENTS.md').write_text('<!-- houdini-mcp-installer:start -->\nHoudini rules\n<!-- houdini-mcp-installer:end -->\n'
                                         '<!-- blender-mcp-installer:start -->\nBlender rules\n<!-- blender-mcp-installer:end -->\n'
                                         '<!-- maya-mcp-installer:start -->\nMaya rules\n<!-- maya-mcp-installer:end -->\n')
        url = endpoint_url(DEFAULT_HOST, 5556)
        refresh_codex(url, token, codex, True, fresh=True)
        assert (codex / 'config.toml').read_text() == fixture, 'dry-run modified codex config'
        for _ in range(2):
            refresh_codex(url, token, codex, False, fresh=True)
        cfg = tomllib.loads((codex / 'config.toml').read_text())
        assert cfg['model'] == 'keep-me' and cfg['projects']['test']['trust_level'] == 'trusted'
        assert cfg['mcp_servers']['fxhoudini']['command'] == 'C:\\fx\\python.exe'
        assert cfg['mcp_servers']['blender']['command'] == 'b' and cfg['mcp_servers']['maya']['command'] == 'm'
        assert cfg['mcp_servers'][SERVER_NAME]['url'] == url
        assert cfg['mcp_servers'][SERVER_NAME]['http_headers']['Authorization'] == 'Bearer secret-token-xyz9'
        agents = (codex / 'AGENTS.md').read_text()
        assert agents.count(BEGIN) == 1 and 'Houdini rules' in agents and 'Blender rules' in agents and 'Maya rules' in agents
        # token rotation / custom timeouts preserved on update
        text = (codex / 'config.toml').read_text().replace('startup_timeout_sec = 60', 'startup_timeout_sec = 90')
        (codex / 'config.toml').write_text(text)
        refresh_codex(endpoint_url(DEFAULT_HOST, 5600), 'rotated-token-abcd', codex, False, fresh=False)
        cfg = tomllib.loads((codex / 'config.toml').read_text())
        server = cfg['mcp_servers'][SERVER_NAME]
        assert server['url'] == 'http://127.0.0.1:5600/mcp'
        assert server['http_headers']['Authorization'] == 'Bearer rotated-token-abcd'
        assert server['startup_timeout_sec'] == 90
        assert list(codex.glob('*.bak')), 'backup missing'
        print('SELF TEST PASSED: prefs/token discovery, agent folder ignored, Codex HTTP registration, other MCP servers kept, token/port refresh, rules block once.')


if __name__ == '__main__':
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception:
        report = traceback.format_exc()
        print(report)
        try:
            with (HERE / 'install.log').open('a', encoding='utf-8') as log:
                log.write(datetime.datetime.now().isoformat() + '\n' + report + '\n')
        finally:
            sys.exit(1)
