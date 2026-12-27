"""Compare a selected NAS playlist to the device and explicitly resolve conflicts."""
import hashlib
import hmac
import json
from pathlib import Path, PurePosixPath
import secrets
import tempfile
import time
import uuid

import integrity


_KEY = secrets.token_bytes(32)
_LIMIT = 16 * 1024 * 1024
_STALE = 'Плейлист или выбор игр изменился. Откройте сравнение заново.'


def _read(file):
    if file.stat().st_size > _LIMIT:
        raise ValueError('Плейлист слишком велик для сравнения')
    raw = file.read_bytes()
    try:
        data = json.loads(raw.decode('utf-8-sig'))
    except (ValueError, RecursionError):
        raise ValueError('Не удалось прочитать JSON плейлиста. Замена отменена.') from None
    if not isinstance(data, dict) or not isinstance(data.get('items'), list):
        raise ValueError('Плейлист без списка игр. Замена отменена.')
    for item in data['items']:
        if not isinstance(item, dict) or not isinstance(item.get('path'), str) or not item['path']:
            raise ValueError('В плейлисте есть запись без пути к игре. Замена отменена.')
    return data, hashlib.sha256(raw).hexdigest()


def _index(items):
    # A playlist may contain multiple entries for one ROM (e.g. alternate cores).
    entries, seen = {}, {}
    for item in items:
        path = item['path'].split('RetroArch/', 1)[-1]
        seen[path] = seen.get(path, 0) + 1
        entries[path, seen[path]] = item
    return entries


def _short(value):
    text = str(value).strip().replace('\n', ' ')
    return text if len(text) <= 160 else text[:159] + '…'


def _label(item):
    return _short(item.get('label') or item['path'])


def _differences(device, nas):
    before, after = _index(device['items']), _index(nas['items'])
    result = {
        'device_count': len(before), 'nas_count': len(after),
        'added': [_label(v) for key, v in after.items() if key not in before],
        'removed': [_label(v) for key, v in before.items() if key not in after],
        'changed': [], 'settings': [],
    }

    def changes(old, new):
        return [f"{_short(k)}: {_short(old.get(k, '—'))} → {_short(new.get(k, '—'))}"
                for k in sorted(old.keys() | new.keys()) if k != 'items'
                and (k not in old or k not in new or old[k] != new[k])]

    for key, item in after.items():
        if key in before and item != before[key]:
            result['changed'].append(_label(item) + ' · ' + ', '.join(changes(before[key], item))[:600])
    result['settings'] = changes(device, nas)
    if [k for k in before if k in after] != [k for k in after if k in before]:
        result['settings'].append('Порядок игр')
    if device == nas:
        result['settings'].append('Различается только формат записи файла')
    return result


def _desired(server, path):
    games = server.catalog()
    sources = server.sync_sources(games)
    if path not in sources:
        raise ValueError('Плейлист не найден на NAS')
    local = sources[path]
    nas, digest = _read(local)
    by_path = {g['path']: g for g in games if g['selected'] and
               path == 'playlists/' + server.SYSTEMS[g['system']][0] + '.lpl'}
    required, missing = set(), set()
    for item in nas['items']:
        game = by_path.get(item['path'].split('RetroArch/', 1)[-1])
        if not game:
            raise ValueError(_STALE)
        # sync_sources deliberately withholds complete packages when any
        # dependency is missing. Report only the actual broken components.
        if game.get('missing_files'):
            missing.update(game['missing_files'])
        else:
            required.add(game['path'])
            required.update(game['dependencies'])
    versions = {}
    for rel in required:
        stamp = integrity.fingerprint(sources[rel]) if rel in sources and sources[rel].is_file() else None
        if not stamp or not stamp[0]:
            missing.add(rel)
        else:
            versions[rel] = stamp
    return local, nas, digest, versions, missing


def _blocked(server, dav, versions, missing):
    blocked = [rel + ' (отсутствует или повреждён на NAS)' for rel in sorted(missing)]
    checks = integrity.Checks(server)
    cache = {}
    for rel, stamp in sorted(versions.items()):
        file = PurePosixPath(rel)
        parent = str(file.parent)
        if parent not in cache:
            cache[parent] = {i['name']: i.get('size') for i in dav.listing(parent) or ()}
        actual = cache[parent].get(file.name)
        previous = server.status['files'].get(rel, {})
        evidence = checks.previous.get(rel, {})
        if actual is None:
            blocked.append(rel + ' (нет на Apple TV)')
        elif actual != stamp[0] or previous.get('state') == 'conflict':
            blocked.append(rel + ' (файл отличается)')
        elif not (server.status.get('online') and previous.get('state') == 'present' and
                  evidence.get('local') == stamp and evidence.get('match') and
                  0 <= time.time() - evidence['time'] < integrity.RECHECK):
            local = server.safe_path(server.ROOT, rel)
            if checks.compare(rel, local, dav, force=True)['state'] != 'present':
                blocked.append(rel + ' (контрольная сумма отличается)')
    return blocked


def _compare(server, path, token):
    if not isinstance(path, str) or path not in {'playlists/' + db + '.lpl' for db, *_ in server.SYSTEMS.values()}:
        raise ValueError('Неизвестный плейлист')
    if not server.sync_lock.acquire(blocking=False):
        raise ValueError('Дождитесь окончания синхронизации и повторите сравнение.')
    try:
        with server.lock:
            local, nas, digest, versions, missing = _desired(server, path)
        dav = server.DAV()
        name = PurePosixPath(path).name
        size = next((i.get('size') for i in dav.listing('playlists') or () if i['name'] == name), None)
        if size is None:
            raise ValueError('Плейлист на Apple TV не найден. Повторите проверку Apple TV.')
        if not 0 < size <= _LIMIT:
            raise ValueError('Недопустимый размер плейлиста на Apple TV')
        with tempfile.TemporaryDirectory(dir=server.STATE) as temp:
            copy = Path(temp) / name
            remote, length = dav.remote_hash(path, copy)
            device, downloaded = _read(copy)
            if length != size or remote != downloaded:
                raise ValueError(_STALE)
            revision = json.dumps([server.TARGET, path, digest, remote]).encode()
            expected = hmac.new(_KEY, revision, 'sha256').hexdigest()
            if token is not None and not hmac.compare_digest(token, expected):
                raise ValueError(_STALE)
            if digest == remote:
                raise ValueError('Плейлисты уже совпадают. Повторите проверку Apple TV.')
            blocked = _blocked(server, dav, versions, missing)
            if token is None:
                result = _differences(device, nas)
                result.update(path=path, token=expected if not blocked else '', blocked=blocked,
                              can_apply=not blocked)
                for field in ('added', 'removed', 'changed', 'settings', 'blocked'):
                    result[field + '_count'] = len(result[field])
                    result[field] = result[field][:100]
                return result
            if blocked:
                raise ValueError('Сначала проверьте файлы игры. ' + blocked[0])

            # Selection and metadata may have changed during the network reads.
            with server.lock:
                if _desired(server, path)[2:] != (digest, versions, missing):
                    raise ValueError(_STALE)
                backup = server.safe_path(server.STATE, 'playlist-history/' + uuid.uuid4().hex + '.lpl')
                backup.parent.mkdir(exist_ok=True)
                copy.replace(backup)
                dav.publish(path, local, overwrite=True, expected_remote=remote)
                if dav.remote_hash(path)[0] != digest:
                    raise RuntimeError('Не удалось подтвердить замену плейлиста. На NAS оставлена копия.')
                ack = server.STATE / 'acknowledged.json'
                known = server.read_json(ack, {})
                known[path] = digest
                server.atomic_json(ack, known)
                size = local.stat().st_size
                if path in server.status['files']:
                    server.status['files'][path].update(state='present', size=size, remote_size=size,
                                                        verification='sha256', verified_at=server.now())
                    if server.recovery:
                        server.recovery.update_counts()
                server.event(f'Плейлист заменён по подтверждению: {path}. Предыдущая версия: {backup.name}')
                server.wake.set()
                return {'applied': True, 'path': path, 'backup': backup.name}
    finally:
        server.sync_lock.release()


def preview(server, path):
    """Only read the device. Closing this preview keeps its playlist untouched."""
    return _compare(server, path, None)


def resolve(server, path, token):
    """Replace only the two exact versions reviewed in preview()."""
    if not isinstance(token, str) or not token.isascii() or len(token) != 64:
        raise ValueError('Сначала выполните сравнение плейлистов')
    return _compare(server, path, token)
