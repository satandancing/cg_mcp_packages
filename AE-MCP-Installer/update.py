"""Update mcp-aftereffects and refresh installer-managed agent/Codex settings on an already-installed Windows machine."""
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


def preflight():
    procs = processes()
    ae = [(n, pid) for n, pid in procs if n in ('afterfx.exe', 'afterfx')]
    print('Running After Effects processes:', ', '.join(f'{n} (PID {pid})' for n, pid in ae) or 'none')
    if ae:
        print('NOTE: After Effects is running. Save your work; restart After Effects after the update so the resident agent is reloaded.')
    return ae


def self_test():
    with tempfile.TemporaryDirectory(prefix='ae-mcp-update-test-') as temp:
        root = Path(temp)
        fake_server = root / 'runtime/node_modules/@kumoproductions/mcp-aftereffects/dist/index.js'
        fake_server.parent.mkdir(parents=True)
        fake_server.write_text('console.log("fake")\n', encoding='utf-8')
        orig = install.server_script
        install.server_script = lambda: fake_server
        try:
            node = root / 'nodejs/node.exe'
            ae = root / 'AfterFX.exe'
            ae.write_text('', encoding='utf-8')
            codex = root / 'codex'
            codex.mkdir()
            fixture = ('model = "keep-me"\n[mcp_servers.fxhoudini]\ncommand = "C:\\\\fx\\\\python.exe"\n'
                       '[mcp_servers.aftereffects]\ncommand = "C:\\\\old\\\\node.exe"\n'
                       'args = ["D:\\\\old\\\\index.js"]\nstartup_timeout_sec = 90\ntool_timeout_sec = 300\n'
                       '[mcp_servers.aftereffects.env]\nAE_MCP_EXE = ' + install.json.dumps(str(ae)) + '\nAE_MCP_READONLY = "1"\n'
                       '[projects."test"]\ntrust_level = "trusted"\n')
            (codex / 'config.toml').write_text(fixture)
            (codex / 'AGENTS.md').write_text('<!-- houdini-mcp-installer:start -->\nHoudini rules\n<!-- houdini-mcp-installer:end -->\n')
            install.refresh_codex(node, codex, True, fresh=False, ae_exe=ae)
            assert (codex / 'config.toml').read_text() == fixture, 'dry-run modified codex config'
            for _ in range(2):
                install.refresh_codex(node, codex, False, fresh=False, ae_exe=ae)
            cfg = tomllib.loads((codex / 'config.toml').read_text())
            server = cfg['mcp_servers']['aftereffects']
            assert server['command'] == str(node) and server['args'] == [str(fake_server)]
            assert server['startup_timeout_sec'] == 90 and server['tool_timeout_sec'] == 300
            assert server['env']['AE_MCP_READONLY'] == '1' and server['env']['AE_MCP_EXE'] == str(ae)
            assert cfg['mcp_servers']['fxhoudini']['command'] == 'C:\\fx\\python.exe' and cfg['model'] == 'keep-me'
            agents = (codex / 'AGENTS.md').read_text()
            assert agents.count(install.BEGIN) == 1 and 'Houdini rules' in agents
        finally:
            install.server_script = orig
        print('SELF TEST PASSED: dry-run no writes, Codex command/args fix with custom timeouts/env kept, other MCP servers kept, rules block once.')


def main():
    parser = argparse.ArgumentParser(description='Update mcp-aftereffects on a computer where it is already installed.')
    parser.add_argument('--check-only', action='store_true', help='Show installed vs latest version and config state; change nothing')
    parser.add_argument('--dry-run', action='store_true', help='Show what would be updated/refreshed; change nothing')
    parser.add_argument('--offline', action='store_true', help='Install from the local packages folder only')
    parser.add_argument('--version', metavar='VER', help='Install a specific npm version instead of the latest')
    parser.add_argument('--skip-config', action='store_true', help='Only upgrade the package; do not refresh the agent/Codex config')
    parser.add_argument('--no-agent', action='store_true', help='Do not re-run mcp-aftereffects install-agent')
    parser.add_argument('--self-test', action='store_true', help='Test refresh logic in a temporary directory only')
    parser.add_argument('--no-pause', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    if os.name != 'nt':
        raise RuntimeError('This updater targets Windows.')
    runtime = install.runtime_dir()
    print('After Effects MCP runtime:', runtime)
    if not install.server_script().is_file():
        print('\nAfter Effects MCP is not installed on this computer (runtime package not found).')
        print('Please run install.bat first, then use update.bat for future updates.')
        return 3
    if args.version and not install.VERSION_RE.match(args.version):
        print('Invalid --version value:', args.version)
        return 1
    node, node_ver = install.find_node()
    if not node:
        raise RuntimeError('Node.js 24+ was not found. Install it from https://nodejs.org/ and retry.')
    offline = args.offline or os.environ.get('AEMCP_OFFLINE') == '1'
    readonly = args.check_only or args.dry_run
    home = install.codex_home()
    installs = install.detect_ae_installs()
    ae_exe = installs[0][1] if installs else None

    print('\n== Current versions ==')
    before = install.installed_version()
    print('  Node.js:                 ', '.'.join(map(str, node_ver)), node)
    print('  mcp-aftereffects:        ', before, '(npm package of kumoproductions/mcp-aftereffects)')
    latest = install.latest_version(offline)
    if args.version:
        print('  target:                   ' + args.version, '(pinned)')
    elif latest:
        print('  latest on npm:           ', latest, '(up to date)' if latest == before else '(update available)')
    else:
        print('  latest on npm:            unknown (offline or network unavailable)')

    print('\n== Running processes ==')
    ae = preflight()
    print('After Effects installations:', ', '.join(str(y) for y, _ in installs) or 'none')
    print('Resident agent stubs:', ', '.join(str(p) for p in install.agent_stub_paths()) or 'none')

    if readonly:
        if not args.skip_config:
            print('\n== Configuration state' + (' (dry-run preview)' if args.dry_run else '') + ' ==')
            if not args.no_agent:
                install.install_agent(node, True)
            print('-- Codex configuration --')
            install.refresh_codex(node, home, True, fresh=False, ae_exe=ae_exe)
        print('\n== Sanity check ==')
        install.sanity(node, installs)
        print('\nCHECK ONLY: nothing was modified.' if args.check_only else '\nDRY RUN: nothing was modified.')
        return 0

    print('\n== Update', install.PACKAGE, '==')
    spec = f'{install.PACKAGE}@{args.version}' if args.version else f'{install.PACKAGE}@latest'
    install.npm_install(spec, offline)
    after = install.installed_version()
    print(f'  mcp-aftereffects: {before} -> {after}' + (' (already up to date)' if before == after else ' (changed)'))

    if not args.skip_config:
        if not args.no_agent:
            print('\n== Refresh resident agent ==')
            install.install_agent(node, False)
        print('\n== Refresh Codex configuration ==')
        install.refresh_codex(node, home, False, fresh=False, ae_exe=ae_exe)
        install.write_metadata({
            **install.read_metadata(),
            'package': install.PACKAGE,
            'version': after,
            'node': str(node),
            'server': str(install.server_script()),
            'ae_exe': str(ae_exe) if ae_exe else install.read_metadata().get('ae_exe', ''),
            'updated_at': datetime.datetime.now().isoformat(timespec='seconds'),
        })
    else:
        print('\n--skip-config: agent and Codex configuration left unchanged.')

    print('\n== Sanity check ==')
    ok = install.sanity(node, installs)
    if ae:
        print('  After Effects is running - restart it so the updated resident agent is loaded.')
    print('\n' + ('SUCCESS.' if ok else 'FINISHED WITH WARNINGS (see sanity check above).') +
          ' Restart After Effects and Codex/MCP clients to load the updated MCP.')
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
