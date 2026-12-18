r"""Portable, user-scoped Windows installer for MayaMCP (PatrickPalmer/MayaMCP).

PatrickPalmer/MayaMCP is not published on PyPI: it is a GitHub source project
(src/maya_mcp_server.py + src/mayatools, requirements: mcp). This installer downloads the
GitHub source archive into %LOCALAPPDATA%\MayaMCP\app, creates the venv
%LOCALAPPDATA%\MayaMCP\runtime and installs the dependencies there (mcp<2, because the
server imports mcp.server.fastmcp which was removed in mcp 2.x). The installed commit is
recorded in %LOCALAPPDATA%\MayaMCP\installed.json.
"""
import argparse
import ast
import datetime
import hashlib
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
import urllib.request
import zipfile

HERE = Path(__file__).resolve().parent
STAMP = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
REPO = 'PatrickPalmer/MayaMCP'
DEFAULT_REF = 'main'
GITHUB_API = 'https://api.github.com/repos/' + REPO
CODELOAD = 'https://codeload.github.com/' + REPO + '/zip/'
PYPI = 'https://pypi.org/simple'
MIRROR = 'https://pypi.tuna.tsinghua.edu.cn/simple'
MCP_SPEC = 'mcp<2'                   # MayaMCP imports mcp.server.fastmcp (removed in mcp 2.x)
DEFAULT_COMMAND_PORT = 50007        # hard-coded in upstream src/maya_mcp_server.py
SERVER_NAME = 'maya'
BEGIN, END = '<!-- maya-mcp-installer:start -->', '<!-- maya-mcp-installer:end -->'
HOOK_BEGIN, HOOK_END = '# >>> maya-mcp-installer:start', '# <<< maya-mcp-installer:end'
MIN_HOOK_MAYA = 2022                # Maya 2022+ ships Python 3; older versions run Python 2 userSetup.py
REF_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._/-]{0,120}$')
SHA_RE = re.compile(r'^[0-9a-f]{7,40}$')
RULES = '''
## Maya MCP workflow (portable installer)
For every Autodesk Maya task, use the maya MCP server (PatrickPalmer/MayaMCP). It talks to Maya through Maya's MEL command port on 127.0.0.1:50007, which the installer opens from userSetup.py when Maya starts. Before modifying a scene, confirm Maya is reachable (e.g. list_objects_by_type); if it is not reachable, ask the user to open Maya (and, on the first command of a session, to click "Allow All" in the Maya security warning) instead of editing .ma/.mb files by other means. Preserve existing scene contents, including unsaved work. Save results as a separate copy unless the user requests overwriting. Never discard unsaved work or close user-owned Maya sessions.
'''


# ---------------------------------------------------------------- paths
def maya_mcp_root():
    return Path(os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData/Local'))) / 'MayaMCP'


def runtime_dir():
    return maya_mcp_root() / 'runtime'


def app_dir():
    return maya_mcp_root() / 'app'


def server_script():
    return app_dir() / 'src' / 'maya_mcp_server.py'


def metadata_path():
    return maya_mcp_root() / 'installed.json'


def codex_home():
    return Path(os.environ.get('CODEX_HOME', str(Path.home() / '.codex')))


def maya_user_base():
    """Maya user folder: MAYA_APP_DIR, else Documents\\maya (OneDrive-redirected Documents included)."""
    if os.environ.get('MAYA_APP_DIR'):
        return Path(os.environ['MAYA_APP_DIR'])
    profile = Path(os.environ.get('USERPROFILE', str(Path.home())))
    candidates = [profile / 'Documents' / 'maya']
    for key in ('OneDrive', 'OneDriveConsumer', 'OneDriveCommercial'):
        if os.environ.get(key):
            candidates.append(Path(os.environ[key]) / 'Documents' / 'maya')
    for cand in candidates:
        if cand.is_dir():
            return cand
    return candidates[0]


def detect_maya_installs():
    """{year: maya.exe} for installed Autodesk Maya versions."""
    found = {}
    roots = [Path(os.environ[k]) / 'Autodesk' for k in ('ProgramFiles', 'ProgramFiles(x86)') if os.environ.get(k)]
    for root in roots:
        for cand in (sorted(root.glob('Maya*')) if root.is_dir() else []):
            m = re.fullmatch(r'Maya(\d{4})', cand.name)
            if m and (cand / 'bin' / 'maya.exe').is_file():
                found[int(m.group(1))] = cand / 'bin' / 'maya.exe'
    return dict(sorted(found.items(), reverse=True))


def hook_targets(installs=None):
    """[(label, userSetup.py path)] for Maya 2022+ user script folders (existing or installed versions)
    plus the shared Documents\\maya\\scripts folder when it already exists."""
    base = maya_user_base()
    years = set()
    if base.is_dir():
        for child in base.iterdir():
            if child.is_dir() and re.fullmatch(r'\d{4}', child.name) and int(child.name) >= MIN_HOOK_MAYA:
                years.add(int(child.name))
    for year in (installs if installs is not None else detect_maya_installs()):
        if year >= MIN_HOOK_MAYA:
            years.add(year)
    targets = [(f'Maya {y}', base / str(y) / 'scripts' / 'userSetup.py') for y in sorted(years, reverse=True)]
    if (base / 'scripts').is_dir():
        targets.append(('Maya shared scripts', base / 'scripts' / 'userSetup.py'))
    return targets


# ---------------------------------------------------------------- helpers
def backup(path, dry=False):
    if path.exists():
        copy = path.with_name(path.name + '.before-maya-mcp-' + STAMP + '.bak')
        if dry:
            print('  [dry-run] would back up:', path)
        else:
            shutil.copy2(path, copy)
            print('  Backup:', copy)


def run(args, **kw):
    print('Running:', ' '.join(map(str, args)))
    subprocess.run(list(map(str, args)), check=True, **kw)


def dist_version(python, name):
    code = 'import importlib.metadata as m,sys\ntry:\n print(m.version(sys.argv[1]))\nexcept m.PackageNotFoundError:\n print("not installed")'
    p = subprocess.run([str(python), '-c', code, name], capture_output=True, text=True, encoding='utf-8', errors='replace')
    return p.stdout.strip() or 'unknown'


def valid_ref(ref):
    return bool(ref) and bool(REF_RE.match(ref)) and '..' not in ref and '//' not in ref and not ref.endswith('/')


def read_metadata():
    try:
        return json.loads(metadata_path().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def source_version(src_root):
    """__version__ from src/maya_mcp_server.py (upstream hard-codes it; README says v0.2.0)."""
    try:
        m = re.search(r'^__version__\s*=\s*["\']([^"\']+)', (Path(src_root) / 'src' / 'maya_mcp_server.py').read_text(encoding='utf-8', errors='replace'), re.M)
        return m.group(1) if m else 'unknown'
    except OSError:
        return 'not installed'


def installed_label():
    meta = read_metadata()
    ver = source_version(app_dir())
    if not server_script().is_file():
        return 'not installed', meta
    commit = meta.get('commit') or 'unknown commit'
    return f"{ver} (ref {meta.get('ref', '?')}, commit {str(commit)[:12]})", meta


def http_get(url, timeout=30):
    req = urllib.request.Request(url, headers={'User-Agent': 'maya-mcp-installer'})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def latest_commit(ref=DEFAULT_REF):
    """(sha, date) of the head of ref on GitHub, or None when unreachable."""
    try:
        data = json.loads(http_get(f'{GITHUB_API}/commits/{ref}', timeout=15))
        return data['sha'], data['commit']['committer']['date']
    except Exception:
        return None


def offline_requested(flag):
    return flag or os.environ.get('MAYAMCP_OFFLINE') == '1'


def local_source_zip():
    """Optional bundled source archive in the installer folder (offline use)."""
    for name in ('MayaMCP.zip', 'MayaMCP-main.zip', 'repo.zip'):
        if (HERE / name).is_file():
            return HERE / name
    zips = sorted(HERE.glob('MayaMCP-*.zip')) + sorted((HERE / 'repo').glob('*.zip') if (HERE / 'repo').is_dir() else [])
    return zips[0] if zips else None


def fetch_source(ref, offline):
    """Return (zip_bytes, origin). Online: codeload.github.com; offline: bundled zip."""
    if not offline:
        for url in (CODELOAD + ref, f'https://github.com/{REPO}/archive/{ref}.zip'):
            try:
                print('Downloading:', url)
                return http_get(url, timeout=60), url
            except Exception as e:
                print('  Download failed:', e)
    local = local_source_zip()
    if local:
        print('Using local source archive:', local)
        return local.read_bytes(), str(local)
    if offline:
        raise RuntimeError('Offline mode requested but no local MayaMCP source zip found in ' + str(HERE) +
                           ' (expected MayaMCP.zip) and no usable installed copy.')
    raise RuntimeError(f'Could not download {REPO}@{ref} from GitHub.')


def extract_source(zip_bytes, dest):
    with tempfile.TemporaryDirectory(prefix='maya-mcp-src-') as temp:
        zpath = Path(temp) / 'src.zip'
        zpath.write_bytes(zip_bytes)
        with zipfile.ZipFile(zpath) as zf:
            for info in zf.infolist():
                parts = Path(info.filename).parts
                if info.filename.startswith(('/', '\\')) or '..' in parts or (parts and ':' in parts[0]):
                    raise RuntimeError('Unsafe path in source archive: ' + info.filename)
            zf.extractall(temp)
        roots = [p for p in Path(temp).iterdir() if p.is_dir() and (p / 'src' / 'maya_mcp_server.py').is_file()]
        if not roots and (Path(temp) / 'src' / 'maya_mcp_server.py').is_file():
            roots = [Path(temp)]
        if not roots:
            raise RuntimeError('Source archive does not contain src/maya_mcp_server.py')
        # Only the server entrypoint must parse. Upstream ships src/mayatools/scene/generate_scene.py
        # with a SyntaxError; the server itself skips tool files it cannot load, so only warn about them.
        ast.parse((roots[0] / 'src' / 'maya_mcp_server.py').read_text(encoding='utf-8', errors='replace'), filename='maya_mcp_server.py')
        for py in sorted((roots[0] / 'src').rglob('*.py')):
            try:
                ast.parse(py.read_text(encoding='utf-8', errors='replace'), filename=str(py))
            except SyntaxError as e:
                print(f'  NOTE: upstream tool file has a syntax error and will be skipped by the server: {py.relative_to(roots[0])} (line {e.lineno})')
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(roots[0], dest, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))


def tree_digest(root):
    h = hashlib.sha256()
    root = Path(root)
    if not root.is_dir():
        return None
    for p in sorted(root.rglob('*')):
        if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc' and p.name != 'maya_mcp_server.log':
            h.update(str(p.relative_to(root)).replace('\\', '/').encode())
            h.update(p.read_bytes())
    return h.hexdigest()


def install_app(ref, offline, dry=False, commit_hint=None):
    """Install/refresh %LOCALAPPDATA%\\MayaMCP\\app. Returns metadata dict (new or unchanged)."""
    meta = read_metadata()
    have = server_script().is_file()
    if offline and have and (ref == meta.get('ref') or ref == DEFAULT_REF) and not local_source_zip():
        print('Offline: keeping the installed MayaMCP source copy.')
        return meta
    zip_bytes, origin = fetch_source(ref, offline)
    with tempfile.TemporaryDirectory(prefix='maya-mcp-stage-') as temp:
        staged = Path(temp) / 'app'
        extract_source(zip_bytes, staged)
        commit = commit_hint
        if commit is None and SHA_RE.match(ref) and len(ref) == 40:
            commit = ref
        if commit is None and not offline:
            latest = latest_commit(ref)
            commit = latest[0] if latest else None
        if commit is None and origin and Path(origin).is_file():
            commit = 'local-zip-' + hashlib.sha256(zip_bytes).hexdigest()[:12]
        new_meta = {'repo': REPO, 'ref': ref, 'commit': commit or meta.get('commit'),
                    'source_version': source_version(staged), 'origin': origin,
                    'installed_at': datetime.datetime.now().isoformat(timespec='seconds')}
        same = have and tree_digest(staged) == tree_digest(app_dir())
        if same:
            print('  OK (unchanged): MayaMCP source', app_dir())
            new_meta['installed_at'] = meta.get('installed_at', new_meta['installed_at'])
        elif dry:
            print('  [dry-run] would', 'update' if have else 'install', 'MayaMCP source to', app_dir())
            return new_meta
        else:
            # keep user-added third-party tool scripts
            third = app_dir() / 'src' / 'mayatools' / 'thirdparty'
            keep = {}
            if third.is_dir():
                for p in third.glob('*.py'):
                    if not (staged / 'src' / 'mayatools' / 'thirdparty' / p.name).exists():
                        keep[p.name] = p.read_bytes()
            print('  ' + ('Update' if have else 'Install') + ': MayaMCP source ->', app_dir())
            app_dir().parent.mkdir(parents=True, exist_ok=True)
            if have:
                old = app_dir().with_name('app.before-maya-mcp-' + STAMP)
                app_dir().rename(old)
                print('  Backup:', old)
            shutil.copytree(staged, app_dir())
            for name, data in keep.items():
                (app_dir() / 'src' / 'mayatools' / 'thirdparty' / name).write_bytes(data)
                print('  Kept third-party tool:', name)
        if not dry:
            if read_metadata() != new_meta:
                maya_mcp_root().mkdir(parents=True, exist_ok=True)
                metadata_path().write_text(json.dumps(new_meta, indent=2) + '\n', encoding='utf-8')
        return new_meta


def pip_install(python, offline):
    """Install dependencies (mcp<2): official PyPI -> Tsinghua mirror -> local wheels folder."""
    wheels = HERE / 'wheels'
    base = [str(python), '-m', 'pip', 'install', '--upgrade', '--timeout', '25', '--retries', '1', MCP_SPEC]
    if offline:
        if not wheels.is_dir():
            raise RuntimeError('Offline mode requested but no wheels folder found: ' + str(wheels))
        print('Offline mode: installing dependencies from', wheels, '(must contain mcp<2 and all its dependencies)')
        run(base + ['--no-index', '--find-links', str(wheels)])
        return
    try:
        run(base + ['--index-url', PYPI])
        return
    except subprocess.CalledProcessError:
        print('Retrying using the Tsinghua PyPI mirror...')
    try:
        run(base + ['--index-url', MIRROR])
    except subprocess.CalledProcessError:
        if not wheels.is_dir():
            raise
        print('Network install failed; falling back to bundled wheels', wheels)
        run(base + ['--no-index', '--find-links', str(wheels)])


def ensure_runtime(offline):
    runtime = runtime_dir()
    python = runtime / 'Scripts/python.exe'
    if not python.exists():
        run([sys.executable, '-m', 'venv', runtime])
    return python


# ---------------------------------------------------------------- Maya userSetup.py hook
def hook_block(newline='\n'):
    port = DEFAULT_COMMAND_PORT
    lines = [
        HOOK_BEGIN,
        '# Added by Maya-MCP-Installer: open the MEL command port that PatrickPalmer/MayaMCP connects to.',
        'def _maya_mcp_installer_open_command_port():',
        '    try:',
        '        import maya.cmds as cmds',
        '        name = ":%d"' % port,
        '        if not cmds.commandPort(name, query=True):',
        '            cmds.commandPort(name=name, sourceType="mel")',
        '    except Exception as exc:',
        '        print("Maya MCP: could not open command port %d:" % ' + str(port) + ', exc)',
        'try:',
        '    import maya.utils as _maya_mcp_installer_utils',
        '    _maya_mcp_installer_utils.executeDeferred(_maya_mcp_installer_open_command_port)',
        'except Exception:',
        '    pass',
        HOOK_END,
    ]
    return newline.join(lines) + newline


def _hook_body_lines():
    """Stripped lines that the installer writes between HOOK_BEGIN and HOOK_END (port-independent parts)."""
    return {line.strip() for line in hook_block().splitlines()[1:-1]}


def _is_hook_body_line(line):
    s = line.strip()
    if s in _hook_body_lines():
        return True
    # port-dependent lines of the generated block
    return (re.fullmatch(r'name = ":\d+"', s) is not None
            or re.fullmatch(r'print\("Maya MCP: could not open command port \d+:", exc\)', s) is not None)


def strip_hook(text):
    """Remove installer hook blocks, including damaged ones (missing end marker, stray markers, duplicated blocks)."""
    pattern = re.compile(r'(?m)^' + re.escape(HOOK_BEGIN) + r'[^\n]*\n.*?^' + re.escape(HOOK_END) + r'[^\n]*\n?', re.S)
    text = pattern.sub('', text)
    if HOOK_BEGIN not in text and HOOK_END not in text:
        return text
    out = []
    lines = text.splitlines(keepends=True)
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if s == HOOK_END:
            i += 1  # stray end marker without a start
            continue
        if s == HOOK_BEGIN:
            # unterminated block: drop the marker and the generated hook lines that follow it
            i += 1
            while i < len(lines) and lines[i].strip() != HOOK_BEGIN and _is_hook_body_line(lines[i]):
                i += 1
            continue
        out.append(lines[i])
        i += 1
    return ''.join(out)


def merged_usersetup(old):
    newline = '\r\n' if '\r\n' in old else '\n'
    body = strip_hook(old)
    if body and not body.endswith('\n'):
        body += newline
    if body and not body.endswith(newline * 2):
        body += newline
    return body + hook_block(newline)


def sync_hooks(targets, dry):
    if not targets:
        print('  WARNING: no Maya 2022+ user folder or installation detected; userSetup.py hook not written.')
        print('           Open Maya once, then run this script again (or open the command port manually).')
    for label, target in targets:
        raw = target.read_bytes() if target.is_file() else b''
        bom = raw.startswith(b'\xef\xbb\xbf')
        try:
            old = raw[3:].decode('utf-8') if bom else raw.decode('utf-8')
            enc = 'utf-8'
        except UnicodeDecodeError:
            old, enc, bom = raw.decode('mbcs', errors='replace'), 'mbcs', False
        new = merged_usersetup(old)
        if target.is_file() and new == old:
            print('  OK (unchanged):', label, 'hook present', target)
            continue
        action = ('refresh' if HOOK_BEGIN in old else 'add hook to') if target.is_file() else 'create'
        print('  ' + ('[dry-run] would ' if dry else '') + action + ':', label, target)
        if not dry:
            target.parent.mkdir(parents=True, exist_ok=True)
            backup(target, dry)
            data = new.encode(enc)
            target.write_bytes((b'\xef\xbb\xbf' + data) if bom else data)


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


def standard_block(python):
    return (f'\n[mcp_servers.{SERVER_NAME}]\ncommand = ' + json.dumps(str(python)) +
            '\nargs = [' + json.dumps(str(server_script())) + ']\nstartup_timeout_sec = 60\ntool_timeout_sec = 180\n')


def args_ok(args):
    return isinstance(args, list) and len(args) == 1 and os.path.normcase(str(args[0])) == os.path.normcase(str(server_script()))


def refresh_codex(python, home, dry, fresh=False):
    """Register/refresh [mcp_servers.maya]. Other servers (fxhoudini, blender, ...) and custom keys are preserved.

    fresh=True (install): rewrite our own table with the standard values.
    fresh=False (update): only fix the command/args; keep timeouts/env/custom keys.
    """
    target = home / 'config.toml'
    old = target.read_text(encoding='utf-8-sig') if target.exists() else ''
    data = tomllib.loads(old)
    servers = data.get('mcp_servers', {})
    server = servers.get(SERVER_NAME)
    if server is None:
        new = old.rstrip() + '\n' + standard_block(python)
    elif fresh:
        pattern = rf'(?ms)^\[mcp_servers\.{SERVER_NAME}(?:\.[^\]\r\n]+)?\][^\r\n]*\r?\n.*?(?=^\[|\Z)'
        new = re.sub(pattern, '', old).rstrip() + '\n' + standard_block(python)
    else:
        new = old
        ok_args = args_ok(server.get('args', []))
        if server.get('command') != str(python) or not ok_args:
            header = rf'(?ms)^\[mcp_servers\.{SERVER_NAME}\][^\r\n]*\r?\n.*?(?=^\[|\Z)'
            m = re.search(header, new)
            if not m:
                print(f'  WARNING: could not locate [mcp_servers.{SERVER_NAME}] table (inline/dotted form?); left unchanged.')
            else:
                body = fixed = m.group(0)
                if server.get('command') != str(python):
                    if re.search(r'(?m)^command\s*=', fixed):
                        fixed = re.sub(r'(?m)^command\s*=\s*[^\r\n]*', lambda _: 'command = ' + json.dumps(str(python)), fixed, count=1)
                    else:
                        fixed = fixed.rstrip('\r\n') + '\ncommand = ' + json.dumps(str(python)) + '\n'
                if not ok_args:
                    want = 'args = [' + json.dumps(str(server_script())) + ']'
                    if re.search(r'(?m)^args\s*=\s*\[[^\]\r\n]*\]', fixed):
                        fixed = re.sub(r'(?m)^args\s*=\s*\[[^\]\r\n]*\]', lambda _: want, fixed, count=1)
                    elif not re.search(r'(?m)^args\s*=', fixed):
                        fixed = fixed.rstrip('\r\n') + '\n' + want + '\n'
                    else:
                        print('  WARNING: multi-line args in [mcp_servers.maya]; args left unchanged.')
                new = new[:m.start()] + fixed + new[m.end():]
        # timeouts, env and other keys are preserved verbatim.
    parsed = tomllib.loads(new)
    for key, value in data.items():
        if key != 'mcp_servers':
            assert parsed.get(key) == value, 'unrelated top-level config changed'
    for name, value in servers.items():
        if name != SERVER_NAME:
            assert parsed['mcp_servers'].get(name) == value, f'other MCP server changed: {name}'
    assert parsed['mcp_servers'][SERVER_NAME]['command'] == str(python)
    write_if_changed(target, new, dry, 'Codex config')

    agents = home / 'AGENTS.md'
    text = agents.read_text(encoding='utf-8-sig') if agents.exists() else ''
    stripped = re.sub(re.escape(BEGIN) + r'.*?' + re.escape(END), '', text, flags=re.S).rstrip()
    write_if_changed(agents, (stripped + '\n\n' if stripped else '') + BEGIN + '\n' + RULES + '\n' + END + '\n', dry, 'Codex AGENTS.md rules')


# ---------------------------------------------------------------- checks
def server_import_check(python):
    code = ('import ast,sys\n'
            'src = open(sys.argv[1], encoding="utf-8").read()\n'
            'ast.parse(src)\n'
            'import mcp, mcp.server.stdio, mcp.server.lowlevel\n'
            'from mcp.server.fastmcp.utilities.func_metadata import func_metadata\n'
            'import importlib.metadata as m\n'
            'print("Server source parses OK; mcp", m.version("mcp"), "provides mcp.server.fastmcp")')
    return subprocess.run([str(python), '-c', code, str(server_script())], capture_output=True, text=True, encoding='utf-8', errors='replace')


def sanity(python, targets):
    ok = True
    label, meta = installed_label()
    print('  MayaMCP source:', label, app_dir())
    ok &= server_script().is_file()
    p = server_import_check(python)
    print(' ', p.stdout.strip() or p.stderr.strip().splitlines()[-1] if (p.stdout.strip() or p.stderr.strip()) else '')
    ok &= p.returncode == 0
    for lbl, target in targets:
        try:
            text = target.read_text(encoding='utf-8-sig', errors='replace') if target.is_file() else ''
        except OSError:
            text = ''
        state = 'OK' if text.count(HOOK_BEGIN) == 1 else ('MISSING' if HOOK_BEGIN not in text else 'DUPLICATED')
        print(f'  userSetup hook {lbl}:', state, target)
    p = subprocess.run([str(python), '-m', 'pip', 'check'], capture_output=True, text=True, encoding='utf-8', errors='replace')
    print('  pip check:', p.stdout.strip() or p.stderr.strip())
    ok &= p.returncode == 0
    return bool(ok)


def configure_all(python, dry=False):
    installs = detect_maya_installs()
    targets = hook_targets(installs)
    print('Detected Maya installations:', ', '.join(f'{y} ({e})' for y, e in installs.items()) or 'none')
    print('Maya user folder:', maya_user_base())
    print('\n== Maya command port hook (userSetup.py) ==')
    sync_hooks(targets, dry)
    print('\n== Codex configuration ==')
    refresh_codex(python, codex_home(), dry, fresh=True)
    return targets


def main():
    parser = argparse.ArgumentParser(description='Install MayaMCP (PatrickPalmer/MayaMCP) for Codex on Windows.')
    parser.add_argument('--self-test', action='store_true', help='Test config generation in a temporary directory only')
    parser.add_argument('--offline', action='store_true', help='Use the local wheels folder and bundled MayaMCP.zip only')
    parser.add_argument('--version', metavar='REF', help='Install a specific GitHub tag, branch or commit instead of main')
    parser.add_argument('--dry-run', action='store_true', help='Preview the source/config steps without creating the runtime or changing files')
    parser.add_argument('--no-pause', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    if os.name != 'nt':
        raise RuntimeError('This installer targets Windows.')
    if args.version and not valid_ref(args.version):
        print('Invalid --version value:', args.version)
        return 1
    offline = offline_requested(args.offline)
    ref = args.version or DEFAULT_REF
    if args.dry_run:
        print('[dry-run] runtime:', runtime_dir(), '(exists)' if (runtime_dir() / 'Scripts/python.exe').exists() else '(would be created)')
        print('[dry-run] would download', REPO + '@' + ref, 'to', app_dir(), 'and install', MCP_SPEC, 'into the runtime')
        targets = hook_targets()
        print('\n== Maya command port hook (userSetup.py) ==')
        sync_hooks(targets, True)
        print('\n== Codex configuration ==')
        refresh_codex(runtime_dir() / 'Scripts/python.exe', codex_home(), True, fresh=True)
        print('\nDRY RUN: nothing was modified.')
        return 0
    python = ensure_runtime(offline)
    print('\n== Install MayaMCP source ==')
    meta = install_app(ref, offline)
    print('  MayaMCP:', installed_label()[0])
    print('\n== Install dependencies ==')
    pip_install(python, offline)
    print('  mcp:', dist_version(python, 'mcp'))
    targets = configure_all(python, dry=False)
    print('\n== Sanity check ==')
    ok = sanity(python, targets)
    print('\n' + ('SUCCESS.' if ok else 'FINISHED WITH WARNINGS (see sanity check above).') +
          ' Restart Maya and Codex. When the first MCP command reaches Maya, click "Allow All" in the Maya security warning.')
    print('Runtime:', runtime_dir())
    print('MayaMCP source:', app_dir())
    print('Keep these directories; you can move/delete the extracted installer after setup.')
    return 0 if ok else 1


def self_test():
    with tempfile.TemporaryDirectory(prefix='maya-mcp-installer-test-') as temp:
        root = Path(temp)
        user = '# my own setup\nimport maya.cmds as cmds\ncmds.currentUnit(time="film")\n'
        s2024 = root / 'maya/2024/scripts'
        s2024.mkdir(parents=True)
        (s2024 / 'userSetup.py').write_text(user)
        s2025 = root / 'maya/2025/scripts'
        targets = [('Maya 2025', s2025 / 'userSetup.py'), ('Maya 2024', s2024 / 'userSetup.py')]
        sync_hooks(targets, True)
        assert (s2024 / 'userSetup.py').read_text() == user and not s2025.exists(), 'dry-run wrote userSetup'
        for _ in range(2):
            sync_hooks(targets, False)
        t24 = (s2024 / 'userSetup.py').read_text()
        assert t24.startswith(user.rstrip()) and t24.count(HOOK_BEGIN) == 1 and t24.count(HOOK_END) == 1, 'userSetup not preserved/idempotent'
        ast.parse(t24)
        ast.parse((s2025 / 'userSetup.py').read_text())
        assert list(s2024.glob('*.before-maya-mcp-*.bak')), 'backup missing'
        crlf = 'a = 1\r\nb = 2\r\n'
        assert '\r\n' in merged_usersetup(crlf) and merged_usersetup(crlf).startswith(crlf)
        assert valid_ref('v0.1.0') and valid_ref('5aa3d7b575facf699f88d5334aafa785516bb7e5') and not valid_ref('bad;ver') and not valid_ref('../x')
        codex = root / 'codex'
        codex.mkdir()
        fixture = ('model = "keep-me"\n[mcp_servers.fxhoudini]\ncommand = "C:\\\\fx\\\\python.exe"\nargs = ["-m", "fxhoudinimcp"]\n'
                   '[mcp_servers.fxhoudini.env]\nHYTHON = "C:\\\\H\\\\hython.exe"\n[mcp_servers.blender]\ncommand = "b"\n'
                   '[projects."test"]\ntrust_level = "trusted"\n')
        (codex / 'config.toml').write_text(fixture)
        (codex / 'AGENTS.md').write_text('<!-- houdini-mcp-installer:start -->\nHoudini rules\n<!-- houdini-mcp-installer:end -->\n'
                                         '<!-- blender-mcp-installer:start -->\nBlender rules\n<!-- blender-mcp-installer:end -->\n')
        py = root / 'runtime/Scripts/python.exe'
        for _ in range(2):
            refresh_codex(py, codex, False, fresh=True)
        cfg = tomllib.loads((codex / 'config.toml').read_text())
        assert cfg['model'] == 'keep-me' and cfg['projects']['test']['trust_level'] == 'trusted'
        assert cfg['mcp_servers']['fxhoudini']['env']['HYTHON'] == 'C:\\H\\hython.exe' and cfg['mcp_servers']['blender']['command'] == 'b'
        assert cfg['mcp_servers'][SERVER_NAME]['command'] == str(py) and cfg['mcp_servers'][SERVER_NAME]['args'] == [str(server_script())]
        agents = (codex / 'AGENTS.md').read_text()
        assert agents.count(BEGIN) == 1 and 'Houdini rules' in agents and 'Blender rules' in agents
        print('SELF TEST PASSED: userSetup hook add/refresh (idempotent, user code kept, CRLF kept), dry-run no writes, ref validation, Codex fxhoudini/blender kept, rules block once.')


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
