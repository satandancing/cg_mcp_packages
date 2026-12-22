"""Refresh the built-in Cinema 4D MCP token/port and Codex settings on an already-configured Windows machine."""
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
    c4d = [(n, pid) for n, pid in procs if n in ('cinema 4d.exe', 'cinema 4d')]
    pids = listeners(port)
    print('Running Cinema 4D processes:', ', '.join(f'{n} (PID {pid})' for n, pid in c4d) or 'none')
    print(f'Cinema 4D MCP listener on port {port}:', ', '.join(f'PID {pid}' for pid in pids) or 'none')
    if c4d:
        print('NOTE: Cinema 4D is running. Save your work if you need to restart it after changing MCP preferences.')
    return c4d


def self_test():
    with tempfile.TemporaryDirectory(prefix='c4d-mcp-update-test-') as temp:
        root = Path(temp)
        prefs = root / 'Maxon' / 'Maxon Cinema 4D 2026_TESTHASH' / 'prefs' / 'mcp'
        prefs.mkdir(parents=True)
        (prefs / 'token').write_text('first-token-1111\n', encoding='utf-8')
        os.environ['C4D_PREFS_ROOT'] = str(root / 'Maxon')
        os.environ.pop('C4D_PREFS', None)
        os.environ.pop('C4D_MCP_TOKEN', None)
        token, _path = install.read_token()
        assert token == 'first-token-1111'
        (prefs / 'token').write_text('second-token-2222\n', encoding='utf-8')
        token, _path = install.read_token()
        assert token == 'second-token-2222'
        codex = root / 'codex'
        codex.mkdir()
        fixture = ('model = "keep-me"\n[mcp_servers.fxhoudini]\ncommand = "C:\\\\fx\\\\python.exe"\n'
                   '[mcp_servers.cinema4d]\nurl = "http://127.0.0.1:5556/mcp"\n'
                   'http_headers = { "Authorization" = "Bearer first-token-1111" }\n'
                   'startup_timeout_sec = 90\ntool_timeout_sec = 300\n'
                   '[projects."test"]\ntrust_level = "trusted"\n')
        (codex / 'config.toml').write_text(fixture)
        (codex / 'AGENTS.md').write_text('<!-- houdini-mcp-installer:start -->\nHoudini rules\n<!-- houdini-mcp-installer:end -->\n')
        install.refresh_codex(install.endpoint_url('127.0.0.1', 5556), token, codex, True, fresh=False)
        assert (codex / 'config.toml').read_text() == fixture, 'dry-run modified codex config'
        for _ in range(2):
            install.refresh_codex(install.endpoint_url('127.0.0.1', 5556), token, codex, False, fresh=False)
        cfg = tomllib.loads((codex / 'config.toml').read_text())
        server = cfg['mcp_servers']['cinema4d']
        assert server['url'] == 'http://127.0.0.1:5556/mcp'
        assert server['http_headers']['Authorization'] == 'Bearer second-token-2222'
        assert server['startup_timeout_sec'] == 90 and server['tool_timeout_sec'] == 300
        assert cfg['mcp_servers']['fxhoudini']['command'] == 'C:\\fx\\python.exe' and cfg['model'] == 'keep-me'
        agents = (codex / 'AGENTS.md').read_text()
        assert agents.count(install.BEGIN) == 1 and 'Houdini rules' in agents
        print('SELF TEST PASSED: token re-read, dry-run no writes, Codex URL/token refresh with custom timeouts kept, other MCP servers kept, rules block once.')


def main():
    parser = argparse.ArgumentParser(description='Refresh the built-in Cinema 4D MCP Codex configuration.')
    parser.add_argument('--check-only', action='store_true', help='Show Cinema 4D, token, port and Codex state; change nothing')
    parser.add_argument('--dry-run', action='store_true', help='Show what would be refreshed; change nothing')
    parser.add_argument('--skip-config', action='store_true', help='Do not refresh Codex config / AGENTS.md')
    parser.add_argument('--self-test', action='store_true', help='Test refresh logic in a temporary directory only')
    parser.add_argument('--no-pause', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    if os.name != 'nt':
        raise RuntimeError('This updater targets Windows.')
    meta = install.read_metadata()
    print('Cinema 4D MCP install record:', install.metadata_path())
    if not meta:
        print('\nCinema 4D MCP is not configured on this computer (install record not found).')
        print('Please run install.bat first, then use update.bat to refresh the token, port and Codex settings.')
        return 3
    readonly = args.check_only or args.dry_run
    home = install.codex_home()
    installs = install.detect_c4d_installs()
    prefs_dirs = install.detect_prefs_dirs()
    token, token_path = install.read_token()
    host = os.environ.get('C4D_MCP_HOST') or meta.get('host') or install.DEFAULT_HOST
    port = install.detect_port(prefs_dirs, home)
    url = install.endpoint_url(host, port)

    print('\n== Current state ==')
    print('  Cinema 4D:     ', ', '.join(f'{v[0]}.{v[1]} ({exe})' for v, exe in installs) or 'none')
    print('  Preferences:   ', ', '.join(str(p) for p in prefs_dirs) or 'none')
    print('  Token:         ', (install.mask_token(token) + ' from ' + str(token_path or 'C4D_MCP_TOKEN')) if token else 'MISSING')
    print('  Endpoint:      ', url)
    print('  Previous URL:  ', meta.get('url', 'unknown'))
    print('  Server source:  built into Cinema 4D 2026.4+ (no separate package to upgrade)')

    print('\n== Running processes ==')
    preflight(port)

    if readonly:
        if not args.skip_config:
            print('\n== Configuration state' + (' (dry-run preview)' if args.dry_run else '') + ' ==')
            if token:
                install.refresh_codex(url, token, home, True, fresh=False)
            else:
                print('  WARNING: no MCP token; Codex configuration cannot be refreshed.')
        print('\n== Sanity check ==')
        if token:
            install.sanity(installs, prefs_dirs, token, token_path, url, home)
        print('\nCHECK ONLY: nothing was modified.' if args.check_only else '\nDRY RUN: nothing was modified.')
        return 0

    if not token:
        print('\nNo MCP token found. Start Cinema 4D once so it can create prefs\\mcp\\token, then run update.bat again.')
        return 1

    if not args.skip_config:
        print('\n== Refresh Codex configuration ==')
        install.refresh_codex(url, token, home, False, fresh=False)
        install.write_metadata({
            **meta,
            'url': url,
            'host': host,
            'port': port,
            'prefs': str(token_path.parent.parent.parent) if token_path else meta.get('prefs', ''),
            'token_file': str(token_path) if token_path else meta.get('token_file', ''),
            'c4d_exe': str(installs[0][1]) if installs else meta.get('c4d_exe', ''),
            'c4d_version': f'{installs[0][0][0]}.{installs[0][0][1]}' if installs else meta.get('c4d_version', ''),
            'updated_at': datetime.datetime.now().isoformat(timespec='seconds'),
        })
    else:
        print('\n--skip-config: Codex configuration left unchanged.')

    print('\n== Sanity check ==')
    ok = install.sanity(installs, prefs_dirs, token, token_path, url, home)
    print('\n' + ('SUCCESS.' if ok else 'FINISHED WITH WARNINGS (see sanity check above).') +
          ' If the token or port changed, fully quit and restart Codex. Cinema 4D must be running with Allow MCP Server enabled.')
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
