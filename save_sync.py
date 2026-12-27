"""Per-ROM save ledger. Only publish missing slots automatically.

Immutable objects are indexed by their SHA-256. Acknowledgements describe the last
common contents, not a timestamp. A damaged, unknown or ambiguous slot always
requires attention, independently of other slots and the library transfer.
"""
from collections import defaultdict
import hashlib
from http.client import HTTPException
import os
from pathlib import PurePosixPath
import re
import shutil
import tempfile
import unicodedata

import integrity

ROOTS = ('saves', 'states')
LIMIT = 256 * 1024**2
HEX = re.compile(r'[a-f0-9]{64}')
CHECK_GAME = 'Сначала проверьте файлы игры на Apple TV'
EXT = {'states': re.compile(r'(.+)\.state(?:\d+|\.auto)?', re.I),
       'saves': re.compile(r'(.+)\.(?:srm|sav|rtc|mcr|dsv|srm\d+|save\.zip)', re.I)}
CORES = {'nestopia': ('nestopia', 'nestopiaue'), 'snes9x': ('snes9x',),
         'genesis.plus.gx': ('genesisplusgx',), 'pcsx.rearmed': ('pcsxrearmed',),
         'dosbox.pure': ('dosboxpure',), 'ecwolf': ('ecwolf',)}


def norm(name):
    return unicodedata.normalize('NFC', name).casefold()


def core_id(game):
    path = PurePosixPath(game['core_path']).name.casefold()
    return path.removesuffix('.libretro.framework').removesuffix('_libretro.dylib')


def candidates(games):
    by_name = defaultdict(list)
    for game in games:
        # Never use the translated display label or fuzzy metadata matches.
        by_name[norm(PurePosixPath(game['path']).stem)].append(game)
    return by_name


def identify(slot, games):
    path = PurePosixPath(slot)
    if not path.parts or path.parts[0] not in EXT or str(path) != slot:
        return [], 'Неизвестный путь сохранения'
    match = EXT[path.parts[0]].fullmatch(path.name)
    if not match:
        return [], ''
    possible = games.get(norm(match[1]), [])
    dirs = {re.sub('[^0-9a-z]', '', norm(d)) for d in path.parts[1:-1]}
    known = {key for key, aliases in CORES.items() if dirs.intersection(aliases)}
    if known:
        matched = [g for g in possible if core_id(g) in known]
        if len(known) != 1 or not matched:
            return possible, 'Папка сохранения принадлежит другому ядру'
        possible = matched
    if len(possible) != 1:
        return possible, 'Одинаковое имя у нескольких игр. Перенос остановлен.'
    game = possible[0]
    if game.get('missing_files') or game.get('compatibility') == 'unsupported':
        return possible, 'Проверьте комплект игры и доступность ядра'
    if path.parts[0] == 'states' and (core_id(game) not in CORES or (dirs and not known
            and dirs != {re.sub('[^0-9a-z]', '', norm(game['system']))})):
        return possible, 'Не удалось определить совместимое ядро'
    return possible, ''


def identity(s, game, slot):
    parts = [game['system'], game['path']]
    for path in (game['path'], *game['dependencies']):
        parts.extend([path, s.digest(s.safe_path(s.ROOT, path))])
    if slot.startswith('states/'):
        parts += [core_id(game), os.getenv('RETROARCH_BUILD', 'unknown')]
    return hashlib.sha256('\0'.join(parts).encode()).hexdigest()


def ledger(s):
    return s.read_json(s.STATE / 'save-v2/index.json', {'games': {}})


def commit(s, index, *, preserve_selection=False):
    with s.lock:
        if preserve_selection:
            # Selection does not wait for network reads. Do not resurrect a
            # restored-archive hold released by an explicit selection meanwhile.
            current = ledger(s)['games']
            for path, rows in index['games'].items():
                for slot, row in rows.items():
                    existing = current.get(path, {}).get(slot)
                    if row.get('hold') and existing and not existing.get('hold'):
                        row.pop('hold', None)
        folder = s.STATE / 'save-v2'
        folder.mkdir(parents=True, mode=0o700, exist_ok=True)
        s.atomic_json(folder / 'index.json', index)


def object_path(s, key):
    if not isinstance(key, str) or not HEX.fullmatch(key):
        raise ValueError('Некорректный идентификатор версии')
    return s.safe_path(s.STATE, 'save-v2/objects/' + key)


def checked(s, item):
    p = object_path(s, item['sha256'])
    if not p.is_file() or p.stat().st_size != item['size'] or s.digest(p) != item['sha256']:
        raise ValueError('Копия сохранения на NAS повреждена или отсутствует')
    return p


def store(s, source, tag, when, expected=None):
    n = source.stat().st_size
    if not 0 < n <= LIMIT:
        raise ValueError('Пустой или слишком большой файл сохранения')
    key = s.digest(source)
    if expected and expected != key:
        raise ValueError('Содержимое сохранения изменилось при чтении')
    dest = object_path(s, key)
    if not dest.exists():
        dest.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            copy = dest.parent / tmp / 'data'
            shutil.copyfile(source, copy)
            os.chmod(copy, 0o600)
            if s.digest(copy) != key:
                raise ValueError('Копия не прошла проверку')
            os.replace(copy, dest)
    item = dict(sha256=key, size=n, source=tag, time=when)
    checked(s, item)
    return item


def remember(row, item):
    if item and all(x['sha256'] != item['sha256'] for x in row['history']):
        row['history'].insert(0, item)


def accept(row, item):
    if row.get('local') and row['local']['sha256'] != item['sha256']:
        remember(row, row['local'])
    row['history'] = [old for old in row['history'] if old['sha256'] != item['sha256']]
    row.update(local=item, remote=item, base=item['sha256'], status='synced', message='')
    for key in ('hold', 'disputed', 'unread', 'missing_after_conflict'):
        row.pop(key, None)


def new_row(s, g, slot):
    return dict(path=slot, kind='state' if slot.startswith('states/') else 'save',
                binding=identity(s, g, slot), history=[], local=None, remote=None,
                base=None, status='local', message='')


def import_capture(s, index, by_name, base, when, hold=False, live=False):
    if live:
        checks, dav = integrity.Checks(s), s.DAV()
    for name in ROOTS:
        for p in (base / name).rglob('*'):
            slot = p.relative_to(base).as_posix()
            games, reason = identify(slot, by_name)
            if reason or not games or not p.is_file() or not 0 < p.stat().st_size <= LIMIT:
                continue
            g = games[0]
            rows = index['games'].setdefault(g['path'], {})
            p = s.safe_path(base, slot)
            if live:
                # The full snapshot remains available even if a save belongs
                # to a different revision. Never promote it to this ROM's slot.
                prior = rows.get(slot, {}).get('local')
                if prior and prior['sha256'] == s.digest(p):
                    continue
                try:
                    verified = all(checks.confirm(part, s.safe_path(s.ROOT, part), dav)['state'] == 'present'
                                   for part in (g['path'], *g['dependencies']))
                except (OSError, HTTPException, RuntimeError, KeyError):
                    verified = False
                if not verified:
                    index.setdefault('warnings', {})[g['path']] = CHECK_GAME
                    continue
            if slot not in rows:
                rows[slot] = new_row(s, g, slot)
            row = rows[slot]
            if row['binding'] != identity(s, g, slot):
                continue
            item = store(s, p, 'capture', when)
            if live and not row.get('disputed') and not row.get('hold') and (
                    not row['local'] or row['local']['sha256'] == row.get('base')):
                accept(row, item)
            elif not row['local']:
                row.update(local=item, hold=hold)
            elif item['sha256'] != row['local']['sha256']:
                remember(row, item)


def accept_restored(s, base, when):
    index = ledger(s)
    by_name = candidates(s.catalog())
    for game, rows in index['games'].items():
        for slot, row in rows.items():
            snapshot = s.safe_path(base, slot)
            if not snapshot.is_file() or not 0 < snapshot.stat().st_size <= LIMIT:
                continue
            matches, reason = identify(slot, by_name)
            if reason or not matches or matches[0]['path'] != game or row['binding'] != identity(s, matches[0], slot):
                continue
            restored = store(s, snapshot, 'capture', when)
            if row.get('remote') and row['remote']['sha256'] != restored['sha256']:
                remember(row, row['remote'])
            accept(row, restored)
    commit(s, index)


def capture_latest(s):
    # A user-requested backup may capture a new save between regular passes.
    with s.lock:
        index = ledger(s)
        snapshot = s.read_json(s.STATE / 'capture-latest.json', {})
        by_name = candidates(s.catalog())
    # The backup owns sync_lock. Let the UI keep reading while checking discs.
    if snapshot.get('directory'):
        base = s.safe_path(s.STATE / 'captures', snapshot['directory'])
        import_capture(s, index, by_name, base, snapshot['captured'], live=True)
        index['migrated'] = True
        commit(s, index, preserve_selection=True)


def migrate(s):
    """Import the last successful pre-2.0 capture once, even while offline."""
    with s.lock:
        index = ledger(s)
        if index.get('migrated'):
            return
        old = s.read_json(s.STATE / 'capture-latest.json', {})
        if old.get('directory'):
            base = s.safe_path(s.STATE / 'captures', old['directory'])
            import_capture(s, index, candidates(s.catalog()), base, old.get('captured', s.now()),
                           old['directory'].startswith('restored-'))
        index['migrated'] = True
        commit(s, index)


def describe(s, path, index=None):
    index = index or ledger(s)
    items = list(index['games'].get(path, {}).values())
    return dict(slots=sorted(items, key=lambda x: x['path']), checked=index.get('checked'),
                warning=index.get('warnings', {}).get(path, ''))


def remote_slots(s, dav):
    todo = list(ROOTS)
    files = {}
    visited = 0
    while todo:
        parent = todo.pop()
        if parent.count('/') > 12:
            raise ValueError('Слишком много вложенных папок в сохранениях')
        for entry in dav.listing(parent) or ():
            visited += 1
            if visited > 20000:
                raise ValueError('Слишком много файлов в сохранениях')
            slot = parent + '/' + s.filename(entry['name'])
            s.safe_path(s.STATE, slot)
            if 'size' not in entry:
                todo.append(slot)
            elif EXT[slot.partition('/')[0]].fullmatch(entry['name']):
                files[slot] = entry['size']
    return files


def fetch(s, dav, slot, size, prior=None, *, confirm=None):
    if type(size) is not int or not 0 < size <= LIMIT:
        raise ValueError('Неверный размер сохранения на Apple TV')
    with tempfile.TemporaryDirectory(dir=s.STATE) as tmp:
        tmpfile = s.STATE / tmp / 'progress'
        key, n = dav.remote_hash(slot, tmpfile)
        if n != size or tmpfile.stat().st_size != size:
            raise ValueError('Сохранение меняется, проверка будет повторена')
        if prior and prior['sha256'] == key:
            checked(s, prior)
            return prior
        if confirm is not None and not confirm():
            return None
        # A core can still be writing while the directory is being scanned.
        if dav.remote_hash(slot) != (key, n):
            raise ValueError('Сохранение изменилось при чтении, повторите проверку')
        return store(s, tmpfile, 'tv', s.now(), key)


def _problem(row, message, status='blocked'):
    row.update(status=status, message=message)


def _missing_disputed(row):
    prior = row.get('remote')
    if prior and prior['sha256'] != (row.get('local') or {}).get('sha256'):
        remember(row, prior)
    row.update(remote=None, disputed=True, missing_after_conflict=True)


def _sync_slot(s, dav, g, row, size, settings, summary, progress, confirm):
    slot, local = row['path'], row['local']
    if row['binding'] != identity(s, g, slot):
        _problem(row, 'Изменились файлы игры, ядро или сборка RetroArch')
        return
    if local:
        checked(s, local)
    if size is None:
        if row.get('status') == 'conflict' or row.get('disputed') or row.get('unread'):
            _missing_disputed(row)
            _problem(row, 'После расхождения файл исчез с Apple TV. Выберите версию в истории.')
            return
        row.update(remote=None, status='local', message='')
        if not local or not settings['push_saves'] or row.get('hold'):
            if row.get('hold'):
                row['message'] = 'После восстановления архива выберите игру для переноса сохранений'
            return
        if not confirm():
            _problem(row, CHECK_GAME)
            return
        with s.lock:
            if not s.read_json(s.STATE / 'selection.json', {}).get(g['path'], True):
                return
            dav.publish(slot, checked(s, local), overwrite=False, progress=progress)
            if dav.remote_hash(slot) != (local['sha256'], local['size']):
                raise ValueError('Сохранение не прошло проверку после переноса')
        accept(row, local)
        summary['sent'] += 1
        s.event('Сохранение перенесено на Apple TV: ' + slot)
        return
    row.pop('missing_after_conflict', None)
    if not settings['pull_saves']:
        if type(size) is not int or not 0 < size <= LIMIT:
            raise ValueError('Неверный размер сохранения на Apple TV')
        if dav.remote_hash(slot) != (local['sha256'], local['size']):
            prior = row.get('remote')
            if prior and prior['sha256'] != local['sha256']:
                remember(row, prior)
            row.update(unread=True, remote=None)
            _problem(row, 'Прогресс на Apple TV отличается. Получение на NAS отключено.', 'remote')
            return
        remote = local
    else:
        remote = fetch(s, dav, slot, size, row.get('remote'), confirm=confirm)
        if remote is None:
            _problem(row, CHECK_GAME)
            return
    row.pop('unread', None)
    previous = row.get('remote')
    if previous and previous['sha256'] != remote['sha256'] and previous != local:
        remember(row, previous)
    row['remote'] = remote
    if local and remote['sha256'] == local['sha256']:
        accept(row, local)
    elif local and (row.get('base') != local['sha256'] or row.get('disputed') or row.get('hold')):
        row['disputed'] = True
        _problem(row, 'Версии отличаются. Выберите основную копию.', 'conflict')
    else:
        accept(row, remote)
        summary['pulled'] += 1
        s.event('Сохранение получено с Apple TV: ' + slot)


def run(s, dav, games, results, tracker, settings, *, verify=None, scope=None, checks=None):
    deep = verify is not None
    if not deep:
        migrate(s)
        checks = checks or integrity.Checks(s)
    index = ledger(s)
    by_name = candidates(games)
    summary = dict(checked=s.now(), pulled=0, sent=0, pending=0, conflicts=0, total=0, errors=[])
    if not deep:
        index['warnings'] = {}
        s.status['save_sync'] = summary
    index.setdefault('warnings', {})
    if not deep and not settings['push_saves'] and not settings['pull_saves']:
        return
    if not any(g['selected'] for g in games):
        return
    remote = remote_slots(s, dav)
    pending = []
    collisions = defaultdict(set)
    for path in remote:
        collisions[norm(path)].add(path)
    owners = defaultdict(set)
    locations = defaultdict(set)
    known_locations = defaultdict(set)
    for path in remote:
        name = PurePosixPath(path).name
        for g in identify(path, by_name)[0]:
            locations[g['path'], norm(name)].add(path)
    for owner, records in index['games'].items():
        for path in records:
            collisions[norm(path)].add(path)
            owners[norm(path)].add(owner)
            known_locations[owner, norm(PurePosixPath(path).name)].add(path)

    def confirm_game(g):
        # A cached positive hash says nothing about a same-size replacement on
        # the device. Only re-read large discs on actual save changes/transfers.
        for part in (g['path'], *g['dependencies']):
            result = results.get(part, {})
            if result.get('state') == 'present':
                result.update(checks.confirm(part, s.safe_path(s.ROOT, part), dav))
            if result.get('state') != 'present':
                index['warnings'][g['path']] = CHECK_GAME
                return False
        return True

    for path in sorted({p for paths in collisions.values() for p in paths}):
        possible, reason = identify(path, by_name)
        if len(collisions[norm(path)]) != 1:
            reason = 'Неоднозначный регистр пути сохранения'
        if len(possible) == 1:
            key = possible[0]['path'], norm(PurePosixPath(path).name)
            # A device reset erases the clue about which directory was active.
            # Keep all versions but require a deliberate choice of destination.
            if (locations[key] or known_locations[key]) - {path}:
                reason = 'Путь слота изменился или дублируется. Проверьте каталоги сохранений.'
                existing = index['games'].get(key[0], {}).get(path)
                if existing:
                    existing['disputed'] = True
                    if path not in remote:
                        _missing_disputed(existing)
                    if locations[key]:
                        existing.pop('missing_after_conflict', None)
        if len(possible) == 1 and owners[norm(path)] - {possible[0]['path']}:
            reason = 'Сохранение ранее принадлежало другой игре'
        if reason:
            for g in possible:
                index['warnings'][g['path']] = reason
                existing = index['games'].get(g['path'], {}).get(path)
                if existing:
                    _problem(existing, reason)
            continue
        if not possible:
            continue
        g = possible[0]
        if not g['selected'] or (verify and verify != g['path']):
            continue
        parts = [g['path'], *g['dependencies']]
        if any(results.get(p, {}).get('state') != 'present' for p in parts):
            index['warnings'][g['path']] = CHECK_GAME
            continue
        rows = index['games'].setdefault(g['path'], {})
        row = rows.get(path)
        if not row:
            if path not in remote or not settings['pull_saves']:
                continue
            if not deep and not confirm_game(g):
                continue
            row = new_row(s, g, path)
        local = row['local']
        if deep:
            if not local:
                continue
            same = path in remote and dav.remote_hash(path) == (local['sha256'], local['size'])
            same = same and s.digest(checked(s, local)) == local['sha256']
            scope.add(path)
            results[path] = dict(size=local['size'], state='present' if same else
                                 'missing' if path not in remote else 'conflict', verification='sha256',
                                 verified_at=s.now(), remote_size=remote.get(path))
            continue
        if not settings['pull_saves'] and path in remote and not local:
            continue
        rows[path] = row
        tracker.owner[path] = g['path']
        results[path] = dict(size=(local or {}).get('size') or remote.get(path, 0), state='unknown')
        if path not in remote and settings['push_saves'] and local and not row.get('hold'):
            results[path]['state'] = 'missing'
        pending.append((g, row))
    if deep:
        return
    summary['total'] = len(pending)
    summary['pending'] = len(pending)
    tracker.update_counts()
    for g, row in pending:
        slot = row['path']
        try:
            if results[slot]['state'] == 'missing':
                s.status.update(phase='syncing', current=slot)
                tracker.start(slot)
            _sync_slot(s, dav, g, row, remote.get(slot), settings, summary, tracker.measure,
                       lambda: confirm_game(g))
        except Exception as exc:
            _problem(row, str(exc), 'error')
            summary['errors'].append(slot + ': ' + str(exc))
            s.event('Не удалось сверить сохранение ' + slot + ': ' + str(exc))
        item = results[slot]
        if row.get('local'):
            item['size'] = row['local']['size']
        item['state'] = {'synced':'present', 'conflict':'conflict', 'blocked':'blocked',
                         'error':'held'}.get(row['status'], 'disabled')
        if row['status'] == 'synced':
            item.update(verification='sha256', verified_at=s.now(), remote_size=row['remote']['size'])
        if item['state'] == 'conflict':
            summary['conflicts'] += 1
        summary['pending'] -= 1
        if tracker.current:
            tracker.finish()
            s.status['current'] = None
        else:
            tracker.update_counts()
    index['checked'] = s.now()
    commit(s, index, preserve_selection=True)


def resolve(s, body, restore=False):
    if not s.sync_lock.acquire(blocking=False):
        raise ValueError('Дождитесь завершения синхронизации')
    try:
        with s.lock:
            path, slot = body.get('path'), body.get('slot')
            games = s.catalog()
            choices, reason = identify(slot, candidates(games))
            if reason or not choices or choices[0]['path'] != path:
                raise ValueError('Нет однозначного соответствия сохранения игре')
            s.safe_path(s.STATE, slot)
            g = choices[0]
            index = ledger(s)
            if restore and body.get('selected') is not g['selected']:
                raise ValueError('Изменился выбор игры. Подтвердите восстановление заново.')
            row = index['games'].get(path, {}).get(slot)
            if not row or any(other != path and any(norm(other_slot) == norm(slot) for other_slot in rows)
                              for other, rows in index['games'].items()):
                raise ValueError('Не удалось подтвердить принадлежность сохранения игре')
            local = row['local']
            remote = row.get('remote')
            if (not local or local['sha256'] != body.get('local')
                    or (remote or {}).get('sha256') != body.get('remote')
                    or row['binding'] != identity(s, g, slot)):
                raise ValueError('Версии изменились, откройте сравнение заново')
            checked(s, local)
            if restore:
                versions = list(row['history'])
                if g['selected'] and row.get('missing_after_conflict') and not remote:
                    versions.append(local)
                choice = next((v for v in versions if v['sha256'] == body.get('version')), None)
            else:
                if not g['selected'] or row['status'] != 'conflict' or not remote:
                    raise ValueError('Выберите игру и повторите сверку')
                choice = {'tv':remote, 'nas':local}.get(body.get('choice'))
            if not choice:
                raise ValueError('Версия не найдена')
            source = checked(s, choice)
            if g['selected']:
                dav = s.DAV()
                if any(dav.remote_hash(p)[0] != s.digest(s.safe_path(s.ROOT, p))
                       for p in (path, *g['dependencies'])):
                    raise ValueError('Файлы игры на Apple TV отличаются')
                entries = remote_slots(s, dav)
                by_name = candidates(games)
                if any(other != slot and norm(PurePosixPath(other).name) == norm(PurePosixPath(slot).name)
                       and g in identify(other, by_name)[0] for other in entries):
                    raise ValueError('Неоднозначный путь сохранения')
                current = fetch(s, dav, slot, entries[slot], remote) if slot in entries else None
                if current != remote:
                    raise ValueError('Версия на Apple TV изменилась. Повторите проверку.')
                if remote and choice['sha256'] != remote['sha256']:
                    remember(row, remote)
                if not remote or choice['sha256'] != remote['sha256']:
                    dav.publish(slot, source, overwrite=bool(remote), expected_remote=(remote or {}).get('sha256'))
                    if dav.remote_hash(slot) != (choice['sha256'], choice['size']):
                        raise ValueError('Не удалось проверить сохранение после записи')
                accept(row, choice)
            else:
                remember(row, local)
                row.update(local=choice, base=None, status='local', message='')
                row['history'] = [v for v in row['history'] if v['sha256'] != choice['sha256']]
            if g['selected']:
                index['checked'] = s.now()
            commit(s, index)
            if g['selected']:
                files = s.status['files']
                files[slot] = dict(state='present', verification='sha256', verified_at=s.now(),
                                   size=choice['size'], remote_size=choice['size'])
                if s.recovery:
                    s.recovery.update_counts()
                summary = s.status.setdefault('save_sync', {})
                summary.update(checked=index['checked'], conflicts=sum(
                    item.get('state') == 'conflict' for name, item in files.items()
                    if name.partition('/')[0] in ROOTS))
            s.event('Выбрана версия сохранения: ' + slot)
            s.wake.set()
            return {'ok': True}
    finally:
        s.sync_lock.release()
