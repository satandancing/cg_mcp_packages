r"""Portable, user-scoped Windows installer for mcp-aftereffects (kumoproductions/mcp-aftereffects).

The upstream project is the npm package @kumoproductions/mcp-aftereffects (Node.js 24+).
This installer creates %LOCALAPPDATA%\AEMCP\runtime, installs the latest package there,
optionally runs install-agent, and registers the aftereffects server in Codex.
"""
import argparse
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
import urllib.request

HERE = Path(__file__).resolve().parent
STAMP = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
PACKAGE = '@kumoproductions/mcp-aftereffects'
NPM_REGISTRY = 'https://registry.npmjs.org'
NPM_MIRROR = 'https://registry.npmmirror.com'
MIN_NODE = 24
MIN_AE_YEAR = 2024
SERVER_NAME = 'aftereffects'
BEGIN, END = '<!-- ae-mcp-installer:start -->', '<!-- ae-mcp-installer:end -->'
AGENT_STUB = 'mcp-aftereffects-agent.jsx'
VERSION_RE = re.compile(r'^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$')
RULES = '''
## After Effects MCP workflow (portable installer)
For every Adobe After Effects task, use the aftereffects MCP server (kumoproductions/mcp-aftereffects). After Effects must already be running with a project open, and Preferences > Scripting & Expressions > "Allow Scripts to Write Files and Access Network" must be on. Before modifying a project, confirm After Effects is reachable (e.g. ae_context); if it is not reachable, ask the user to open After Effects instead of editing .aep files by other means. Preserve existing project contents, including unsaved work. Save results as a separate copy unless the user requests overwriting. Never discard unsaved work or close user-owned After Effects sessions. Do not enable AE_MCP_ENABLE_EVAL unless the user explicitly asks for arbitrary ExtendScript.
'''


# ---------------------------------------------------------------- paths
def ae_mcp_root():
    return Path(os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData/Local'))) / 'AEMCP'


def runtime_dir():
    return ae_mcp_root() / 'runtime'


def metadata_path():
    return ae_mcp_root() / 'installed.json'


def package_dir():
    return runtime_dir() / 'node_modules' / '@kumoproductions' / 'mcp-aftereffects'


def server_script():
    return package_dir() / 'dist' / 'index.js'


def package_json_path():
    return package_dir() / 'package.json'


def codex_home():
    return Path(os.environ.get('CODEX_HOME', str(Path.home() / '.codex')))


def ae_profile_root():
    """User-level After Effects profile: %APPDATA%\\Adobe\\After Effects\\<major.minor>."""
    appdata = os.environ.get('APPDATA') or str(Path.home() / 'AppData' / 'Roaming')
    return Path(appdata) / 'Adobe' / 'After Effects'


# ---------------------------------------------------------------- helpers
def backup(path, dry=False):
    if path.exists():
        copy = path.with_name(path.name + '.before-ae-mcp-' + STAMP + '.bak')
        if dry:
            print('  [dry-run] would back up:', path)
        else:
            shutil.copy2(path, copy)
            print('  Backup:', copy)


def run(args, **kw):
    print('Running:', ' '.join(map(str, args)))
    subprocess.run(list(map(str, args)), check=True, **kw)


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


def installed_version():
    try:
        return json.loads(package_json_path().read_text(encoding='utf-8')).get('version') or 'unknown'
    except (OSError, ValueError):
        return 'not installed'


def parse_node_version(text):
    m = re.search(r'v?(\d+)\.(\d+)\.(\d+)', text or '')
    return tuple(int(x) for x in m.groups()) if m else None


def find_node():
    candidates = []
    if os.environ.get('NODE_EXE'):
        candidates.append(Path(os.environ['NODE_EXE']))
    which = shutil.which('node')
    if which:
        candidates.append(Path(which))
    for key in ('ProgramFiles', 'ProgramW6432'):
        if os.environ.get(key):
            candidates.append(Path(os.environ[key]) / 'nodejs' / 'node.exe')
    local = os.environ.get('LOCALAPPDATA')
    if local:
        candidates.append(Path(local) / 'Programs' / 'nodejs' / 'node.exe')
    seen = set()
    for path in candidates:
        try:
            resolved = path.resolve()
        except OSError:
            resolved = path
        if resolved in seen or not path.is_file():
            continue
        seen.add(resolved)
        try:
            out = subprocess.run([str(path), '-v'], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=15).stdout
        except (OSError, subprocess.TimeoutExpired):
            continue
        ver = parse_node_version(out)
        if ver and ver[0] >= MIN_NODE:
            return path, ver
        if ver:
            print('  NOTE: found Node', '.'.join(map(str, ver)), 'at', path, f'(need {MIN_NODE}+)')
    return None, None


def find_npm():
    for name in ('npm.cmd', 'npm'):
        found = shutil.which(name)
        if found:
            return found
    node, _ver = find_node()
    if node:
        for name in ('npm.cmd', 'npm'):
            cand = node.parent / name
            if cand.is_file():
                return str(cand)
    return None


def detect_ae_installs():
    """[(year, AfterFX.exe)] newest first. Honors AE_MCP_EXE / AE_EXE."""
    found = {}
    custom = os.environ.get('AE_MCP_EXE') or os.environ.get('AE_EXE')
    if custom and Path(custom).is_file():
        year = 0
        m = re.search(r'(20\d{2})', custom)
        if m:
            year = int(m.group(1))
        found[year or 9999] = Path(custom)
    roots = []
    for key in ('ProgramFiles', 'ProgramW6432', 'ProgramFiles(x86)'):
        if os.environ.get(key):
            roots.append(Path(os.environ[key]) / 'Adobe')
    extra = os.environ.get('AE_INSTALL_ROOT')
    if extra:
        roots.append(Path(extra))
    for root in roots:
        if not root.is_dir():
            continue
        for folder in root.glob('Adobe After Effects *'):
            m = re.fullmatch(r'Adobe After Effects (\d{4})', folder.name)
            exe = folder / 'Support Files' / 'AfterFX.exe'
            if m and exe.is_file() and int(m.group(1)) >= MIN_AE_YEAR:
                found[int(m.group(1))] = exe
    return sorted(found.items(), reverse=True)


def agent_stub_paths():
    """Installed mcp-aftereffects-agent.jsx stubs, newest AE version first."""
    root = ae_profile_root()
    if not root.is_dir():
        return []
    found = []
    for folder in root.iterdir():
        if not folder.is_dir() or not re.fullmatch(r'\d+\.\d+', folder.name):
            continue
        stub = folder / 'Scripts' / 'Startup' / AGENT_STUB
        if stub.is_file():
            found.append(stub)
    found.sort(key=lambda p: tuple(int(x) for x in p.parent.parent.parent.name.split('.')), reverse=True)
    return found


def latest_version(offline=False):
    if offline:
        return None
    for base in (NPM_REGISTRY, NPM_MIRROR):
        try:
            req = urllib.request.Request(base + '/@kumoproductions%2Fmcp-aftereffects/latest',
                                         headers={'User-Agent': 'ae-mcp-installer'})
            with urllib.request.urlopen(req, timeout=15) as resp:
                return json.load(resp).get('version')
        except Exception:
            continue
    return None


def local_tarball():
    folder = HERE / 'packages'
    if not folder.is_dir():
        return None
    tgz = sorted(folder.glob('kumoproductions-mcp-aftereffects-*.tgz')) + sorted(folder.glob('*.tgz'))
    return tgz[0] if tgz else None


def ensure_runtime_package_json():
    runtime = runtime_dir()
    runtime.mkdir(parents=True, exist_ok=True)
    pkg = runtime / 'package.json'
    if not pkg.is_file():
        pkg.write_text(json.dumps({'name': 'ae-mcp-runtime', 'private': True, 'description': 'Local runtime for mcp-aftereffects'}, indent=2) + '\n',
                       encoding='utf-8')


def npm_install(spec, offline):
    npm = find_npm()
    if not npm:
        raise RuntimeError('npm was not found. Install Node.js 24+ from https://nodejs.org/ and retry.')
    ensure_runtime_package_json()
    runtime = runtime_dir()
    base = [npm, 'install', '--prefix', str(runtime), '--omit=dev', '--no-fund', '--no-audit', spec]
    if offline or os.environ.get('AEMCP_OFFLINE') == '1':
        tarball = local_tarball()
        if not tarball:
            raise RuntimeError('Offline mode requested but no .tgz found in ' + str(HERE / 'packages'))
        print('Offline mode: installing', tarball)
        run([npm, 'install', '--prefix', str(runtime), '--omit=dev', '--no-fund', '--no-audit', str(tarball)])
        return
    try:
        run(base + ['--registry', NPM_REGISTRY])
        return
    except subprocess.CalledProcessError:
        print('Retrying using the npmmirror registry...')
    try:
        run(base + ['--registry', NPM_MIRROR])
    except subprocess.CalledProcessError:
        tarball = local_tarball()
        if not tarball:
            raise
        print('Network install failed; falling back to local package', tarball)
        run([npm, 'install', '--prefix', str(runtime), '--omit=dev', '--no-fund', '--no-audit', str(tarball)])


def run_cli(node, args, timeout=60):
    script = server_script()
    if not script.is_file():
        raise RuntimeError('mcp-aftereffects server not found: ' + str(script))
    cmd = [str(node), str(script), *args]
    print('Running:', ' '.join(cmd))
    return subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=timeout)


def install_agent(node, dry=False):
    if dry:
        print('  [dry-run] would run: mcp-aftereffects install-agent')
        return True
    try:
        proc = run_cli(node, ['install-agent'], timeout=60)
    except (OSError, subprocess.TimeoutExpired, RuntimeError) as e:
        print('  WARNING: install-agent failed:', e)
        return False
    text = ((proc.stdout or '') + '\n' + (proc.stderr or '')).strip()
    if text:
        print(text)
    if proc.returncode != 0:
        print('  WARNING: install-agent exited', proc.returncode)
        print('           After Effects can still work for a single instance via AfterFX.exe -r.')
        print('           Re-run install-agent after opening After Effects once, or after an AE update.')
        return False
    stubs = agent_stub_paths()
    if stubs:
        print('  Agent startup script:', ', '.join(str(p) for p in stubs))
    else:
        print('  NOTE: install-agent finished, but', AGENT_STUB, 'was not found under', ae_profile_root())
        print('        Open After Effects once so it creates its profile, then run update.bat.')
    return True


def agent_status(node):
    try:
        proc = run_cli(node, ['agent-status'], timeout=30)
    except (OSError, subprocess.TimeoutExpired, RuntimeError) as e:
        print('  agent-status unavailable:', e)
        return False
    text = ((proc.stdout or '') + '\n' + (proc.stderr or '')).strip()
    print(text or f'  agent-status exit {proc.returncode}')
    return proc.returncode == 0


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


def standard_block(node, ae_exe=None):
    block = (f'\n[mcp_servers.{SERVER_NAME}]\ncommand = ' + json.dumps(str(node)) +
             '\nargs = [' + json.dumps(str(server_script())) + ']\nstartup_timeout_sec = 60\ntool_timeout_sec = 180\n')
    if ae_exe:
        block += f'\n[mcp_servers.{SERVER_NAME}.env]\nAE_MCP_EXE = ' + json.dumps(str(ae_exe)) + '\n'
    return block


def args_ok(args):
    return isinstance(args, list) and len(args) == 1 and os.path.normcase(str(args[0])) == os.path.normcase(str(server_script()))


def refresh_codex(node, home, dry, fresh=False, ae_exe=None):
    """Register/refresh [mcp_servers.aftereffects]. Other servers and custom keys are preserved.

    fresh=True (install): rewrite our own table with the standard values.
    fresh=False (update): only fix the command/args; keep timeouts/env/custom keys.
    """
    target = home / 'config.toml'
    old = target.read_text(encoding='utf-8-sig') if target.exists() else ''
    data = tomllib.loads(old)
    servers = data.get('mcp_servers', {})
    server = servers.get(SERVER_NAME)
    if server is None:
        new = old.rstrip() + '\n' + standard_block(node, ae_exe)
    elif fresh:
        pattern = rf'(?ms)^\[mcp_servers\.{SERVER_NAME}(?:\.[^\]\r\n]+)?\][^\r\n]*\r?\n.*?(?=^\[|\Z)'
        new = re.sub(pattern, '', old).rstrip() + '\n' + standard_block(node, ae_exe)
    else:
        new = old
        ok_args = args_ok(server.get('args', []))
        if server.get('command') != str(node) or not ok_args:
            header = rf'(?ms)^\[mcp_servers\.{SERVER_NAME}\][^\r\n]*\r?\n.*?(?=^\[|\Z)'
            m = re.search(header, new)
            if not m:
                print(f'  WARNING: could not locate [mcp_servers.{SERVER_NAME}] table (inline/dotted form?); left unchanged.')
            else:
                fixed = m.group(0)
                if server.get('command') != str(node):
                    if re.search(r'(?m)^command\s*=', fixed):
                        fixed = re.sub(r'(?m)^command\s*=\s*[^\r\n]*', lambda _: 'command = ' + json.dumps(str(node)), fixed, count=1)
                    else:
                        fixed = fixed.rstrip('\r\n') + '\ncommand = ' + json.dumps(str(node)) + '\n'
                if not ok_args:
                    want = 'args = [' + json.dumps(str(server_script())) + ']'
                    if re.search(r'(?m)^args\s*=\s*\[[^\]\r\n]*\]', fixed):
                        fixed = re.sub(r'(?m)^args\s*=\s*\[[^\]\r\n]*\]', lambda _: want, fixed, count=1)
                    elif not re.search(r'(?m)^args\s*=', fixed):
                        fixed = fixed.rstrip('\r\n') + '\n' + want + '\n'
                    else:
                        print('  WARNING: multi-line args in [mcp_servers.aftereffects]; args left unchanged.')
                new = new[:m.start()] + fixed + new[m.end():]
        env = server.get('env') or {}
        current_exe = env.get('AE_MCP_EXE')
        if ae_exe and current_exe and not Path(current_exe).is_file() and Path(ae_exe).is_file():
            nested = rf'(?ms)^\[mcp_servers\.{SERVER_NAME}\.env\][^\r\n]*\r?\n.*?(?=^\[|\Z)'
            m = re.search(nested, new)
            if m and re.search(r'(?m)^AE_MCP_EXE\s*=', m.group(0)):
                fixed = re.sub(r'(?m)^AE_MCP_EXE\s*=\s*[^\r\n]*', lambda _: 'AE_MCP_EXE = ' + json.dumps(str(ae_exe)), m.group(0), count=1)
                new = new[:m.start()] + fixed + new[m.end():]
        # timeouts and other env keys are preserved verbatim.
    parsed = tomllib.loads(new)
    for key, value in data.items():
        if key != 'mcp_servers':
            assert parsed.get(key) == value, 'unrelated top-level config changed'
    for name, value in servers.items():
        if name != SERVER_NAME:
            assert parsed['mcp_servers'].get(name) == value, f'other MCP server changed: {name}'
    assert parsed['mcp_servers'][SERVER_NAME]['command'] == str(node)
    write_if_changed(target, new, dry, 'Codex config')

    agents = home / 'AGENTS.md'
    text = agents.read_text(encoding='utf-8-sig') if agents.exists() else ''
    stripped = re.sub(re.escape(BEGIN) + r'.*?' + re.escape(END), '', text, flags=re.S).rstrip()
    write_if_changed(agents, (stripped + '\n\n' if stripped else '') + BEGIN + '\n' + RULES + '\n' + END + '\n', dry, 'Codex AGENTS.md rules')


def sanity(node, installs):
    ok = True
    print('  Node:', node)
    print('  Package:', installed_version(), package_dir())
    ok &= server_script().is_file()
    if not server_script().is_file():
        print('  Server script MISSING:', server_script())
    else:
        proc = subprocess.run([str(node), '--check', str(server_script())], capture_output=True, text=True, encoding='utf-8', errors='replace')
        print('  node --check:', 'OK' if proc.returncode == 0 else (proc.stderr.strip() or proc.stdout.strip() or 'FAILED'))
        ok &= proc.returncode == 0
    print('  After Effects:', ', '.join(f'{y} ({exe})' for y, exe in installs) or 'none')
    stubs = agent_stub_paths()
    print('  Resident agent:', ', '.join(str(p) for p in stubs) if stubs else 'not found (optional for a single AE instance)')
    try:
        cfg = tomllib.loads((codex_home() / 'config.toml').read_text(encoding='utf-8-sig'))
        server = cfg.get('mcp_servers', {}).get(SERVER_NAME, {})
        state = 'OK' if server.get('command') == str(node) and args_ok(server.get('args', [])) else 'MISMATCH'
        print('  Codex aftereffects:', state, codex_home() / 'config.toml')
        ok &= state == 'OK'
    except (OSError, ValueError) as e:
        print('  Codex aftereffects: unreadable', e)
        ok = False
    agents = codex_home() / 'AGENTS.md'
    text = agents.read_text(encoding='utf-8-sig') if agents.is_file() else ''
    print('  Codex AGENTS.md rules:', 'OK' if text.count(BEGIN) == 1 else 'MISSING')
    ok &= text.count(BEGIN) == 1
    return bool(ok)


def configure_all(node, dry=False, fresh=True, agent=True):
    installs = detect_ae_installs()
    print('Detected After Effects installations:', ', '.join(f'{y} ({e})' for y, e in installs) or 'none')
    ae_exe = installs[0][1] if installs else None
    if agent:
        print('\n== Resident agent ==')
        install_agent(node, dry)
    print('\n== Codex configuration ==')
    refresh_codex(node, codex_home(), dry, fresh=fresh, ae_exe=ae_exe)
    write_metadata({
        'package': PACKAGE,
        'version': installed_version() if not dry else read_metadata().get('version', ''),
        'node': str(node),
        'server': str(server_script()),
        'ae_exe': str(ae_exe) if ae_exe else '',
        'installed_at': datetime.datetime.now().isoformat(timespec='seconds'),
    }, dry)
    return installs


NEXT_STEPS = '''
Next steps:
1. In After Effects: Preferences > Scripting & Expressions > enable "Allow Scripts to Write Files and Access Network".
2. Fully quit and restart After Effects so the resident agent can load from Scripts/Startup.
3. Open the project you want to work on, then fully quit and restart Codex.
4. Run check_connection.bat. The check does not modify the project.
'''


def main():
    parser = argparse.ArgumentParser(description='Install mcp-aftereffects for Codex on Windows.')
    parser.add_argument('--self-test', action='store_true', help='Test config generation in a temporary directory only')
    parser.add_argument('--offline', action='store_true', help='Install from the local packages folder only')
    parser.add_argument('--version', metavar='VER', help='Install a specific npm version instead of the latest')
    parser.add_argument('--dry-run', action='store_true', help='Preview the config steps without installing or changing files')
    parser.add_argument('--no-agent', action='store_true', help='Do not run mcp-aftereffects install-agent')
    parser.add_argument('--no-pause', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    if os.name != 'nt':
        raise RuntimeError('This installer targets Windows.')
    if args.version and not VERSION_RE.match(args.version):
        print('Invalid --version value:', args.version)
        return 1
    node, node_ver = find_node()
    if not node:
        raise RuntimeError('Node.js 24+ was not found. Install it from https://nodejs.org/ and retry.')
    print('Node.js:', '.'.join(map(str, node_ver)), node)
    installs = detect_ae_installs()
    if not installs:
        raise RuntimeError('No After Effects 2024+ found. Install After Effects, or set AE_MCP_EXE to AfterFX.exe.')
    if args.dry_run:
        print('[dry-run] runtime:', runtime_dir())
        print('[dry-run] would npm install', PACKAGE + ('@' + args.version if args.version else '@latest'))
        configure_all(node, dry=True, fresh=True, agent=not args.no_agent)
        print('\nDRY RUN: nothing was modified.')
        return 0
    spec = f'{PACKAGE}@{args.version}' if args.version else f'{PACKAGE}@latest'
    print('\n== Install', PACKAGE, '==')
    npm_install(spec, args.offline or os.environ.get('AEMCP_OFFLINE') == '1')
    print('  Installed', PACKAGE, installed_version())
    configure_all(node, dry=False, fresh=True, agent=not args.no_agent)
    print('\n== Sanity check ==')
    ok = sanity(node, installs)
    print('\n' + ('SUCCESS.' if ok else 'FINISHED WITH WARNINGS (see sanity check above).') +
          ' Enable script file/network access in After Effects, then restart After Effects and Codex.')
    print(NEXT_STEPS)
    print('Runtime:', runtime_dir())
    print('Keep this runtime directory; you can move/delete the extracted installer after setup.')
    return 0 if ok else 1


def self_test():
    with tempfile.TemporaryDirectory(prefix='ae-mcp-installer-test-') as temp:
        root = Path(temp)
        assert parse_node_version('v26.12.1') == (26, 12, 1)
        assert parse_node_version('v24.0.0')[0] >= MIN_NODE
        assert VERSION_RE.match('0.3.3') and not VERSION_RE.match('latest')
        fake_appdata = root / 'Roaming'
        stub = fake_appdata / 'Adobe' / 'After Effects' / '26.3' / 'Scripts' / 'Startup' / AGENT_STUB
        stub.parent.mkdir(parents=True)
        stub.write_text('// stub\n', encoding='utf-8')
        (fake_appdata / 'Adobe' / 'After Effects' / '25.0' / 'Scripts' / 'Startup').mkdir(parents=True)
        old_appdata = os.environ.get('APPDATA')
        os.environ['APPDATA'] = str(fake_appdata)
        try:
            assert ae_profile_root() == fake_appdata / 'Adobe' / 'After Effects'
            assert agent_stub_paths() == [stub]
        finally:
            if old_appdata is None:
                os.environ.pop('APPDATA', None)
            else:
                os.environ['APPDATA'] = old_appdata
        fake_server = root / 'runtime/node_modules/@kumoproductions/mcp-aftereffects/dist/index.js'
        fake_server.parent.mkdir(parents=True)
        fake_server.write_text('console.log("fake")\n', encoding='utf-8')
        # Point helpers at the temp runtime by monkeypatching module-level functions.
        global runtime_dir, server_script, package_dir, package_json_path, ae_mcp_root, metadata_path
        orig = (runtime_dir, server_script, package_dir, package_json_path, ae_mcp_root, metadata_path)
        runtime_dir = lambda: root / 'runtime'
        package_dir = lambda: root / 'runtime/node_modules/@kumoproductions/mcp-aftereffects'
        server_script = lambda: fake_server
        package_json_path = lambda: package_dir() / 'package.json'
        ae_mcp_root = lambda: root
        metadata_path = lambda: root / 'installed.json'
        try:
            (package_dir() / 'package.json').write_text('{"version":"0.3.3"}\n', encoding='utf-8')
            assert installed_version() == '0.3.3'
            assert args_ok([str(fake_server)])
            codex = root / 'codex'
            codex.mkdir()
            fixture = ('model = "keep-me"\n[mcp_servers.fxhoudini]\ncommand = "C:\\\\fx\\\\python.exe"\nargs = ["-m", "fxhoudinimcp"]\n'
                       '[mcp_servers.blender]\ncommand = "b"\nargs = ["-m", "blender_mcp"]\n'
                       '[mcp_servers.maya]\ncommand = "m"\nargs = ["maya_mcp_server.py"]\n'
                       '[mcp_servers.cinema4d]\nurl = "http://127.0.0.1:5556/mcp"\n'
                       '[projects."test"]\ntrust_level = "trusted"\n')
            (codex / 'config.toml').write_text(fixture)
            (codex / 'AGENTS.md').write_text('<!-- houdini-mcp-installer:start -->\nHoudini rules\n<!-- houdini-mcp-installer:end -->\n'
                                             '<!-- blender-mcp-installer:start -->\nBlender rules\n<!-- blender-mcp-installer:end -->\n'
                                             '<!-- maya-mcp-installer:start -->\nMaya rules\n<!-- maya-mcp-installer:end -->\n'
                                             '<!-- c4d-mcp-installer:start -->\nC4D rules\n<!-- c4d-mcp-installer:end -->\n')
            node = root / 'nodejs/node.exe'
            ae = root / 'AfterFX.exe'
            ae.write_text('', encoding='utf-8')
            refresh_codex(node, codex, True, fresh=True, ae_exe=ae)
            assert (codex / 'config.toml').read_text() == fixture, 'dry-run modified codex config'
            for _ in range(2):
                refresh_codex(node, codex, False, fresh=True, ae_exe=ae)
            cfg = tomllib.loads((codex / 'config.toml').read_text())
            assert cfg['model'] == 'keep-me' and cfg['projects']['test']['trust_level'] == 'trusted'
            assert cfg['mcp_servers']['fxhoudini']['command'] == 'C:\\fx\\python.exe'
            assert cfg['mcp_servers']['blender']['command'] == 'b' and cfg['mcp_servers']['maya']['command'] == 'm'
            assert cfg['mcp_servers']['cinema4d']['url'] == 'http://127.0.0.1:5556/mcp'
            assert cfg['mcp_servers'][SERVER_NAME]['command'] == str(node)
            assert cfg['mcp_servers'][SERVER_NAME]['args'] == [str(fake_server)]
            assert cfg['mcp_servers'][SERVER_NAME]['env']['AE_MCP_EXE'] == str(ae)
            agents = (codex / 'AGENTS.md').read_text()
            assert agents.count(BEGIN) == 1 and 'Houdini rules' in agents and 'C4D rules' in agents
            text = (codex / 'config.toml').read_text().replace('startup_timeout_sec = 60', 'startup_timeout_sec = 90')
            text = text.replace(json.dumps(str(node)), json.dumps('C:\\old\\node.exe'), 1)
            (codex / 'config.toml').write_text(text)
            refresh_codex(node, codex, False, fresh=False, ae_exe=ae)
            cfg = tomllib.loads((codex / 'config.toml').read_text())
            server = cfg['mcp_servers'][SERVER_NAME]
            assert server['command'] == str(node) and server['startup_timeout_sec'] == 90
            assert server['env']['AE_MCP_EXE'] == str(ae)
            assert list(codex.glob('*.bak')), 'backup missing'
        finally:
            runtime_dir, server_script, package_dir, package_json_path, ae_mcp_root, metadata_path = orig
        print('SELF TEST PASSED: Node/version parsing, agent stub path, Codex registration, other MCP servers kept, command refresh with custom timeout kept, rules block once.')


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
