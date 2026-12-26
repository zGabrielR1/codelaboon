"""Offline runtime status, explicit repair and updater maintenance."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import sys
import subprocess
import time
import uuid

from codelaboon.paths import config_dir

SOURCE_ENGINES = ('opencode', 'omp')
ENGINES = SOURCE_ENGINES
MANAGED_ENGINES = ('opencode', 'kilo', 'claude', 'crush', 'jcode', 'codex', 'devin', 'antigravity', 'hermes', 'grok', 'bun')
ALL_ENGINES = ('opencode', 'omp', 'kilo', 'claude', 'crush', 'jcode', 'codex', 'devin', 'antigravity', 'hermes', 'grok', 'bun')


def _state_path():
    return config_dir() / 'engine-state.json'


def disabled_engines():
    """Engines the user hid with ``runtime disable`` (files are kept).

    Disable and remove are different operations: disabling only hides an
    engine from launch, updates and catalogs; removing deletes its installs
    and leaves it enabled. ``CODELABOON_DISABLED_ENGINES`` (comma-separated)
    adds to the saved list without rewriting it.
    """
    disabled = set()
    try:
        value = json.loads(_state_path().read_text(encoding='utf-8'))
        if isinstance(value, dict):
            disabled.update(str(item) for item in value.get('disabled', []))
    except (OSError, ValueError, TypeError):
        pass
    disabled.update(item.strip() for item in os.environ.get('CODELABOON_DISABLED_ENGINES', '').split(',')
                    if item.strip())
    return disabled & set(ALL_ENGINES)


def is_enabled(engine):
    return engine not in disabled_engines()


def _save_disabled(disabled):
    root = config_dir()
    root.mkdir(parents=True, exist_ok=True)
    temporary = root / ('.engine-state-' + uuid.uuid4().hex + '.tmp')
    try:
        with os.fdopen(os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w', encoding='utf-8') as stream:
            json.dump({'format': 1, 'disabled': sorted(disabled)}, stream, indent=2)
        temporary.replace(_state_path())
    finally:
        temporary.unlink(missing_ok=True)


def set_enabled(engine, enabled):
    if engine not in ALL_ENGINES:
        raise ValueError(f'Unknown engine: {engine}')
    # File state is the durable part; the env override can only add entries.
    try:
        value = json.loads(_state_path().read_text(encoding='utf-8'))
        current = set(value.get('disabled', [])) if isinstance(value, dict) else set()
    except (OSError, ValueError, TypeError):
        current = set()
    current.discard(engine) if enabled else current.add(engine)
    _save_disabled(current & set(ALL_ENGINES))
    return is_enabled(engine)


def require_enabled(engine):
    if not is_enabled(engine):
        raise RuntimeError(f'Engine {engine} is disabled. Enable it with: '
                           f'codelaboon runtime enable --engine {engine}')


def location(engine):
    from codelaboon.engine_assets import record
    from codelaboon.paths import development_dir
    info = record(engine)
    if os.environ.get('CODELABOON_DEV_RUNTIME') == '1':
        return development_dir()/'vendor'/info['name']
    return config_dir()/'runtime'/f"{info['name']}-{info['sha256'][:16]}"


def inspect(engine):
    from codelaboon.native_tui import dependency_snapshot
    from codelaboon.engine_assets import record
    root = location(engine)
    try:
        info = record(engine)
    except Exception:
        info = {}
    row = {'engine':engine, 'path':str(root), 'state':'not_installed', 'kind':'vendored source',
           'version':info.get('version'), 'bundled_version':info.get('version'),
           'message':'Prepared on first launch', 'repair_command':f'codelaboon runtime repair --engine {engine}'}
    try:
        root.stat()
    except FileNotFoundError:
        return row
    except OSError:
        row.update(state='unavailable', message='Runtime directory cannot be accessed; check filesystem permissions')
        return row
    try:
        current = dependency_snapshot(root)
        marker = json.loads((root/'.codelaboon-ready').read_text(encoding='utf-8'))
        if not isinstance(marker, dict) or marker.get('format') != 3:
            row.update(state='needs_verification', message='Setup needs startup verification')
        elif marker.get('archive_sha256') and marker.get('archive_sha256') != info.get('sha256'):
            row.update(state='outdated', message=f"Runtime bundle differs from the bundled {engine} {info.get('version')}; run codelaboon runtime update --engine {engine}")
        elif marker.get('dependency_manifests') != current:
            row.update(state='damaged', message='Dependency manifests changed or are missing')
        else:
            row.update(state='ready', message=f"{len(current)} dependency manifests verified")
    except FileNotFoundError:
        row.update(state='needs_verification', message='Dependencies or startup receipt are missing')
    except (OSError, ValueError, TypeError):
        row.update(state='damaged', message='Dependency manifests or startup receipt could not be validated')
    return row


def legacy_source_dirs(engine):
    """Previously pinned vendored runtimes left behind by an engine update."""
    from codelaboon.engine_assets import record
    try:
        name = record(engine)['name']
    except Exception:
        return []
    current = location(engine)
    parent = config_dir() / 'runtime'
    if os.environ.get('CODELABOON_DEV_RUNTIME') == '1' or not parent.is_dir():
        return []
    return [path for path in sorted(parent.glob(name + '-*'))
            if path.is_dir() and path.resolve() != Path(current).resolve()]


def _resolved_status(engine):
    """How an engine resolves right now: existing binary, managed copy, or vendored source."""
    from codelaboon import external_engines as ext
    if engine in SOURCE_ENGINES:
        try:
            resolved = ext.resolved_binary(engine)
        except Exception:
            resolved = None
        if resolved:
            path, version = resolved
            managed = ext.current_managed(engine) if engine == 'opencode' else None
            kind = 'managed binary' if managed and str(managed['executable']) == path else 'existing binary'
            return {'engine':engine, 'state':'ready', 'kind':kind,
                    'version':'.'.join(map(str, version)) if version else None, 'path':path,
                    'message':f'{kind} at {path}', 'repair_command':f'codelaboon runtime update --engine {engine}'}
        return inspect(engine)
    managed = ext.current_managed(engine)
    if managed:
        return {'engine':engine, 'state':'ready', 'kind':'managed binary', 'version':managed['version'],
                'path':str(managed['executable']),
                'message':f"managed {engine} {managed['version']} at {managed['executable']}",
                'repair_command':f'codelaboon runtime update --engine {engine}'}
    existing = ext.existing_binary(engine)
    if existing:
        version = None
        try:
            with Path(existing).open('rb') as stream:
                scripted = stream.read(2) == b'#!'
        except OSError:
            scripted = False
        if not scripted:
            found = ext.executable_version(existing)
            version = '.'.join(map(str, found)) if found else None
        return {'engine':engine, 'state':'system', 'kind':'existing binary', 'version':version,
                'path':existing, 'message':f'existing {engine} at {existing} (updated by its own installer)',
                'repair_command':f'codelaboon runtime update --engine {engine}'}
    return {'engine':engine, 'state':'not_installed', 'kind':'managed binary',
            'message':'Prepared on first launch', 'repair_command':f'codelaboon runtime update --engine {engine}'}


def engine_status(engine):
    """Machine-readable engine catalog row for CLIs, tasks and agent skills."""
    from codelaboon.engine_tasks import ENGINES as TASK_ENGINES
    from codelaboon.session_transfer import ENGINES as SESSION_ENGINES
    catalog = {'engine':engine, 'enabled':is_enabled(engine),
               'launch_command':f'codelaboon {engine}',
               'prepare_command':f'codelaboon runtime update --engine {engine} --prepare',
               'repair_command':f'codelaboon runtime repair --engine {engine}',
               'task_engine':engine in TASK_ENGINES, 'session_library':engine in SESSION_ENGINES}
    if not catalog['enabled']:
        return {**catalog, 'state':'disabled', 'kind':'disabled', 'version':None,
                'message':f'Disabled by user (files kept); enable with: codelaboon runtime enable --engine {engine}'}
    return {**catalog, **_resolved_status(engine), 'enabled':True}


def remove_engine(engine, delete_system=False):
    """Delete Codelaboon-managed installs of an engine. Distinct from disable:
    the engine stays enabled and reinstalls lazily on next launch/prepare.
    System installations are deleted only with delete_system=True, and then
    only the binary file itself (its data/profile stays with its installer).
    """
    from codelaboon import external_engines as ext
    from codelaboon.engine_assets import record
    removed = []
    freed = 0

    def _tree_size(path):
        total = 0
        for root, _dirs, files in os.walk(path):
            for name in files:
                try:
                    total += (Path(root) / name).stat().st_size
                except OSError:
                    pass
        return total

    def _delete(path):
        nonlocal freed
        path = Path(path)
        if not path.exists():
            return
        freed += _tree_size(path) if path.is_dir() else path.stat().st_size
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
        removed.append(str(path))

    # Vendored source runtimes (current pin and superseded pins).
    if engine in SOURCE_ENGINES:
        try:
            name = record(engine)['name']
        except Exception:
            name = engine
        parent = config_dir() / 'runtime'
        if parent.is_dir() and os.environ.get('CODELABOON_DEV_RUNTIME') != '1':
            for path in sorted(parent.glob(name + '-*')):
                if path.is_dir():
                    _delete(path)
    # Managed downloads (all retained version directories).
    managed_root = config_dir() / 'runtime' / 'native-clis' / engine
    if managed_root.is_dir():
        _delete(managed_root)
    # System installation: kept unless explicitly requested.
    system_binary = ext.existing_binary(engine)
    kept_system = None
    if system_binary:
        managed = ext.current_managed(engine)
        is_managed_copy = managed and str(managed['executable']) == Path(system_binary).resolve()
        if not is_managed_copy:
            if delete_system:
                _delete(system_binary)
            else:
                kept_system = system_binary
    return {'engine':engine, 'removed':removed, 'freed_bytes':freed,
            'kept_system_binary':kept_system, 'enabled':is_enabled(engine)}


def _update_source(engine, prepare):
    from codelaboon.native_tui import setup
    row = inspect(engine)
    legacy = legacy_source_dirs(engine)
    if row['state'] == 'ready' and not legacy:
        print(f"  [ok] {engine}: vendored {row.get('version')} is current")
        return {'engine':engine, 'state':'ready', 'action':'current'}
    if row['state'] == 'not_installed' and not legacy and prepare != engine:
        print(f'  [skip] {engine}: not installed; kept lazy')
        return {'engine':engine, 'state':'not_installed'}
    print(f"  [update] {engine}: refreshing vendored runtime to the bundled pin", flush=True)
    setup(engine)
    if inspect(engine)['state'] != 'ready':
        raise RuntimeError('Runtime verification did not produce a valid ready receipt')
    for path in legacy:
        shutil.rmtree(path, ignore_errors=True)
    action = 'updated' if legacy or row['state'] == 'outdated' else 'repaired'
    print(f'  [ok] {engine}: runtime updated and startup verified')
    return {'engine':engine, 'state':'ready', 'action':action}


def _update_managed(engine, prepare):
    from codelaboon import external_engines as ext
    managed = ext.current_managed(engine)
    if not managed:
        if prepare != engine:
            print(f'  [skip] {engine}: not installed; kept lazy')
            return {'engine':engine, 'state':'not_installed'}
        print(f'  [update] {engine}: installing the managed binary', flush=True)
        path = ext.setup(engine)
        installed = ext.current_managed(engine)
        return {'engine':engine, 'state':'ready', 'action':'installed',
                'to_version':installed['version'] if installed else None}
    desired = ext.stable_version(engine)
    if desired and managed['version'] == desired:
        print(f"  [ok] {engine}: managed {desired} is current")
        return {'engine':engine, 'state':'ready', 'action':'current', 'version':desired}
    print(f"  [update] {engine}: {managed['version']} -> {desired or 'latest'}", flush=True)
    path = ext.setup(engine)
    ext.cleanup_managed(engine, path)
    installed = ext.current_managed(engine)
    print(f'  [ok] {engine}: managed binary updated')
    return {'engine':engine, 'state':'ready', 'action':'updated',
            'from_version':managed['version'], 'to_version':installed['version'] if installed else desired}


def update_installed(engines=None, prepare=None):
    """Bring every already-installed engine to the version this release ships/pins."""
    from codelaboon import external_engines as ext
    rows = []
    failures = []
    for engine in (engines or ALL_ENGINES):
        if not is_enabled(engine):
            print(f'  [skip] {engine}: disabled (enable with codelaboon runtime enable --engine {engine})')
            rows.append({'engine':engine, 'state':'disabled', 'action':'skipped'})
            continue
        try:
            if engine == 'opencode':
                managed = ext.current_managed('opencode')
                existing = ext.existing_binary('opencode')
                if existing and not (managed and str(managed['executable']) == Path(existing).resolve()):
                    print('  [skip] opencode: existing installation kept (update it with: opencode upgrade)')
                    rows.append({'engine':engine, 'state':'system', 'action':'kept'})
                elif managed:
                    rows.append(_update_managed(engine, prepare))
                elif inspect(engine)['state'] != 'not_installed' or legacy_source_dirs(engine):
                    rows.append(_update_source(engine, prepare))
                elif prepare == engine:
                    rows.append(_update_managed(engine, prepare))
                else:
                    print('  [skip] opencode: not installed; kept lazy')
                    rows.append({'engine':engine, 'state':'not_installed'})
            elif engine in SOURCE_ENGINES:
                rows.append(_update_source(engine, prepare))
            elif engine in MANAGED_ENGINES:
                existing = ext.existing_binary(engine)
                # A system installation is updated by its own installer, except
                # Antigravity whose documented self-update is a single command.
                if engine == 'antigravity' and existing and not ext.current_managed(engine):
                    print('  [update] antigravity: running its self-update (agy update)', flush=True)
                    result = subprocess.run([existing, 'update'], timeout=600, capture_output=True, text=True)
                    if result.returncode:
                        raise RuntimeError('agy update failed: ' + (result.stderr or result.stdout or '').strip()[-300:])
                    rows.append({'engine':engine, 'state':'system', 'action':'updated',
                                   'version':'.'.join(map(str, ext.executable_version(existing) or ())) or None})
                elif existing and not ext.current_managed(engine) and prepare != engine:
                    print(f'  [skip] {engine}: existing installation kept (updated by its own installer)')
                    rows.append({'engine':engine, 'state':'system', 'action':'kept'})
                else:
                    rows.append(_update_managed(engine, prepare))
            else:
                rows.append({'engine':engine, 'state':'not_installed'})
        except Exception as error:
            rows.append({'engine':engine, 'state':'update_failed'})
            failures.append((engine, error))
            print(f'{engine} update failed: {error}', file=sys.stderr)
            print(f'Retry: codelaboon runtime update --engine {engine}', file=sys.stderr)
    save_receipt(not failures, rows)
    if failures:
        failed = ', '.join(engine for engine, _ in failures)
        raise RuntimeError(f'Engine update failed for {failed}') from failures[0][1]
    return rows


def read_receipt():
    try:
        value = json.loads((config_dir()/'last-update.json').read_text(encoding='utf-8'))
        return value if isinstance(value, dict) else None
    except (OSError, ValueError):
        return None


def save_receipt(success, runtimes):
    from codelaboon import __version__
    root = config_dir()
    root.mkdir(parents=True, exist_ok=True)
    temporary = root/('.last-update-'+uuid.uuid4().hex+'.tmp')
    value = {'format':1, 'time':time.time(), 'version':__version__, 'success':bool(success), 'runtimes':runtimes}
    try:
        with os.fdopen(os.open(temporary, os.O_CREAT|os.O_EXCL|os.O_WRONLY, 0o600), 'w', encoding='utf-8') as stream:
            json.dump(value, stream, indent=2)
        temporary.replace(root/'last-update.json')
    finally:
        temporary.unlink(missing_ok=True)


def maintain(prepare=None, refresh=False):
    """Repair existing source runtimes; with refresh, update every installed engine."""
    if refresh:
        return update_installed(prepare=prepare)
    from codelaboon.native_tui import setup
    rows = []
    failures = []
    engines = list(ENGINES)
    if prepare and prepare not in engines:
        engines.append(prepare)
    for engine in engines:
        if not is_enabled(engine):
            print(f'  [skip] {engine}: disabled; kept untouched')
            rows.append({'engine':engine, 'state':'disabled', 'action':'skipped'})
            continue
        row = inspect(engine) if engine in ENGINES else {'engine':engine,'state':'not_installed'}
        if row['state'] == 'ready':
            print(f"  [ok] {engine}: {row['message']}")
        elif row['state'] == 'not_installed' and engine != prepare:
            print(f'  [skip] {engine}: not installed; kept lazy')
        else:
            print(f'  [repair] {engine}: preparing and verifying startup', flush=True)
            try:
                setup(engine)
                row = inspect(engine) if engine in ENGINES else {'engine':engine,'state':'ready'}
                if row['state'] != 'ready':
                    raise RuntimeError('Runtime verification did not produce a valid ready receipt')
                row['action'] = 'repaired'
                print(f'  [ok] {engine}: startup verified')
            except Exception as error:
                rows.append({'engine':engine, 'state':'repair_failed'})
                failures.append((engine, error))
                print(f'{engine} runtime repair failed: {error}', file=sys.stderr)
                print(f'Retry: {row.get("repair_command", f"codelaboon tui --engine {engine} --setup")}', file=sys.stderr)
                continue
        rows.append({key:row[key] for key in ('engine','state','action') if key in row})
    save_receipt(not failures, rows)
    if failures:
        failed_engines = ', '.join(engine for engine, _ in failures)
        raise RuntimeError(f'Runtime repair failed for {failed_engines}') from failures[0][1]


def show_status(engines=ALL_ENGINES, overview=False):
    from codelaboon import __version__
    print(f'Codelaboon {__version__}')
    if overview:
        print('Workspace: '+str(Path.cwd().resolve()))
    for engine in engines:
        row = engine_status(engine)
        detail = row['message']
        if row.get('version'):
            detail += f" [{row['version']}]"
        print(f"  {engine:<12} {row['state'].replace('_', ' '):<20} {detail}")
        if row['state'] in ('outdated', 'damaged', 'needs_verification', 'unavailable'):
            print('             '+row['repair_command'])
    receipt = read_receipt()
    if receipt:
        try:
            when = datetime.fromtimestamp(receipt['time'], timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
        except (ValueError, TypeError, KeyError, OSError, OverflowError):
            when = 'unknown time'
        print(f"Last update: {receipt.get('version', 'unknown')} at {when} - {'verified' if receipt.get('success') else 'needs attention'}")
    else:
        print('Last update: no receipt yet')
    if overview:
        print('\nContinue work: codelaboon tui --continue')
        print('Security mode: codelaboon tui --profile security')
        print('Diagnostics:   codelaboon doctor')


def repair_engine(engine, force=False):
    """Repair what a launch runs: the engine binary if there is one, else the bundled source."""
    from codelaboon.native_tui import setup
    if engine in SOURCE_ENGINES and os.environ.get('CODELABOON_ENGINE_SOURCE') != 'vendored':
        from codelaboon import external_engines as ext
        found = ext.resolved_binary(engine)
        managed = ext.current_managed(engine) if engine == 'opencode' else None
        if found and not (managed and str(managed['executable']) == found[0]):
            print(f'Codelaboon runs your own {engine} at {found[0]}; repair it with its own installer.')
            return
        if engine == 'opencode':
            try:
                path = ext.setup(engine)
            except Exception as error:  # Launch falls back to the source in the same way.
                print(f'Could not fetch the OpenCode binary ({error}); preparing the source runtime.',
                      file=sys.stderr)
            else:
                print(f'opencode is ready at {path}. Start with: codelaboon opencode')
                return
    setup(engine, force=force)
    if engine in SOURCE_ENGINES and engine_status(engine)['state'] != 'ready':
        raise RuntimeError('Runtime is still not ready')
    print(engine+' runtime is ready. Start with: codelaboon'+(' '+engine if engine in ALL_ENGINES else ''))


def main(arguments=None, overview=False):
    parser = argparse.ArgumentParser(prog='codelaboon status' if overview else 'codelaboon runtime', description=__doc__)
    if overview:
        parser.add_argument('--json', action='store_true')
        args = parser.parse_args(arguments)
        if args.json:
            from codelaboon import __version__
            print(json.dumps({'version':__version__,'workspace':str(Path.cwd().resolve()),
                'runtimes':[engine_status(engine) for engine in ALL_ENGINES], 'last_update':read_receipt()}, indent=2))
        else:
            show_status(overview=True)
        return
    commands = parser.add_subparsers(dest='action', required=True)
    status = commands.add_parser('status', help='Show how every engine resolves (existing, managed, or vendored)');status.add_argument('--engine', choices=ALL_ENGINES);status.add_argument('--json', action='store_true')
    repair = commands.add_parser('repair', help='Repair one engine runtime/installation');repair.add_argument('--engine', choices=ALL_ENGINES, default='opencode');repair.add_argument('--force', action='store_true', help='Rebuild all dependencies using a fresh cache, even if manifests are valid')
    update_cmd = commands.add_parser('update', help='Update every installed engine to the version this release pins (or the latest stable channel)')
    update_cmd.add_argument('--engine', choices=ALL_ENGINES);update_cmd.add_argument('--prepare', action='store_true', help='Also install the selected engine (default: opencode) if it is absent')
    disable_cmd = commands.add_parser('disable', help='Hide an engine from launch, updates and catalogs (its files are kept; this is not removal)')
    disable_cmd.add_argument('--engine', choices=ALL_ENGINES, required=True)
    enable_cmd = commands.add_parser('enable', help='Make a disabled engine available again')
    enable_cmd.add_argument('--engine', choices=ALL_ENGINES, required=True)
    remove_cmd = commands.add_parser('remove', help='Delete the installs Codelaboon manages for an engine (the engine stays enabled and reinstalls on next use; this is not disabling)')
    remove_cmd.add_argument('--engine', choices=ALL_ENGINES, required=True)
    remove_cmd.add_argument('--delete-system', action='store_true', help='Also delete the existing system binary file for this engine (its data/profile is kept)')
    maintenance = commands.add_parser('maintain', help=argparse.SUPPRESS);maintenance.add_argument('--prepare', choices=ALL_ENGINES);maintenance.add_argument('--update-installed', action='store_true')
    args = parser.parse_args(arguments)
    try:
        if args.action == 'status':
            engines = (args.engine,) if args.engine else ALL_ENGINES
            if args.json: print(json.dumps([engine_status(engine) for engine in engines], indent=2))
            else: show_status(engines)
        elif args.action == 'update':
            engines = (args.engine,) if args.engine else ALL_ENGINES
            update_installed(engines, prepare=(args.engine or 'opencode') if args.prepare else None)
            print('Installed engines are up to date.')
        elif args.action == 'disable':
            set_enabled(args.engine, False)
            print(f'{args.engine} disabled. Its files are kept; the engine stays hidden until '
                  f'codelaboon runtime enable --engine {args.engine}. (Removal is a different operation: runtime remove.)')
        elif args.action == 'enable':
            still = set_enabled(args.engine, True)
            print(f'{args.engine} enabled.' if still else
                  f'{args.engine} file state cleared, but CODELABOON_DISABLED_ENGINES still disables it in this environment.')
        elif args.action == 'remove':
            result = remove_engine(args.engine, delete_system=args.delete_system)
            for path in result['removed']:
                print(f'Removed: {path}')
            if not result['removed']:
                print(f'Nothing managed to remove for {args.engine}.')
            if result['kept_system_binary']:
                print(f"Kept system installation: {result['kept_system_binary']} "
                      '(delete it with --delete-system, or uninstall it with its own installer).')
            print(f"Freed {result['freed_bytes'] / 1048576:.1f} MB. {args.engine} remains "
                  f"{'enabled' if result['enabled'] else 'disabled'} and reinstalls on next launch or "
                  f"'codelaboon runtime update --engine {args.engine} --prepare'.")
        elif args.action == 'repair':
            repair_engine(args.engine, force=args.force)
        else:
            maintain(args.prepare, refresh=args.update_installed)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, 'Runtime maintenance: '+str(error)+'\n')


if __name__ == '__main__':
    main()
