"""Portable, user-scoped Windows installer for MCP for Blender (ahujasid/mcp-for-blender)."""
import argparse
import ast
import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tomllib
import traceback

HERE = Path(__file__).resolve().parent
STAMP = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
PACKAGE = 'mcp-for-blender'          # current PyPI name (blender-mcp was renamed; blender-mcp 2.x is only a shim)
LEGACY_PACKAGE = 'blender-mcp'
PYPI = 'https://pypi.org/simple'
MIRROR = 'https://pypi.tuna.tsinghua.edu.cn/simple'
ADDON_FILENAME = 'blender_mcp.py'    # same file name the upstream "install-addon" command uses
MIN_BLENDER = (3, 0)
SERVER_NAME = 'blender'
BEGIN, END = '<!-- blender-mcp-installer:start -->', '<!-- blender-mcp-installer:end -->'
ADDON_NAME_RE = re.compile(r"""["']name["']\s*:\s*["'](?:MCP for Blender|Blender MCP)["']""")
VERSION_DIR_RE = re.compile(r'^(\d+)\.(\d+)$')
RULES = '''
## Blender MCP workflow (portable installer)
For every Blender task, use the blender MCP server (MCP for Blender). Before modifying a scene, confirm Blender is reachable (e.g. get_scene_info); if it is not reachable, ask the user to open Blender and start the server in the "MCP for Blender" sidebar tab (N panel) instead of editing .blend files by other means. Preserve existing scene contents, including unsaved work. Save results as a separate copy unless the user requests overwriting. Never discard unsaved work or close user-owned Blender sessions.
'''


# ---------------------------------------------------------------- paths
def runtime_dir():
    return Path(os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData/Local'))) / 'BlenderMCP/runtime'


def codex_home():
    return Path(os.environ.get('CODEX_HOME', str(Path.home() / '.codex')))


def blender_config_base():
    if os.environ.get('BLENDER_USER_RESOURCES'):
        return Path(os.environ['BLENDER_USER_RESOURCES'])
    appdata = os.environ.get('APPDATA')
    return (Path(appdata) if appdata else Path.home() / 'AppData/Roaming') / 'Blender Foundation/Blender'


def version_tuple(name):
    m = re.match(r'(\d+)\.(\d+)', name)
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def detect_blender_installs():
    """Installed Blender executables (>= 3.0), newest first."""
    roots = []
    for key in ('ProgramFiles', 'ProgramFiles(x86)'):
        if os.environ.get(key):
            roots.append(Path(os.environ[key]) / 'Blender Foundation')
    found = {}
    for root in roots:
        for cand in (sorted(root.glob('Blender*')) if root.is_dir() else []):
            exe = cand / 'blender.exe'
            if not exe.is_file():
                continue
            ver = version_tuple(cand.name)
            if ver == (0, 0):
                ver = blender_exe_version(exe) or (0, 0)
            if ver >= MIN_BLENDER:
                found[ver] = exe
    custom = os.environ.get('BLENDER_EXE')
    if custom and Path(custom).is_file():
        ver = blender_exe_version(Path(custom))
        if ver and ver >= MIN_BLENDER:
            found[ver] = Path(custom)
    return sorted(found.items(), reverse=True)


def blender_exe_version(exe):
    try:
        out = subprocess.run([str(exe), '--version'], capture_output=True, text=True, errors='replace', timeout=60).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(r'Blender\s+(\d+)\.(\d+)', out or '')
    return (int(m.group(1)), int(m.group(2))) if m else None


def detect_user_versions(installs):
    """{version: version_dir} for existing Blender user folders plus folders of installed Blender versions."""
    base = blender_config_base()
    result = {}
    if base.is_dir():
        for child in base.iterdir():
            if child.is_dir() and VERSION_DIR_RE.match(child.name) and version_tuple(child.name) >= MIN_BLENDER:
                result[version_tuple(child.name)] = child
    for ver, _exe in installs:
        result.setdefault(ver, base / f'{ver[0]}.{ver[1]}')
    return dict(sorted(result.items(), reverse=True))


# ---------------------------------------------------------------- helpers
def backup(path, dry=False):
    if path.exists():
        copy = path.with_name(path.name + '.before-blender-mcp-' + STAMP + '.bak')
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


def pip_install(python, spec, offline):
    """Install/upgrade spec: official PyPI -> Tsinghua mirror -> local wheels folder."""
    wheels = HERE / 'wheels'
    base = [str(python), '-m', 'pip', 'install', '--upgrade', '--timeout', '25', '--retries', '1', spec]
    if offline or os.environ.get('BLENDERMCP_OFFLINE') == '1':
        if not wheels.is_dir():
            raise RuntimeError('Offline mode requested but no wheels folder found: ' + str(wheels))
        print('Offline mode: installing from', wheels, f'(the folder must contain {PACKAGE} and all its dependencies)')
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


def bundled_addon(python):
    code = 'import blender_mcp.addon_manager as a\nprint(a.get_bundled_addon_path())'
    p = subprocess.run([str(python), '-c', code], capture_output=True, text=True, encoding='utf-8', errors='replace')
    if p.returncode:
        raise RuntimeError('Cannot locate the bundled Blender addon inside the runtime:\n' + p.stderr)
    return Path(p.stdout.strip().splitlines()[-1])


def addon_version_label(path):
    try:
        text = Path(path).read_text(encoding='utf-8', errors='ignore')
    except OSError:
        return 'unknown'
    at = text.find('bl_info = {')
    m = re.search(r'"version":\s*\((\d+)\s*,\s*(\d+)(?:\s*,\s*(\d+))?\s*\)', text[at:at + 400]) if at >= 0 else None
    p = re.search(r'ADDON_PROTOCOL_VERSION\s*=\s*(\d+)', text)
    if not m:
        return 'unknown'
    label = '.'.join(x for x in m.groups() if x is not None)
    return label + (f' (protocol {p.group(1)})' if p else '')


def is_our_addon(path):
    try:
        return ADDON_NAME_RE.search(path.read_text(encoding='utf-8', errors='ignore')) is not None
    except OSError:
        return False


def find_addon_copies(addons_dir):
    """Existing MCP for Blender addon files (any file name) inside one addons directory."""
    found = []
    if not addons_dir.is_dir():
        return found
    for path in sorted(addons_dir.iterdir()):
        if path.is_file() and path.suffix == '.py' and is_our_addon(path):
            found.append(path)
        elif path.is_dir() and (path / '__init__.py').is_file() and is_our_addon(path / '__init__.py'):
            found.append(path / '__init__.py')
    return found


def addon_targets(user_versions):
    """[(version, target_file)] where the addon is / should be.

    Per Blender version: every existing copy (scripts/addons or extensions/user_default) is updated in place;
    otherwise blender_mcp.py goes into scripts/addons (legacy add-on location, works on 3.x-5.x).
    Unrelated add-ons are never touched.
    """
    targets = []
    for ver, vdir in user_versions.items():
        existing = []
        for sub in (vdir / 'scripts/addons', vdir / 'extensions/user_default'):
            existing += find_addon_copies(sub)
        if existing:
            targets += [(ver, p) for p in existing]
        else:
            targets.append((ver, vdir / 'scripts/addons' / ADDON_FILENAME))
    return targets


def sync_addons(source, user_versions, dry):
    data = Path(source).read_bytes()
    ast.parse(data.decode('utf-8'), filename=str(source))
    targets = addon_targets(user_versions)
    if not targets:
        print('  WARNING: no Blender 3.0+ user folder or installation detected; addon not installed.')
        print('           Open Blender once, then run this script again.')
    for ver, target in targets:
        label = f'Blender {ver[0]}.{ver[1]} addon'
        exists = target.is_file()
        if exists and target.read_bytes() == data:
            print('  OK (unchanged):', label, target)
            continue
        action = 'update' if exists else 'install'
        extra = f' (installed {addon_version_label(target)} -> bundled {addon_version_label(source)})' if exists else ''
        print('  ' + ('[dry-run] would ' if dry else '') + f'{action}:', label, str(target) + extra)
        if not dry:
            target.parent.mkdir(parents=True, exist_ok=True)
            backup(target, dry)
            shutil.copy2(source, target)


def blender_running():
    try:
        out = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq blender.exe', '/NH'], capture_output=True,
                             text=True, encoding='oem', errors='replace', timeout=15).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False
    return 'blender.exe' in (out or '').lower()


ENABLE_SCRIPT = r"""
import json, sys
import addon_utils, bpy
module = sys.argv[sys.argv.index("--") + 1]
names = {"MCP for Blender", "Blender MCP"}
result = {"already": [], "enabled": False, "error": None}
try:
    enabled = {a.module for a in bpy.context.preferences.addons}
    for mod in addon_utils.modules(refresh=True):
        if mod.__name__ in enabled and addon_utils.module_bl_info(mod).get("name") in names:
            result["already"].append(mod.__name__)
    if not result["already"]:
        result["enabled"] = addon_utils.enable(module, default_set=True) is not None
        if result["enabled"]:
            bpy.ops.wm.save_userpref()
        else:
            result["error"] = "Blender couldn't load " + module
except Exception as e:
    result["error"] = str(e)
print("BMCP_ENABLE_RESULT " + json.dumps(result))
"""

MANUAL_ENABLE = 'In Blender: Edit > Preferences > Add-ons > search "MCP for Blender" > tick the box.'


def module_name(target):
    if target.name == '__init__.py':
        if target.parent.parent.name == 'user_default' and target.parent.parent.parent.name == 'extensions':
            return 'bl_ext.user_default.' + target.parent.name
        return target.parent.name
    if target.parent.name == 'user_default' and target.parent.parent.name == 'extensions':
        return 'bl_ext.user_default.' + target.stem
    return target.stem


def safe_to_save_prefs(version):
    """Do not write preferences for a Blender version that has never been opened (keeps its settings-import prompt)."""
    base = blender_config_base()
    return (base / f'{version[0]}.{version[1]}' / 'config/userpref.blend').is_file()


def enable_addons(installs, user_versions, dry):
    exe_by_ver = dict(installs)
    if not exe_by_ver:
        print('  No blender.exe found; enable the addon manually.', MANUAL_ENABLE)
        return
    running = blender_running()
    done = set()
    for ver, target in addon_targets(user_versions):
        if ver not in exe_by_ver or (ver, target) in done:
            continue
        done.add((ver, target))
        if dry:
            print(f'  [dry-run] would try to enable {module_name(target)} in Blender {ver[0]}.{ver[1]} (skipped if Blender is open)')
            continue
        if running:
            print(f'  Blender is open; not enabling automatically for {ver[0]}.{ver[1]}. Close Blender and rerun, or:', MANUAL_ENABLE)
            continue
        if not safe_to_save_prefs(ver):
            print(f'  Blender {ver[0]}.{ver[1]} has no saved preferences yet (never opened). Open it once, then:', MANUAL_ENABLE)
            continue
        try:
            proc = subprocess.run([str(exe_by_ver[ver]), '--background', '--python-expr', ENABLE_SCRIPT, '--', module_name(target)],
                                  capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=180,
                                  env={**os.environ, 'BLENDERMCP_NO_UPDATE_CHECK': '1'})
        except (OSError, subprocess.TimeoutExpired) as e:
            print(f'  WARNING: could not run Blender {ver[0]}.{ver[1]}: {e}.', MANUAL_ENABLE)
            continue
        line = next((l for l in (proc.stdout or '').splitlines() if l.startswith('BMCP_ENABLE_RESULT ')), None)
        if not line:
            print(f'  WARNING: Blender {ver[0]}.{ver[1]} did not report an enable result.', MANUAL_ENABLE)
            if proc.stderr:
                print('   ', proc.stderr.strip().splitlines()[-1])
            continue
        res = json.loads(line[len('BMCP_ENABLE_RESULT '):])
        if res.get('already'):
            print(f'  OK (already enabled): Blender {ver[0]}.{ver[1]}', ', '.join(res['already']))
        elif res.get('enabled'):
            print(f'  Enabled: Blender {ver[0]}.{ver[1]} module {module_name(target)}')
        else:
            print(f'  WARNING: Blender {ver[0]}.{ver[1]}: {res.get("error")}.', MANUAL_ENABLE)


# ---------------------------------------------------------------- Codex
def write_if_changed(path, text, dry, label):
    old = path.read_text(encoding='utf-8-sig') if path.exists() else None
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
            '\nargs = ["-m", "blender_mcp"]\nstartup_timeout_sec = 60\ntool_timeout_sec = 180\n')


def refresh_codex(python, home, dry, fresh=False):
    """Register/refresh [mcp_servers.blender]. Other servers (fxhoudini, ...) and custom keys are preserved.

    fresh=True (install): rewrite our own table with the standard values, like the Houdini installer.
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
        args = server.get('args', [])
        args_ok = isinstance(args, list) and '-m' in args and 'blender_mcp' in args
        if server.get('command') != str(python) or not args_ok:
            header = rf'(?ms)^\[mcp_servers\.{SERVER_NAME}\][^\r\n]*\r?\n.*?(?=^\[|\Z)'
            m = re.search(header, new)
            if not m:
                print(f'  WARNING: could not locate [mcp_servers.{SERVER_NAME}] table; left unchanged.')
            else:
                body = m.group(0)
                fixed = body
                if server.get('command') != str(python):
                    if re.search(r'(?m)^command\s*=', fixed):
                        fixed = re.sub(r'(?m)^command\s*=\s*[^\r\n]*', lambda _: 'command = ' + json.dumps(str(python)), fixed, count=1)
                    else:
                        fixed = fixed.rstrip('\r\n') + '\ncommand = ' + json.dumps(str(python)) + '\n'
                if not args_ok:
                    if re.search(r'(?m)^args\s*=\s*\[[^\]\r\n]*\]', fixed):
                        fixed = re.sub(r'(?m)^args\s*=\s*\[[^\]\r\n]*\]', 'args = ["-m", "blender_mcp"]', fixed, count=1)
                    elif not re.search(r'(?m)^args\s*=', fixed):
                        fixed = fixed.rstrip('\r\n') + '\nargs = ["-m", "blender_mcp"]\n'
                    else:
                        print('  WARNING: multi-line args in [mcp_servers.blender]; args left unchanged.')
                new = new[:m.start()] + fixed + new[m.end():]
        # timeouts, env (BLENDER_HOST/BLENDER_PORT, ...) and other keys are preserved verbatim.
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


def sanity(python, user_versions):
    ok = True
    p = subprocess.run([str(python), '-c', 'import blender_mcp, blender_mcp.server; print("MCP runtime imports OK: mcp-for-blender", blender_mcp.__version__)'],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    print(' ', p.stdout.strip() or p.stderr.strip())
    ok &= p.returncode == 0
    try:
        src = bundled_addon(python)
        print('  Bundled addon:', src, addon_version_label(src))
        data = src.read_bytes()
        for ver, target in addon_targets(user_versions):
            state = 'MISSING' if not target.is_file() else ('OK' if target.read_bytes() == data else 'DIFFERS from bundled')
            print(f'  Addon Blender {ver[0]}.{ver[1]}:', state, target)
            if state == 'MISSING':
                ok = False
            elif state != 'OK':
                print('    NOTE: differs (custom edit, newer copy, or --skip-config); not an error by itself.')
    except Exception as e:
        print('  WARNING:', e)
        ok = False
    p = subprocess.run([str(python), '-m', 'pip', 'check'], capture_output=True, text=True, encoding='utf-8', errors='replace')
    print('  pip check:', p.stdout.strip() or p.stderr.strip())
    ok &= p.returncode == 0
    return bool(ok)


# ---------------------------------------------------------------- install
def configure_all(python, dry=False, enable=True):
    installs = detect_blender_installs()
    user_versions = detect_user_versions(installs)
    print('Detected Blender installations:', ', '.join(f'{v[0]}.{v[1]} ({e})' for v, e in installs) or 'none')
    print('Blender user folders:', blender_config_base())
    source = bundled_addon(python)
    print('\n== Blender addon ==')
    sync_addons(source, user_versions, dry)
    if enable:
        print('\n== Enable addon ==')
        enable_addons(installs, user_versions, dry)
    print('\n== Codex configuration ==')
    refresh_codex(python, codex_home(), dry, fresh=True)
    return user_versions


def main():
    parser = argparse.ArgumentParser(description='Install MCP for Blender for Codex on Windows.')
    parser.add_argument('--self-test', action='store_true', help='Test config generation in a temporary directory only')
    parser.add_argument('--offline', action='store_true', help='Install from the local wheels folder only')
    parser.add_argument('--no-enable', action='store_true', help='Do not enable the addon via Blender in background mode')
    parser.add_argument('--no-pause', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    if os.name != 'nt':
        raise RuntimeError('This installer targets Windows.')
    runtime = runtime_dir()
    python = runtime / 'Scripts/python.exe'
    if not python.exists():
        run([sys.executable, '-m', 'venv', runtime])
    # Always fetch the newest mcp-for-blender release; mcp/httpx follow its own dependency constraints.
    pip_install(python, PACKAGE, args.offline)
    run([python, '-c', 'import importlib.metadata as m; print("Installed mcp-for-blender", m.version("mcp-for-blender"), "/ mcp", m.version("mcp"))'])
    user_versions = configure_all(python, dry=False, enable=not args.no_enable)
    print('\n== Sanity check ==')
    ok = sanity(python, user_versions)
    print('\n' + ('SUCCESS.' if ok else 'FINISHED WITH WARNINGS (see sanity check above).') +
          ' Restart Blender and Codex. In Blender press N > "MCP for Blender" tab; the server auto-starts (click "Start MCP Server" if needed).')
    print('Runtime:', runtime)
    print('Keep this runtime directory; you can move/delete the extracted installer after setup.')
    return 0 if ok else 1


def self_test():
    import tempfile
    with tempfile.TemporaryDirectory(prefix='blender-mcp-installer-test-') as temp:
        root = Path(temp)
        src = root / 'addon.py'
        src.write_text('bl_info = {\n    "name": "MCP for Blender",\n    "version": (2, 9),\n}\nADDON_PROTOCOL_VERSION = 22\n')
        v42 = root / 'Blender/4.2'
        (v42 / 'scripts/addons').mkdir(parents=True)
        (v42 / 'scripts/addons/other_addon.py').write_text('bl_info = {"name": "Other"}\n')
        v51 = root / 'Blender/5.1'
        (v51 / 'extensions/user_default/blender_mcp_ext').mkdir(parents=True)
        (v51 / 'extensions/user_default/blender_mcp_ext/__init__.py').write_text('bl_info = {"name": "Blender MCP", "version": (1, 0)}\n')
        uv = {(5, 1): v51, (4, 2): v42}
        sync_addons(src, uv, True)
        assert not (v42 / 'scripts/addons' / ADDON_FILENAME).exists(), 'dry-run wrote addon'
        for _ in range(2):
            sync_addons(src, uv, False)
        assert (v42 / 'scripts/addons' / ADDON_FILENAME).read_bytes() == src.read_bytes()
        assert (v51 / 'extensions/user_default/blender_mcp_ext/__init__.py').read_bytes() == src.read_bytes()
        assert not (v51 / 'scripts/addons' / ADDON_FILENAME).exists(), 'duplicate addon copy created'
        assert (v42 / 'scripts/addons/other_addon.py').read_text() == 'bl_info = {"name": "Other"}\n'
        assert list((v51 / 'extensions/user_default/blender_mcp_ext').glob('*.bak')), 'backup missing'
        assert module_name(v51 / 'extensions/user_default/blender_mcp_ext/__init__.py') == 'bl_ext.user_default.blender_mcp_ext'
        codex = root / 'codex'
        codex.mkdir()
        fixture = ('model = "keep-me"\n[mcp_servers.fxhoudini]\ncommand = "C:\\\\fx\\\\python.exe"\nargs = ["-m", "fxhoudinimcp"]\n'
                   '[mcp_servers.fxhoudini.env]\nHYTHON = "C:\\\\H\\\\hython.exe"\n[projects."test"]\ntrust_level = "trusted"\n')
        (codex / 'config.toml').write_text(fixture)
        (codex / 'AGENTS.md').write_text('<!-- houdini-mcp-installer:start -->\nHoudini rules\n<!-- houdini-mcp-installer:end -->\n')
        py = root / 'runtime/Scripts/python.exe'
        for _ in range(2):
            refresh_codex(py, codex, False, fresh=True)
        cfg = tomllib.loads((codex / 'config.toml').read_text())
        assert cfg['model'] == 'keep-me' and cfg['projects']['test']['trust_level'] == 'trusted'
        assert cfg['mcp_servers']['fxhoudini']['env']['HYTHON'] == 'C:\\H\\hython.exe'
        assert cfg['mcp_servers'][SERVER_NAME]['command'] == str(py) and cfg['mcp_servers'][SERVER_NAME]['args'] == ['-m', 'blender_mcp']
        agents = (codex / 'AGENTS.md').read_text()
        assert agents.count(BEGIN) == 1 and 'Houdini rules' in agents and agents.count('<!-- houdini-mcp-installer:start -->') == 1
        print('SELF TEST PASSED: addon install/update, dry-run no writes, no duplicates, other addons kept, Codex fxhoudini kept, rules block once.')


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
