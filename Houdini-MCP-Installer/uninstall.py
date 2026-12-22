"""Uninstall the portable Houdini MCP setup: Codex registration, user packages, and runtime."""
import argparse
import datetime
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import tomllib
import traceback

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import install  # noqa: E402
import update  # noqa: E402

STAMP = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
SERVER_NAME = 'fxhoudini'
BEGIN, END = update.BEGIN, update.END


def houdini_mcp_root():
    return Path(os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData/Local'))) / 'HoudiniMCP'


def runtime_dir():
    return houdini_mcp_root() / 'runtime'


def codex_home():
    return Path(os.environ.get('CODEX_HOME', str(Path.home() / '.codex')))


def backup(path, dry=False):
    if path.exists():
        copy = path.with_name(path.name + '.before-houdini-mcp-' + STAMP + '.bak')
        if dry:
            print('  [dry-run] would back up:', path)
        else:
            shutil.copy2(path, copy)
            print('  Backup:', copy)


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


def confirm(yes, dry):
    if dry or yes:
        return True
    print('This will remove the Houdini MCP runtime, Houdini package files, and the Codex fxhoudini registration.')
    print('Other MCP servers and unrelated files are kept. Type YES to continue.')
    try:
        answer = input('> ').strip()
    except EOFError:
        answer = ''
    if answer != 'YES':
        print('Cancelled. Nothing was modified.')
        return False
    return True


def remove_codex_server(home, dry):
    target = home / 'config.toml'
    if not target.exists():
        print('  Codex config not found:', target)
    else:
        old = target.read_text(encoding='utf-8-sig')
        data = tomllib.loads(old)
        servers = data.get('mcp_servers', {})
        if SERVER_NAME not in servers:
            print('  OK (already absent): Codex', SERVER_NAME, target)
        else:
            pattern = rf'(?ms)^\[mcp_servers\.{SERVER_NAME}(?:\.[^\]\r\n]+)?\][^\r\n]*\r?\n.*?(?=^\[|\Z)'
            new = re.sub(pattern, '', old)
            new = re.sub(r'\n{3,}', '\n\n', new).rstrip() + '\n'
            parsed = tomllib.loads(new)
            for key, value in data.items():
                if key != 'mcp_servers':
                    assert parsed.get(key) == value, 'unrelated top-level config changed'
            for name, value in servers.items():
                if name != SERVER_NAME:
                    assert parsed.get('mcp_servers', {}).get(name) == value, f'other MCP server changed: {name}'
            assert SERVER_NAME not in parsed.get('mcp_servers', {})
            write_if_changed(target, new, dry, 'Codex config')
    agents = home / 'AGENTS.md'
    if not agents.exists():
        print('  Codex AGENTS.md not found:', agents)
        return
    text = agents.read_text(encoding='utf-8-sig')
    if BEGIN not in text:
        print('  OK (already absent): Codex AGENTS.md rules', agents)
        return
    stripped = re.sub(re.escape(BEGIN) + r'.*?' + re.escape(END), '', text, flags=re.S).rstrip()
    write_if_changed(agents, (stripped + '\n') if stripped else '', dry, 'Codex AGENTS.md rules')


def remove_packages(prefs, dry):
    if not prefs:
        print('  No Houdini 20.5+ user preferences folder found.')
        return
    for pref in prefs:
        target = Path(pref) / 'packages' / 'fxhoudinimcp.json'
        if not target.exists():
            print('  OK (already absent): Houdini package', target)
            continue
        print('  ' + ('[dry-run] would remove: ' if dry else 'Remove: ') + 'Houdini package', target)
        if not dry:
            backup(target, dry)
            target.unlink()


def remove_tree(path, dry, label):
    path = Path(path)
    if not path.exists():
        print('  OK (already absent):', label, path)
        return True
    print('  ' + ('[dry-run] would remove: ' if dry else 'Remove: ') + label, path)
    if dry:
        return True
    try:
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
        return True
    except OSError as e:
        print('  WARNING: could not remove', path, '-', e)
        print('           Close Houdini and Codex/MCP clients, then run uninstall.bat again.')
        return False


def uninstall(dry=False):
    installs = install.detect_houdini()
    prefs = update.detect_prefs(installs)
    print('Houdini installations:', ', '.join(str(p) for p in installs) or 'none')
    print('Houdini user folders:', ', '.join(str(p) for p in prefs) or 'none')
    print('\n== Houdini packages ==')
    remove_packages(prefs, dry)
    print('\n== Codex configuration ==')
    remove_codex_server(codex_home(), dry)
    print('\n== Runtime ==')
    ok = remove_tree(houdini_mcp_root(), dry, 'Houdini MCP runtime')
    return ok


def self_test():
    with tempfile.TemporaryDirectory(prefix='houdini-mcp-uninstall-test-') as temp:
        root = Path(temp)
        pref = root / 'Documents' / 'houdini21.0'
        (pref / 'packages').mkdir(parents=True)
        (pref / 'packages' / 'fxhoudinimcp.json').write_text('{"env":[]}\n', encoding='utf-8')
        (pref / 'packages' / 'other.json').write_text('{}\n', encoding='utf-8')
        runtime = root / 'HoudiniMCP' / 'runtime'
        runtime.mkdir(parents=True)
        (runtime / 'marker.txt').write_text('runtime\n', encoding='utf-8')
        (pref / 'keep.txt').write_text('keep\n', encoding='utf-8')
        codex = root / 'codex'
        codex.mkdir()
        fixture = ('model = "keep-me"\n[mcp_servers.other]\ncommand = "other"\n'
                   '[mcp_servers.fxhoudini]\ncommand = "C:\\\\fx\\\\python.exe"\nargs = ["-m", "fxhoudinimcp"]\n'
                   '[mcp_servers.fxhoudini.env]\nHYTHON = "C:\\\\H\\\\hython.exe"\n'
                   '[mcp_servers.blender]\ncommand = "b"\n'
                   '[projects."test"]\ntrust_level = "trusted"\n')
        (codex / 'config.toml').write_text(fixture, encoding='utf-8')
        (codex / 'AGENTS.md').write_text(
            'Keep existing instructions.\n\n<!-- houdini-mcp-installer:start -->\nHoudini rules\n<!-- houdini-mcp-installer:end -->\n'
            '<!-- blender-mcp-installer:start -->\nBlender rules\n<!-- blender-mcp-installer:end -->\n',
            encoding='utf-8')
        remove_packages([pref], True)
        remove_codex_server(codex, True)
        remove_tree(root / 'HoudiniMCP', True, 'Houdini MCP runtime')
        assert (pref / 'packages' / 'fxhoudinimcp.json').is_file(), 'dry-run removed package'
        assert (codex / 'config.toml').read_text(encoding='utf-8') == fixture, 'dry-run modified codex config'
        assert (root / 'HoudiniMCP').is_dir(), 'dry-run removed runtime'
        remove_packages([pref], False)
        remove_codex_server(codex, False)
        assert remove_tree(root / 'HoudiniMCP', False, 'Houdini MCP runtime')
        assert not (pref / 'packages' / 'fxhoudinimcp.json').exists()
        assert (pref / 'packages' / 'other.json').is_file()
        assert (pref / 'keep.txt').read_text(encoding='utf-8') == 'keep\n'
        cfg = tomllib.loads((codex / 'config.toml').read_text(encoding='utf-8'))
        assert cfg['model'] == 'keep-me' and cfg['projects']['test']['trust_level'] == 'trusted'
        assert cfg['mcp_servers']['other']['command'] == 'other'
        assert cfg['mcp_servers']['blender']['command'] == 'b'
        assert SERVER_NAME not in cfg['mcp_servers']
        agents = (codex / 'AGENTS.md').read_text(encoding='utf-8')
        assert BEGIN not in agents and 'Keep existing instructions.' in agents and 'Blender rules' in agents
        assert not (root / 'HoudiniMCP').exists()
        assert list(codex.glob('*.bak')), 'backup missing'
        remove_packages([pref], False)
        remove_codex_server(codex, False)
        print('SELF TEST PASSED: dry-run no writes, package/runtime/Codex removal, other MCP servers and AGENTS.md kept, second uninstall is idempotent.')


def main():
    parser = argparse.ArgumentParser(description='Uninstall the portable Houdini MCP setup.')
    parser.add_argument('--dry-run', action='store_true', help='Preview the uninstall without changing files')
    parser.add_argument('--yes', action='store_true', help='Do not ask for confirmation')
    parser.add_argument('--self-test', action='store_true', help='Test uninstall logic in a temporary directory only')
    parser.add_argument('--no-pause', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    if os.name != 'nt':
        raise RuntimeError('This uninstaller targets Windows.')
    print('Houdini MCP runtime:', runtime_dir())
    if not confirm(args.yes, args.dry_run):
        return 1
    ok = uninstall(dry=args.dry_run)
    if args.dry_run:
        print('\nDRY RUN: nothing was modified.')
        return 0
    print('\n' + ('SUCCESS.' if ok else 'FINISHED WITH WARNINGS (see messages above).') +
          ' Restart Houdini and Codex. Backup .bak files were left in place.')
    return 0 if ok else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception:
        report = traceback.format_exc()
        print(report)
        try:
            with (HERE / 'uninstall.log').open('a', encoding='utf-8') as log:
                log.write(datetime.datetime.now().isoformat() + '\n' + report + '\n')
        finally:
            sys.exit(1)
