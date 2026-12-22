"""Uninstall MCP for Blender: addons, Codex registration, and the local runtime."""
import argparse
import datetime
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
sys.path.insert(0, str(HERE))
import install  # noqa: E402

STAMP = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
SERVER_NAME = install.SERVER_NAME
BEGIN, END = install.BEGIN, install.END


def blender_mcp_root():
    return Path(os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData/Local'))) / 'BlenderMCP'


def backup(path, dry=False):
    if path.exists():
        copy = path.with_name(path.name + '.before-blender-mcp-' + STAMP + '.bak')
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
    print('This will remove the Blender MCP runtime, MCP for Blender addons, and the Codex blender registration.')
    print('Other MCP servers and unrelated addons are kept. Type YES to continue.')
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


DISABLE_SCRIPT = r"""
import json, sys
import addon_utils, bpy
module = sys.argv[sys.argv.index("--") + 1]
result = {"disabled": False, "error": None}
try:
    enabled = {a.module for a in bpy.context.preferences.addons}
    if module in enabled:
        addon_utils.disable(module, default_set=True)
        bpy.ops.wm.save_userpref()
        result["disabled"] = True
    else:
        result["disabled"] = True
except Exception as e:
    result["error"] = str(e)
print("BMCP_DISABLE_RESULT " + json.dumps(result))
"""


def addon_remove_path(target):
    target = Path(target)
    if target.name == '__init__.py':
        return target.parent
    return target


def disable_addons(installs, copies, dry):
    exe_by_ver = dict(installs)
    if install.blender_running():
        print('  Blender is open; addon files will still be removed. Restart Blender afterwards.')
        return
    done = set()
    for ver, target in copies:
        if ver not in exe_by_ver or (ver, target) in done:
            continue
        done.add((ver, target))
        module = install.module_name(target)
        if dry:
            print(f'  [dry-run] would try to disable {module} in Blender {ver[0]}.{ver[1]}')
            continue
        if not install.safe_to_save_prefs(ver):
            print(f'  Blender {ver[0]}.{ver[1]} has no saved preferences yet; skipping disable.')
            continue
        try:
            proc = subprocess.run([str(exe_by_ver[ver]), '--background', '--python-expr', DISABLE_SCRIPT, '--', module],
                                  capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=180,
                                  env={**os.environ, 'BLENDERMCP_NO_UPDATE_CHECK': '1'})
        except (OSError, subprocess.TimeoutExpired) as e:
            print(f'  WARNING: could not run Blender {ver[0]}.{ver[1]} to disable the addon: {e}')
            continue
        line = next((l for l in (proc.stdout or '').splitlines() if l.startswith('BMCP_DISABLE_RESULT ')), None)
        if not line:
            print(f'  WARNING: Blender {ver[0]}.{ver[1]} did not report a disable result.')
            continue
        print(f'  Disabled addon in Blender {ver[0]}.{ver[1]}:', module)


def find_installed_addons(user_versions):
    copies = []
    for ver, vdir in user_versions.items():
        for sub in (vdir / 'scripts/addons', vdir / 'extensions/user_default'):
            copies += [(ver, p) for p in install.find_addon_copies(sub)]
    return copies


def remove_addons(copies, dry):
    if not copies:
        print('  No MCP for Blender addon copies found.')
        return True
    ok = True
    seen = set()
    for ver, target in copies:
        path = addon_remove_path(target)
        if path in seen:
            continue
        seen.add(path)
        print('  ' + ('[dry-run] would remove: ' if dry else 'Remove: ') + f'Blender {ver[0]}.{ver[1]} addon', path)
        if dry:
            continue
        try:
            if path.is_file():
                backup(path, dry)
                path.unlink()
            elif path.is_dir():
                shutil.rmtree(path)
        except OSError as e:
            print('  WARNING: could not remove', path, '-', e)
            ok = False
    return ok


def remove_tree(path, dry, label):
    path = Path(path)
    if not path.exists():
        print('  OK (already absent):', label, path)
        return True
    print('  ' + ('[dry-run] would remove: ' if dry else 'Remove: ') + label, path)
    if dry:
        return True
    try:
        shutil.rmtree(path)
        return True
    except OSError as e:
        print('  WARNING: could not remove', path, '-', e)
        print('           Close Blender and Codex/MCP clients, then run uninstall.bat again.')
        return False


def uninstall(dry=False):
    installs = install.detect_blender_installs()
    user_versions = install.detect_user_versions(installs)
    copies = find_installed_addons(user_versions)
    print('Detected Blender installations:', ', '.join(f'{v[0]}.{v[1]} ({e})' for v, e in installs) or 'none')
    print('Blender user folders:', install.blender_config_base())
    print('\n== Disable addon ==')
    disable_addons(installs, copies, dry)
    print('\n== Blender addon ==')
    ok = remove_addons(copies, dry)
    print('\n== Codex configuration ==')
    remove_codex_server(install.codex_home(), dry)
    print('\n== Runtime ==')
    ok &= remove_tree(blender_mcp_root(), dry, 'Blender MCP runtime')
    return ok


def self_test():
    with tempfile.TemporaryDirectory(prefix='blender-mcp-uninstall-test-') as temp:
        root = Path(temp)
        v42 = root / 'Blender/4.2'
        (v42 / 'scripts/addons').mkdir(parents=True)
        (v42 / 'scripts/addons/blender_mcp.py').write_text('bl_info = {"name": "MCP for Blender"}\n', encoding='utf-8')
        (v42 / 'scripts/addons/other_addon.py').write_text('bl_info = {"name": "Other"}\n', encoding='utf-8')
        v51 = root / 'Blender/5.1'
        ext = v51 / 'extensions/user_default/blender_mcp_ext'
        ext.mkdir(parents=True)
        (ext / '__init__.py').write_text('bl_info = {"name": "Blender MCP"}\n', encoding='utf-8')
        copies = find_installed_addons({(4, 2): v42, (5, 1): v51})
        assert any(p.name == 'blender_mcp.py' for _v, p in copies)
        assert any(p.name == '__init__.py' for _v, p in copies)
        runtime = root / 'BlenderMCP' / 'runtime'
        runtime.mkdir(parents=True)
        (runtime / 'marker.txt').write_text('runtime\n', encoding='utf-8')
        codex = root / 'codex'
        codex.mkdir()
        fixture = ('model = "keep-me"\n[mcp_servers.fxhoudini]\ncommand = "C:\\\\fx\\\\python.exe"\n'
                   '[mcp_servers.blender]\ncommand = "b"\nargs = ["-m", "blender_mcp"]\n'
                   '[projects."test"]\ntrust_level = "trusted"\n')
        (codex / 'config.toml').write_text(fixture, encoding='utf-8')
        (codex / 'AGENTS.md').write_text(
            '<!-- houdini-mcp-installer:start -->\nHoudini rules\n<!-- houdini-mcp-installer:end -->\n'
            '<!-- blender-mcp-installer:start -->\nBlender rules\n<!-- blender-mcp-installer:end -->\n',
            encoding='utf-8')
        remove_addons(copies, True)
        remove_codex_server(codex, True)
        remove_tree(root / 'BlenderMCP', True, 'Blender MCP runtime')
        assert (v42 / 'scripts/addons/blender_mcp.py').is_file(), 'dry-run removed addon'
        assert (codex / 'config.toml').read_text(encoding='utf-8') == fixture, 'dry-run modified codex config'
        remove_addons(copies, False)
        remove_codex_server(codex, False)
        assert remove_tree(root / 'BlenderMCP', False, 'Blender MCP runtime')
        assert not (v42 / 'scripts/addons/blender_mcp.py').exists()
        assert (v42 / 'scripts/addons/other_addon.py').is_file()
        assert not ext.exists()
        cfg = tomllib.loads((codex / 'config.toml').read_text(encoding='utf-8'))
        assert cfg['model'] == 'keep-me' and cfg['mcp_servers']['fxhoudini']['command'] == 'C:\\fx\\python.exe'
        assert SERVER_NAME not in cfg['mcp_servers']
        agents = (codex / 'AGENTS.md').read_text(encoding='utf-8')
        assert BEGIN not in agents and 'Houdini rules' in agents
        assert not (root / 'BlenderMCP').exists()
        remove_addons(find_installed_addons({(4, 2): v42, (5, 1): v51}), False)
        remove_codex_server(codex, False)
        print('SELF TEST PASSED: dry-run no writes, addon/runtime/Codex removal, other addons and MCP servers kept, second uninstall is idempotent.')


def main():
    parser = argparse.ArgumentParser(description='Uninstall MCP for Blender.')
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
    print('Blender MCP runtime:', install.runtime_dir())
    if not confirm(args.yes, args.dry_run):
        return 1
    ok = uninstall(dry=args.dry_run)
    if args.dry_run:
        print('\nDRY RUN: nothing was modified.')
        return 0
    print('\n' + ('SUCCESS.' if ok else 'FINISHED WITH WARNINGS (see messages above).') +
          ' Restart Blender and Codex. Backup .bak files were left in place.')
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
