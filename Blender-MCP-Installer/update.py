"""Update MCP for Blender and refresh installer-managed addon/Codex settings on an already-installed Windows machine."""
import argparse
import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import tomllib
import traceback
import urllib.request

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import install  # noqa: E402

PACKAGE = install.PACKAGE


def log_error(report):
    try:
        with (HERE / 'update.log').open('a', encoding='utf-8') as log:
            log.write(datetime.datetime.now().isoformat() + '\n' + report + '\n')
    except OSError:
        pass


def latest_version(offline):
    if offline:
        return None
    for base in ('https://pypi.org/pypi', 'https://pypi.tuna.tsinghua.edu.cn/pypi'):
        try:
            with urllib.request.urlopen(base + f'/{PACKAGE}/json', timeout=15) as resp:
                return json.load(resp)['info']['version']
        except Exception:
            continue
    return None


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


def configured_port(home):
    port = os.environ.get('BLENDER_PORT')
    try:
        cfg = tomllib.loads((home / 'config.toml').read_text(encoding='utf-8-sig'))
        port = cfg.get('mcp_servers', {}).get(install.SERVER_NAME, {}).get('env', {}).get('BLENDER_PORT', port)
    except (OSError, ValueError):
        pass
    try:
        return int(port) if port else 9876
    except ValueError:
        return 9876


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


def preflight(port):
    procs = processes()
    blender = [(n, pid) for n, pid in procs if n == 'blender.exe']
    mcp_exe = [(n, pid) for n, pid in procs if n in ('blender-mcp.exe', 'mcp-for-blender.exe')]
    pids = listeners(port)
    print('Running Blender processes:', ', '.join(f'{n} (PID {pid})' for n, pid in blender) or 'none')
    print('Running MCP stdio server processes (blender-mcp.exe / mcp-for-blender.exe):', ', '.join(f'{n} (PID {pid})' for n, pid in mcp_exe) or 'none')
    print(f'Blender addon socket listener on port {port}:', ', '.join(f'PID {pid}' for pid in pids) or 'none')
    if mcp_exe:
        print('NOTE: an MCP client (e.g. Codex) is running the Blender MCP server. If pip reports "file in use",')
        print('      close the MCP client and run update.bat again.')
    if blender:
        print('NOTE: Blender is running. Save your work; restart Blender after the update so the new addon is loaded.')
    return blender


def self_test():
    with tempfile.TemporaryDirectory(prefix='blender-mcp-update-test-') as temp:
        root = Path(temp)
        src = root / 'addon.py'
        src.write_text('bl_info = {\n    "name": "MCP for Blender",\n    "version": (2, 9),\n}\nADDON_PROTOCOL_VERSION = 22\n')
        v = root / 'Blender/4.3'
        (v / 'scripts/addons').mkdir(parents=True)
        (v / 'scripts/addons/addon.py').write_text('bl_info = {"name": "MCP for Blender", "version": (1, 2)}\n')
        (v / 'scripts/addons/keep.py').write_text('# unrelated\n')
        uv = {(4, 3): v}
        install.sync_addons(src, uv, True)
        assert 'version": (1, 2)' in (v / 'scripts/addons/addon.py').read_text(), 'dry-run modified addon'
        install.sync_addons(src, uv, False)
        install.sync_addons(src, uv, False)
        assert (v / 'scripts/addons/addon.py').read_bytes() == src.read_bytes()
        assert not (v / 'scripts/addons' / install.ADDON_FILENAME).exists(), 'duplicate copy'
        assert (v / 'scripts/addons/keep.py').read_text() == '# unrelated\n'
        codex = root / 'codex'
        codex.mkdir()
        fixture = ('model = "keep-me"\n[mcp_servers.fxhoudini]\ncommand = "C:\\\\fx\\\\python.exe"\n'
                   '[mcp_servers.blender]\ncommand = "uvx"\nargs = ["mcp-for-blender"]\nstartup_timeout_sec = 90\ntool_timeout_sec = 300\n'
                   '[mcp_servers.blender.env]\nBLENDER_HOST = "127.0.0.1"\nBLENDER_PORT = "9877"\n'
                   '[projects."test"]\ntrust_level = "trusted"\n')
        (codex / 'config.toml').write_text(fixture)
        (codex / 'AGENTS.md').write_text('<!-- houdini-mcp-installer:start -->\nHoudini rules\n<!-- houdini-mcp-installer:end -->\n')
        py = root / 'runtime/Scripts/python.exe'
        install.refresh_codex(py, codex, True, fresh=False)
        assert (codex / 'config.toml').read_text() == fixture, 'dry-run modified codex config'
        for _ in range(2):
            install.refresh_codex(py, codex, False, fresh=False)
        cfg = tomllib.loads((codex / 'config.toml').read_text())
        b = cfg['mcp_servers']['blender']
        assert b['command'] == str(py) and b['args'] == ['-m', 'blender_mcp']
        assert b['startup_timeout_sec'] == 90 and b['tool_timeout_sec'] == 300
        assert b['env'] == {'BLENDER_HOST': '127.0.0.1', 'BLENDER_PORT': '9877'}
        assert cfg['mcp_servers']['fxhoudini']['command'] == 'C:\\fx\\python.exe' and cfg['model'] == 'keep-me'
        agents = (codex / 'AGENTS.md').read_text()
        assert agents.count(install.BEGIN) == 1 and 'Houdini rules' in agents
        assert configured_port(codex) == 9877
        codex2 = root / 'codex2'
        codex2.mkdir()
        (codex2 / 'config.toml').write_text('model = "x"\n')
        install.refresh_codex(py, codex2, False, fresh=False)
        assert tomllib.loads((codex2 / 'config.toml').read_text())['mcp_servers']['blender']['command'] == str(py)
        print('SELF TEST PASSED: addon refresh in place (idempotent), dry-run no writes, Codex command/args fix with custom timeouts/env kept, fxhoudini and Houdini rules kept, rules block once.')


def main():
    parser = argparse.ArgumentParser(description='Update MCP for Blender on a computer where it is already installed.')
    parser.add_argument('--check-only', action='store_true', help='Show installed vs latest version and config state; change nothing')
    parser.add_argument('--dry-run', action='store_true', help='Show what would be updated/refreshed; change nothing')
    parser.add_argument('--offline', action='store_true', help='Install from the local wheels folder only')
    parser.add_argument('--version', metavar='VER', help='Install a specific mcp-for-blender version instead of the latest')
    parser.add_argument('--skip-config', action='store_true', help='Only upgrade the package; do not refresh the addon/Codex config')
    parser.add_argument('--enable', action='store_true', help='Also (re-)enable the addon in installed Blender versions via background mode')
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
    print('Blender MCP runtime:', runtime)
    if not python.exists():
        print('\nBlender MCP is not installed on this computer (runtime Python not found).')
        print('Please run install.bat first, then use update.bat for future updates.')
        return 3
    if args.version and not re.fullmatch(r'\d+(\.\d+)*((a|b|rc)\d+)?(\.post\d+)?', args.version):
        print('Invalid --version value:', args.version)
        return 1
    offline = args.offline or os.environ.get('BLENDERMCP_OFFLINE') == '1'
    readonly = args.check_only or args.dry_run
    home = install.codex_home()

    print('\n== Current versions ==')
    before_pkg, before_mcp = install.dist_version(python, PACKAGE), install.dist_version(python, 'mcp')
    before_legacy = install.dist_version(python, install.LEGACY_PACKAGE)
    print('  mcp-for-blender:', before_pkg, '(PyPI package of ahujasid/mcp-for-blender)')
    print('  blender-mcp:    ', before_legacy, '(legacy name)')
    print('  mcp:            ', before_mcp)
    try:
        src = install.bundled_addon(python)
        print('  bundled addon:  ', install.addon_version_label(src))
    except Exception as e:
        print('  bundled addon:   unavailable:', str(e).strip().splitlines()[-1])
    latest = latest_version(offline)
    if args.version:
        print('  target:          mcp-for-blender==' + args.version, '(pinned)')
    elif latest:
        print('  latest on PyPI: ', latest, '(up to date)' if latest == before_pkg else '(update available)')
    else:
        print('  latest on PyPI:  unknown (offline or network unavailable)')

    print('\n== Running processes ==')
    port = configured_port(home)
    blender = preflight(port)

    installs = install.detect_blender_installs()
    user_versions = install.detect_user_versions(installs)
    print('Blender installations:', ', '.join(f'{v[0]}.{v[1]}' for v, _ in installs) or 'none')

    if readonly:
        if before_pkg == 'not installed':
            print('\nWARNING: mcp-for-blender is not installed in the runtime; run update.bat (without --check-only) or install.bat.')
        if not args.skip_config:
            print('\n== Configuration state' + (' (dry-run preview)' if args.dry_run else '') + ' ==')
            try:
                print('-- Blender addon --')
                install.sync_addons(install.bundled_addon(python), user_versions, True)
            except Exception as e:
                print('  WARNING:', e)
            if args.enable:
                install.enable_addons(installs, user_versions, True)
            print('-- Codex configuration --')
            install.refresh_codex(python, home, True, fresh=False)
        print('\n== Sanity check ==')
        if before_pkg != 'not installed':
            install.sanity(python, user_versions)
        print('\nCHECK ONLY: nothing was modified.' if args.check_only else '\nDRY RUN: nothing was modified.')
        return 0

    print('\n== Update mcp-for-blender ==')
    spec = f'{PACKAGE}=={args.version}' if args.version else PACKAGE
    install.pip_install(python, spec, args.offline)
    after_pkg, after_mcp = install.dist_version(python, PACKAGE), install.dist_version(python, 'mcp')
    print(f'  mcp-for-blender: {before_pkg} -> {after_pkg}' + (' (already up to date)' if before_pkg == after_pkg else ' (changed)'))
    print(f'  mcp:             {before_mcp} -> {after_mcp}' + (' (unchanged)' if before_mcp == after_mcp else ' (changed)'))
    print('  bundled addon:  ', install.addon_version_label(install.bundled_addon(python)))

    if not args.skip_config:
        print('\n== Refresh Blender addon ==')
        install.sync_addons(install.bundled_addon(python), user_versions, False)
        if args.enable:
            print('\n== Enable addon ==')
            install.enable_addons(installs, user_versions, False)
        print('\n== Refresh Codex configuration ==')
        install.refresh_codex(python, home, False, fresh=False)
    else:
        print('\n--skip-config: addon and Codex configuration left unchanged.')

    print('\n== Sanity check ==')
    ok = install.sanity(python, user_versions)
    if blender:
        print('  Blender is running - it keeps the OLD addon loaded until Blender is restarted.')
    print('\n' + ('SUCCESS.' if ok else 'FINISHED WITH WARNINGS (see sanity check above).') + ' Restart Blender and Codex/MCP clients to load the updated MCP.')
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
