"""Update fxhoudinimcp and refresh installer-managed features on an already-installed Windows machine."""
import argparse
import datetime
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import tomllib
import traceback
import urllib.request

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
STAMP = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
PYPI = 'https://pypi.org/simple'
MIRROR = 'https://pypi.tuna.tsinghua.edu.cn/simple'
HOOK_MARK = 'local_autostart.install()'
HOOK = '\n# Portable installer: auto-start after File > New/Open\nfrom fxhoudinimcp_server import local_autostart\nlocal_autostart.install()\n'
BEGIN, END = '<!-- houdini-mcp-installer:start -->', '<!-- houdini-mcp-installer:end -->'
HOUDINI_PROCS = {'houdini.exe', 'hindie.exe', 'hcore.exe', 'houdinifx.exe', 'houdinicore.exe'}


def runtime_dir():
    return Path(os.environ.get('LOCALAPPDATA', str(Path.home()/'AppData/Local')))/'HoudiniMCP/runtime'


def log_error(report):
    try:
        with (HERE/'update.log').open('a', encoding='utf-8') as log:
            log.write(datetime.datetime.now().isoformat() + '\n' + report + '\n')
    except OSError:
        pass


def backup(path, dry):
    if path.exists():
        copy = path.with_name(path.name + '.before-houdini-mcp-' + STAMP + '.bak')
        if dry:
            print('  [dry-run] would back up:', path)
        else:
            shutil.copy2(path, copy)
            print('  Backup:', copy)


def write_if_changed(path, text, dry, label):
    old = path.read_text(encoding='utf-8-sig') if path.exists() else None
    if old == text:
        print('  OK (unchanged):', label, path)
        return False
    print('  ' + ('[dry-run] would update: ' if dry else 'Update: ') + label, path)
    if not dry:
        path.parent.mkdir(parents=True, exist_ok=True)
        backup(path, dry)
        path.write_text(text, encoding='utf-8')
    return True


def dist_version(python, name):
    code = 'import importlib.metadata as m,sys\ntry:\n print(m.version(sys.argv[1]))\nexcept m.PackageNotFoundError:\n print("not installed")'
    p = subprocess.run([str(python), '-c', code, name], capture_output=True, text=True, encoding='utf-8', errors='replace')
    return p.stdout.strip() or 'unknown'


def latest_version(offline):
    if offline:
        return None
    for base in ('https://pypi.org/pypi', 'https://pypi.tuna.tsinghua.edu.cn/pypi'):
        try:
            with urllib.request.urlopen(base + '/fxhoudinimcp/json', timeout=15) as resp:
                return json.load(resp)['info']['version']
        except Exception:
            continue
    return None


def processes():
    try:
        out = subprocess.run(['tasklist', '/fo', 'csv', '/nh'], capture_output=True, text=True, errors='replace').stdout
    except OSError:
        return []
    found = []
    for line in out.splitlines():
        parts = [x.strip('"') for x in line.split('","')]
        if len(parts) >= 2:
            found.append((parts[0].lower(), parts[1]))
    return found


def listeners():
    """Return {port: pid} for 127.0.0.1 listeners in 8100-8115."""
    result = {}
    try:
        out = subprocess.run(['netstat', '-ano', '-p', 'tcp'], capture_output=True, text=True, errors='replace').stdout
    except OSError:
        return result
    for line in out.splitlines():
        cols = line.split()
        if len(cols) >= 5 and cols[3] == 'LISTENING':
            m = re.match(r'(?:127\.0\.0\.1|0\.0\.0\.0):(\d+)$', cols[1])
            if m and 8100 <= int(m.group(1)) <= 8115:
                result[int(m.group(1))] = cols[4]
    return result


def preflight():
    procs = processes()
    houdini = [(n, pid) for n, pid in procs if n in HOUDINI_PROCS]
    mcp_exe = [(n, pid) for n, pid in procs if n == 'fxhoudinimcp.exe']
    ports = listeners()
    print('Running Houdini processes:', ', '.join(f'{n} (PID {pid})' for n, pid in houdini) or 'none')
    print('Running fxhoudinimcp.exe (MCP client stdio server):', ', '.join(pid for _, pid in mcp_exe) or 'none')
    print('Houdini MCP listeners on 127.0.0.1:8100-8115:', ', '.join(f'{p} (PID {pid})' for p, pid in sorted(ports.items())) or 'none')
    if mcp_exe:
        print('NOTE: an MCP client (e.g. Codex) is running fxhoudinimcp.exe. If pip reports "file in use",')
        print('      close the MCP client and run update.bat again.')
    if houdini:
        print('NOTE: Houdini is running. Save your work; restart Houdini after the update so the new plugin is loaded.')
    return houdini, mcp_exe, ports


def pip_install(python, spec, offline):
    wheels = HERE/'wheels'
    base = [str(python), '-m', 'pip', 'install', '--upgrade', '--timeout', '25', '--retries', '1', spec]
    def run(args):
        print('Running:', ' '.join(args))
        subprocess.run(args, check=True)
    if offline or os.environ.get('FXHOUDINIMCP_OFFLINE') == '1':
        if not wheels.is_dir():
            raise RuntimeError('Offline update requested but no wheels folder found: ' + str(wheels))
        print('Offline mode: installing from', wheels, '(the folder must contain fxhoudinimcp and all its dependencies)')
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


def refresh_plugin_hooks(plugin, dry):
    src = HERE/'local_autostart.py'
    dst = plugin/'scripts/python/fxhoudinimcp_server/local_autostart.py'
    if not src.exists():
        print('  WARNING: local_autostart.py missing next to update.py; skipping auto-start hook.')
        return
    text = src.read_text(encoding='utf-8')
    if not dst.exists() or dst.read_text(encoding='utf-8') != text:
        print('  ' + ('[dry-run] would restore: ' if dry else 'Restore: ') + 'auto-start script', dst)
        if not dry:
            dst.parent.mkdir(parents=True, exist_ok=True)
            backup(dst, dry)
            shutil.copy2(src, dst)
    else:
        print('  OK (unchanged): auto-start script', dst)
    for directory in sorted(plugin.glob('python*libs')):
        ready = directory/'uiready.py'
        if not ready.exists():
            continue
        current = ready.read_text(encoding='utf-8')
        if HOOK_MARK in current:
            print('  OK (hook present):', ready)
        else:
            print('  ' + ('[dry-run] would re-apply hook: ' if dry else 'Re-apply hook: ') + str(ready))
            if not dry:
                backup(ready, dry)
                ready.write_text(current + HOOK, encoding='utf-8')


def read_env(target):
    try:
        data = json.loads(target.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return {}
    found = {}
    for entry in data.get('env') or []:
        if isinstance(entry, dict):
            found.update({k: v for k, v in entry.items() if isinstance(v, str)})
    return found


def refresh_packages(plugin, prefs, dry):
    from fxhoudinimcp.houdini_package import package_json
    if not prefs:
        print('  WARNING: no Houdini 20.5+ user preferences folder found; package files not refreshed.')
    for pref in prefs:
        target = pref/'packages/fxhoudinimcp.json'
        existing = read_env(target) if target.exists() else {}
        if not target.exists():
            existing.update(FXHOUDINIMCP_AUTOSTART='1', FXHOUDINIMCP_BIND='127.0.0.1')
        # Existing values (port, bind, autostart, project root, custom vars) are kept as-is;
        # only the plugin path FXHOUDINIMCP is refreshed.
        custom = {k: v for k, v in existing.items() if k != 'FXHOUDINIMCP'}
        if custom:
            print('  Keeping existing settings:', ', '.join(f'{k}={v}' for k, v in sorted(custom.items())))
        write_if_changed(target, package_json(plugin, existing), dry, 'Houdini package')


def refresh_codex(python, codex_home, hython, dry):
    import install
    target = codex_home/'config.toml'
    old = target.read_text(encoding='utf-8-sig') if target.exists() else ''
    data = tomllib.loads(old)
    server = data.get('mcp_servers', {}).get('fxhoudini')
    if server is None:
        print('  fxhoudini is not registered in', target, '- adding the standard registration.')
        new = old.rstrip() + '\n\n[mcp_servers.fxhoudini]\n'
        new += 'command = ' + json.dumps(str(python)) + '\nargs = ["-m", "fxhoudinimcp"]\nstartup_timeout_sec = 60\ntool_timeout_sec = 180\n'
        if hython:
            new += '\n[mcp_servers.fxhoudini.env]\nHYTHON = ' + json.dumps(str(hython)) + '\n'
    else:
        new = old
        if server.get('command') != str(python):
            pattern = r'(?ms)(^\[mcp_servers\.fxhoudini\][^\r\n]*\r?\n.*?)(^command\s*=\s*[^\r\n]*)'
            new, n = re.subn(pattern, lambda m: m.group(1) + 'command = ' + json.dumps(str(python)), new, count=1)
            if not n:
                print('  WARNING: could not locate command in [mcp_servers.fxhoudini]; left unchanged.')
        env = server.get('env', {})
        if hython and 'HYTHON' not in env:
            if '[mcp_servers.fxhoudini.env]' in new:
                new = new.replace('[mcp_servers.fxhoudini.env]', '[mcp_servers.fxhoudini.env]\nHYTHON = ' + json.dumps(str(hython)), 1)
            else:
                new = new.rstrip() + '\n\n[mcp_servers.fxhoudini.env]\nHYTHON = ' + json.dumps(str(hython)) + '\n'
        # All other keys (timeouts, HOUDINI_HOST, custom env) are preserved verbatim.
    parsed = tomllib.loads(new)
    assert parsed.get('mcp_servers', {}).get('fxhoudini', {}).get('command') == str(python) or server is not None
    for key, value in data.items():
        if key != 'mcp_servers':
            assert parsed.get(key) == value
    write_if_changed(target, new, dry, 'Codex config')
    agents = codex_home/'AGENTS.md'
    text = agents.read_text(encoding='utf-8-sig') if agents.exists() else ''
    stripped = re.sub(re.escape(BEGIN)+r'.*?'+re.escape(END), '', text, flags=re.S).rstrip()
    write_if_changed(agents, stripped + '\n\n' + BEGIN + '\n' + install.RULES + '\n' + END + '\n', dry, 'Codex AGENTS.md rules')


def detect_prefs(installs):
    import install
    home = Path.home()
    prefs = set()
    for doc in install.documents(home):
        if doc.exists():
            for inst in installs:
                major, minor, _ = install.version(inst)
                prefs.add(doc/f'houdini{major}.{minor}')
            prefs.update(p for p in doc.glob('houdini*') if p.is_dir() and install.version(p) >= (20,5,0))
    pref_env = os.environ.get('HOUDINI_USER_PREF_DIR')
    if pref_env:
        if '__HVER__' in pref_env:
            for inst in installs:
                a, b, _ = install.version(inst)
                prefs.add(Path(pref_env.replace('__HVER__', f'{a}.{b}')))
        else:
            prefs.add(Path(pref_env))
    return sorted(p for p in prefs if p.is_dir())


def plugin_dir(python):
    code = 'from fxhoudinimcp.houdini_package import plugin_path; print(plugin_path())'
    p = subprocess.run([str(python), '-c', code], capture_output=True, text=True, encoding='utf-8', errors='replace')
    if p.returncode:
        raise RuntimeError('Cannot locate fxhoudinimcp Houdini plugin:\n' + p.stderr)
    return Path(p.stdout.strip())


def sanity(python, plugin):
    ok = True
    p = subprocess.run([str(python), '-c', 'from fxhoudinimcp.server import mcp; from fxhoudinimcp import tools; print("MCP runtime imports OK")'], capture_output=True, text=True, encoding='utf-8', errors='replace')
    print(' ', (p.stdout.strip() or p.stderr.strip()))
    ok &= p.returncode == 0
    print('  Plugin directory', plugin, 'exists' if plugin.is_dir() else 'MISSING')
    ok &= plugin.is_dir()
    p = subprocess.run([str(python), '-m', 'pip', 'check'], capture_output=True, text=True, encoding='utf-8', errors='replace')
    print('  pip check:', p.stdout.strip() or p.stderr.strip())
    ok &= p.returncode == 0
    return ok


def self_test():
    import install
    with tempfile.TemporaryDirectory(prefix='houdini-mcp-update-test-') as temp:
        root = Path(temp)
        plugin = root/'plugin'
        (plugin/'scripts/python/fxhoudinimcp_server').mkdir(parents=True)
        for abi in ('python3.11libs', 'python3.13libs'):
            (plugin/abi).mkdir()
            (plugin/abi/'uiready.py').write_text('# fresh from wheel\n')
        refresh_plugin_hooks(plugin, False)
        refresh_plugin_hooks(plugin, False)
        for abi in ('python3.11libs', 'python3.13libs'):
            assert (plugin/abi/'uiready.py').read_text().count(HOOK_MARK) == 1
        assert (plugin/'scripts/python/fxhoudinimcp_server/local_autostart.py').exists()
        pref = root/'Documents/houdini21.0'
        (pref/'packages').mkdir(parents=True)
        custom = {"env": [{"FXHOUDINIMCP": "C:/old/plugin"}, {"FXHOUDINIMCP_PORT": "8123"}, {"FXHOUDINIMCP_BIND": "127.0.0.1"},
                          {"FXHOUDINIMCP_AUTOSTART": "0"}, {"FXHOUDINIMCP_PROJECT_ROOT": "D:/proj"}, {"MY_VAR": "x"}], "path": "$FXHOUDINIMCP"}
        (pref/'packages/fxhoudinimcp.json').write_text(json.dumps(custom))
        refresh_packages(plugin, [pref], True)
        assert json.loads((pref/'packages/fxhoudinimcp.json').read_text()) == custom, 'dry-run modified package'
        refresh_packages(plugin, [pref], False)
        env = read_env(pref/'packages/fxhoudinimcp.json')
        assert env['FXHOUDINIMCP'] == plugin.as_posix()
        assert env['FXHOUDINIMCP_PORT'] == '8123' and env['FXHOUDINIMCP_AUTOSTART'] == '0'
        assert env['FXHOUDINIMCP_PROJECT_ROOT'] == 'D:/proj' and env['MY_VAR'] == 'x'
        codex = root/'codex'
        codex.mkdir()
        fixture = ('model = "keep-me"\n[mcp_servers.other]\ncommand = "other"\n[mcp_servers.fxhoudini]\ncommand = "C:\\\\old\\\\python.exe"\n'
                   'startup_timeout_sec = 90\ntool_timeout_sec = 300\n[mcp_servers.fxhoudini.env]\nHOUDINI_HOST = "127.0.0.1"\nHYTHON = "C:\\\\H\\\\hython.exe"\n'
                   '[projects."test"]\ntrust_level = "trusted"\n')
        (codex/'config.toml').write_text(fixture)
        (codex/'AGENTS.md').write_text('Keep existing instructions.\n')
        py = root/'runtime/Scripts/python.exe'
        refresh_codex(py, codex, root/'H/hython.exe', True)
        assert (codex/'config.toml').read_text() == fixture, 'dry-run modified codex config'
        for _ in range(2):
            refresh_codex(py, codex, root/'H/hython.exe', False)
        cfg = tomllib.loads((codex/'config.toml').read_text())
        fx = cfg['mcp_servers']['fxhoudini']
        assert fx['command'] == str(py) and fx['startup_timeout_sec'] == 90 and fx['tool_timeout_sec'] == 300
        assert fx['env']['HOUDINI_HOST'] == '127.0.0.1' and fx['env']['HYTHON'] == 'C:\\H\\hython.exe'
        assert cfg['model'] == 'keep-me' and cfg['mcp_servers']['other']['command'] == 'other' and cfg['projects']['test']['trust_level'] == 'trusted'
        assert (codex/'AGENTS.md').read_text().count(BEGIN) == 1 and 'Keep existing instructions.' in (codex/'AGENTS.md').read_text()
        codex2 = root/'codex2'
        codex2.mkdir()
        (codex2/'config.toml').write_text('model = "x"\n')
        refresh_codex(py, codex2, root/'H/hython.exe', False)
        assert tomllib.loads((codex2/'config.toml').read_text())['mcp_servers']['fxhoudini']['command'] == str(py)
        assert install.RULES
        print('SELF TEST PASSED: hook restore (idempotent), dry-run no writes, custom port/autostart/project root kept, Codex command fix with custom keys kept, rules block once.')


def main():
    parser = argparse.ArgumentParser(description='Update fxhoudinimcp on a computer where Houdini MCP is already installed.')
    parser.add_argument('--check-only', action='store_true', help='Show installed vs latest version and config state; change nothing')
    parser.add_argument('--dry-run', action='store_true', help='Show what would be updated/refreshed; change nothing')
    parser.add_argument('--offline', action='store_true', help='Install from the local wheels folder only')
    parser.add_argument('--version', metavar='VER', help='Install a specific fxhoudinimcp version instead of the latest')
    parser.add_argument('--skip-config', action='store_true', help='Only upgrade the package; do not refresh hooks/packages/Codex config')
    parser.add_argument('--self-test', action='store_true', help='Test refresh logic in a temporary directory only')
    parser.add_argument('--no-pause', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    if os.name != 'nt':
        raise RuntimeError('This updater targets Windows.')
    import install
    runtime = runtime_dir()
    python = runtime/'Scripts/python.exe'
    print('Houdini MCP runtime:', runtime)
    if not python.exists():
        print('\nHoudini MCP is not installed on this computer (runtime Python not found).')
        print('Please run install.bat first, then use update.bat for future updates.')
        return 3
    if args.version and not re.fullmatch(r'\d+(\.\d+)*((a|b|rc)\d+)?(\.post\d+)?', args.version):
        raise RuntimeError('Invalid --version value: ' + args.version)
    offline = args.offline or os.environ.get('FXHOUDINIMCP_OFFLINE') == '1'
    readonly = args.check_only or args.dry_run

    print('\n== Current versions ==')
    before_fx, before_mcp = dist_version(python, 'fxhoudinimcp'), dist_version(python, 'mcp')
    print('  fxhoudinimcp:', before_fx)
    print('  mcp:         ', before_mcp)
    latest = latest_version(offline)
    if args.version:
        print('  target:       fxhoudinimcp==' + args.version, '(pinned)')
    elif latest:
        print('  latest on PyPI:', latest, '(up to date)' if latest == before_fx else '(update available)')
    else:
        print('  latest on PyPI: unknown (offline or network unavailable)')

    print('\n== Running processes ==')
    houdini, _, ports = preflight()

    installs = install.detect_houdini()
    prefs = detect_prefs(installs)
    plugin = plugin_dir(python) if before_fx != 'not installed' else runtime/'Lib/site-packages/fxhoudinimcp/houdini'
    codex_home = Path(os.environ.get('CODEX_HOME', str(Path.home()/'.codex')))

    if readonly:
        print('\n== Configuration state' + (' (dry-run preview)' if args.dry_run else '') + ' ==')
        if not args.skip_config:
            refresh_plugin_hooks(plugin, True)
            refresh_packages(plugin, prefs, True)
            refresh_codex(python, codex_home, installs[0]/'bin/hython.exe' if installs else None, True)
        print('\n== Sanity check ==')
        sanity(python, plugin)
        print('\nCHECK ONLY / DRY RUN: nothing was modified.' if args.check_only else '\nDRY RUN: nothing was modified.')
        return 0

    print('\n== Update fxhoudinimcp ==')
    spec = 'fxhoudinimcp==' + args.version if args.version else 'fxhoudinimcp'
    pip_install(python, spec, args.offline)
    after_fx, after_mcp = dist_version(python, 'fxhoudinimcp'), dist_version(python, 'mcp')
    print(f'  fxhoudinimcp: {before_fx} -> {after_fx}' + (' (already up to date)' if before_fx == after_fx else ' (changed)'))
    print(f'  mcp:          {before_mcp} -> {after_mcp}' + (' (unchanged)' if before_mcp == after_mcp else ' (changed)'))

    plugin = plugin_dir(python)
    if not args.skip_config:
        print('\n== Refresh related features and configuration ==')
        refresh_plugin_hooks(plugin, False)
        refresh_packages(plugin, prefs, False)
        refresh_codex(python, codex_home, installs[0]/'bin/hython.exe' if installs else None, False)

    print('\n== Sanity check ==')
    ok = sanity(python, plugin)
    if ports:
        print('  Houdini is still serving MCP on', ', '.join(map(str, sorted(ports))), '- that process runs the OLD plugin until Houdini is restarted.')
    print('\n' + ('SUCCESS.' if ok else 'FINISHED WITH WARNINGS (see sanity check above).') + ' Restart Houdini and Codex/MCP clients to load the updated MCP.')
    return 0 if ok else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception:
        report = traceback.format_exc()
        print(report)
        log_error(report)
        sys.exit(1)
