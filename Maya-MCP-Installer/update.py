r"""Update MayaMCP (PatrickPalmer/MayaMCP) and refresh installer-managed Maya/Codex settings on an already-installed Windows machine."""
import argparse
import datetime
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import traceback

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import install  # noqa: E402


def log_error(report):
    try:
        with (HERE / 'update.log').open('a', encoding='utf-8') as log:
            log.write(datetime.datetime.now().isoformat() + '\n' + report + '\n')
    except OSError:
        pass


def processes():
    try:
        out = subprocess.run(['tasklist', '/fo', 'csv', '/nh'], capture_output=True, text=True, encoding='oem', errors='replace').stdout
    except OSError:
        return []
    found = []
    for line in out.splitlines():
        parts = [x.strip('"') for x in line.split('","')]
        if len(parts) >= 2:
            found.append((parts[0].lower(), parts[1]))
    return found


def listeners(port):
    """PIDs listening on the given TCP port (any local address)."""
    pids = []
    try:
        out = subprocess.run(['netstat', '-ano', '-p', 'tcp'], capture_output=True, text=True, errors='replace').stdout
    except OSError:
        return pids
    for line in out.splitlines():
        cols = line.split()
        if len(cols) >= 5 and cols[3] == 'LISTENING' and cols[1].rsplit(':', 1)[-1] == str(port):
            pids.append(cols[4])
    return pids


def mcp_server_processes():
    """python processes whose command line runs maya_mcp_server.py."""
    try:
        out = subprocess.run(['powershell', '-NoProfile', '-Command',
                              "Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and $_.CommandLine -like '*maya_mcp_server.py*' } | ForEach-Object { \"$($_.ProcessId) $($_.Name)\" }"],
                             capture_output=True, text=True, errors='replace', timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [l.strip() for l in out.splitlines() if l.strip() and l.strip().split()[0].isdigit()]


def preflight(port):
    procs = processes()
    maya = [(n, pid) for n, pid in procs if n in ('maya.exe', 'mayabatch.exe', 'mayapy.exe')]
    servers = mcp_server_processes()
    pids = listeners(port)
    print('Running Maya processes:', ', '.join(f'{n} (PID {pid})' for n, pid in maya) or 'none')
    print('Running MayaMCP stdio server processes (maya_mcp_server.py):', ', '.join(servers) or 'none')
    print(f'Maya command port listener on port {port}:', ', '.join(f'PID {pid}' for pid in pids) or 'none')
    if servers:
        print('NOTE: an MCP client (e.g. Codex) is running the MayaMCP server. If files are reported "in use",')
        print('      close the MCP client and run update.bat again.')
    if maya:
        print('NOTE: Maya is running. Save your work; restart Maya after the update so the userSetup.py hook is loaded.')
    return maya


def self_test():
    with tempfile.TemporaryDirectory(prefix='maya-mcp-update-test-') as temp:
        root = Path(temp)
        us = root / 'maya/2024/scripts/userSetup.py'
        us.parent.mkdir(parents=True)
        user = '# keep me\nprint("hello")\n'
        us.write_text(user + '\n' + install.hook_block().replace('50007', '50007') )
        # simulate a removed hook
        us.write_text(user)
        targets = [('Maya 2024', us)]
        install.sync_hooks(targets, True)
        assert us.read_text() == user, 'dry-run modified userSetup'
        install.sync_hooks(targets, False)
        install.sync_hooks(targets, False)
        text = us.read_text()
        assert text.startswith(user) and text.count(install.HOOK_BEGIN) == 1
        # simulate an outdated hook block
        us.write_text(user + install.HOOK_BEGIN + '\n# old hook\n' + install.HOOK_END + '\n')
        install.sync_hooks(targets, False)
        text = us.read_text()
        assert '# old hook' not in text and text.startswith(user) and text.count(install.HOOK_BEGIN) == 1
        assert install.valid_ref('v0.1.0') and not install.valid_ref('bad;ver') and not install.valid_ref('')
        codex = root / 'codex'
        codex.mkdir()
        fixture = ('model = "keep-me"\n[mcp_servers.fxhoudini]\ncommand = "C:\\\\fx\\\\python.exe"\n'
                   '[mcp_servers.blender]\ncommand = "b"\nargs = ["-m", "blender_mcp"]\n'
                   '[mcp_servers.maya]\ncommand = "python"\nargs = ["D:\\\\old\\\\maya_mcp_server.py"]\nstartup_timeout_sec = 90\ntool_timeout_sec = 300\n'
                   '[mcp_servers.maya.env]\nMAYA_NOTE = "keep"\n'
                   '[projects."test"]\ntrust_level = "trusted"\n')
        (codex / 'config.toml').write_text(fixture)
        (codex / 'AGENTS.md').write_text('<!-- houdini-mcp-installer:start -->\nHoudini rules\n<!-- houdini-mcp-installer:end -->\n'
                                         '<!-- blender-mcp-installer:start -->\nBlender rules\n<!-- blender-mcp-installer:end -->\n')
        py = root / 'runtime/Scripts/python.exe'
        install.refresh_codex(py, codex, True, fresh=False)
        assert (codex / 'config.toml').read_text() == fixture, 'dry-run modified codex config'
        for _ in range(2):
            install.refresh_codex(py, codex, False, fresh=False)
        cfg = tomllib.loads((codex / 'config.toml').read_text())
        m = cfg['mcp_servers']['maya']
        assert m['command'] == str(py) and m['args'] == [str(install.server_script())]
        assert m['startup_timeout_sec'] == 90 and m['tool_timeout_sec'] == 300 and m['env'] == {'MAYA_NOTE': 'keep'}
        assert cfg['mcp_servers']['fxhoudini']['command'] == 'C:\\fx\\python.exe' and cfg['mcp_servers']['blender']['command'] == 'b'
        assert cfg['model'] == 'keep-me'
        agents = (codex / 'AGENTS.md').read_text()
        assert agents.count(install.BEGIN) == 1 and 'Houdini rules' in agents and 'Blender rules' in agents
        print('SELF TEST PASSED: userSetup hook restore/refresh (idempotent, user code kept), dry-run no writes, ref validation, Codex command/args fix with custom timeouts/env kept, fxhoudini/blender and their rules kept, rules block once.')


def main():
    parser = argparse.ArgumentParser(description='Update MayaMCP on a computer where it is already installed.')
    parser.add_argument('--check-only', action='store_true', help='Show installed vs latest version and config state; change nothing')
    parser.add_argument('--dry-run', action='store_true', help='Show what would be updated/refreshed; change nothing')
    parser.add_argument('--offline', action='store_true', help='Use the local wheels folder / bundled MayaMCP.zip only')
    parser.add_argument('--version', metavar='REF', help='Install a specific GitHub tag, branch or commit instead of main')
    parser.add_argument('--skip-config', action='store_true', help='Only update MayaMCP; do not refresh userSetup.py hooks/Codex config')
    parser.add_argument('--self-test', action='store_true', help='Test refresh logic in a temporary directory only')
    parser.add_argument('--no-pause', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    if os.name != 'nt':
        raise RuntimeError('This updater targets Windows.')
    runtime = install.runtime_dir()
    python = runtime / 'Scripts/python.exe'
    print('MayaMCP runtime:', runtime)
    if not python.exists():
        print('\nMayaMCP is not installed on this computer (runtime Python not found).')
        print('Please run install.bat first, then use update.bat for future updates.')
        return 3
    if args.version is not None and not install.valid_ref(args.version):
        print('Invalid --version value:', args.version)
        return 1
    offline = install.offline_requested(args.offline)
    readonly = args.check_only or args.dry_run
    home = install.codex_home()
    meta = install.read_metadata()
    ref = args.version or install.DEFAULT_REF   # updates always track main unless a ref is pinned
    if meta.get('ref') and meta.get('ref') != ref:
        print('  installed ref:  ', meta.get('ref'), '-> target ref:', ref)

    print('\n== Current versions ==')
    before_label, _ = install.installed_label()
    before_mcp = install.dist_version(python, 'mcp')
    print('  MayaMCP:        ', before_label, '(GitHub source of PatrickPalmer/MayaMCP; not on PyPI)')
    print('  mcp:            ', before_mcp, '(requires <2)')
    latest = None if offline else install.latest_commit(install.DEFAULT_REF)
    if args.version:
        print('  target:          ' + args.version, '(pinned ref)')
    elif latest:
        same = meta.get('commit') == latest[0]
        print(f'  latest on GitHub: main @ {latest[0][:12]} ({latest[1]} UTC)', '(up to date)' if same else '(update available or unknown installed commit)')
    else:
        print('  latest on GitHub: unknown (offline or network unavailable)')

    print('\n== Running processes ==')
    maya = preflight(install.DEFAULT_COMMAND_PORT)

    installs = install.detect_maya_installs()
    targets = install.hook_targets(installs)
    print('Maya installations:', ', '.join(str(y) for y in installs) or 'none')

    if readonly:
        if not args.skip_config:
            print('\n== Configuration state' + (' (dry-run preview)' if args.dry_run else '') + ' ==')
            if args.dry_run:
                print('-- MayaMCP source --')
                try:
                    install.install_app(ref, offline, dry=True)
                except Exception as e:
                    print('  WARNING:', e)
            print('-- Maya command port hook (userSetup.py) --')
            install.sync_hooks(targets, True)
            print('-- Codex configuration --')
            install.refresh_codex(python, home, True, fresh=False)
        print('\n== Sanity check ==')
        install.sanity(python, targets)
        print('\nCHECK ONLY: nothing was modified.' if args.check_only else '\nDRY RUN: nothing was modified.')
        return 0

    print('\n== Update MayaMCP source ==')
    install.install_app(ref, offline)
    print('\n== Update dependencies ==')
    install.pip_install(python, offline)
    after_label, _ = install.installed_label()
    after_mcp = install.dist_version(python, 'mcp')
    print(f'  MayaMCP: {before_label} -> {after_label}' + (' (already up to date)' if before_label == after_label else ' (changed)'))
    print(f'  mcp:     {before_mcp} -> {after_mcp}' + (' (unchanged)' if before_mcp == after_mcp else ' (changed)'))

    if not args.skip_config:
        print('\n== Refresh Maya command port hook (userSetup.py) ==')
        install.sync_hooks(targets, False)
        print('\n== Refresh Codex configuration ==')
        install.refresh_codex(python, home, False, fresh=False)
    else:
        print('\n--skip-config: userSetup.py hooks and Codex configuration left unchanged.')

    print('\n== Sanity check ==')
    ok = install.sanity(python, targets)
    if maya:
        print('  Maya is running - restart Maya to load the refreshed userSetup.py hook.')
    print('\n' + ('SUCCESS.' if ok else 'FINISHED WITH WARNINGS (see sanity check above).') + ' Restart Maya and Codex/MCP clients to load the updated MCP.')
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
