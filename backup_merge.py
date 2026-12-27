"""Merge portable Retro Library records. Never import device state or executable code."""
import hashlib
import json
import math
import tarfile
from pathlib import PurePosixPath


def _relative(s, path, *, game=False):
    if not isinstance(path, str) or not path or path != str(PurePosixPath(path)):
        raise ValueError('Некорректный путь в данных архива')
    if game and not path.startswith('downloads/'):
        raise ValueError('Игра должна находиться внутри downloads')
    s.safe_path(s.ROOT, path)
    return path


def _entries(s, playlist):
    if not isinstance(playlist, dict) or not isinstance(playlist.get('items'), list):
        raise ValueError('Некорректный плейлист в копии или библиотеке')
    for entry in playlist['items']:
        if (not isinstance(entry, dict) or not isinstance(entry.get('path'), str)
                or not isinstance(entry.get('label'), str) or not entry['label'].strip()
                or any(not isinstance(entry[k], str) for k in ('core_name', 'core_path') if k in entry)):
            raise ValueError('Некорректная запись плейлиста')
        # RetroArch may have changed the tvOS container prefix since the backup.
        yield _relative(s, entry['path'].split('RetroArch/', 1)[-1], game=True), entry


def _record(record):
    """Validate metadata consumed by the UI and background enrichment worker."""
    if not isinstance(record, dict):
        return False
    for key in ('title', 'original_label', 'display_label', 'state', 'match', 'error',
                'developer', 'publisher', 'genre', 'year', 'wikidata_id'):
        value = record.get(key)
        if value is not None and not isinstance(value, str) and not (key == 'year' and type(value) is int):
            return False
    for key in ('retry_attempts', 'metadata_version'):
        value = record.get(key, 0)
        if type(value) is not int or value < 0:
            return False
    retry = record.get('next_retry')
    if retry is not None and (type(retry) not in (float, int) or not math.isfinite(retry)):
        return False
    for key in ('missing_fields', 'warnings', 'sources'):
        value = record.get(key, [])
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            return False
    for key in ('description', 'artwork_sources', 'field_sources'):
        value = record.get(key, {})
        if key == 'description' and value is None:
            continue
        if not isinstance(value, dict) or not all(isinstance(v, str) or v is None for v in value.values()):
            return False
    candidates = record.get('candidates', [])
    return isinstance(candidates, list) and all(
        isinstance(c, dict) and isinstance(c.get('title'), str) for c in candidates)


def _merge(s, kind, current, saved, plan):
    if kind == 'library':
        paths = {path for path, _ in _entries(s, saved)}
        added = [item for path, item in _entries(s, current) if path not in paths]
        plan['games_preserved'] += len(added)
        return dict(saved, items=saved['items'] + added)
    if kind == 'starred':
        if not isinstance(saved, list):
            raise ValueError('Некорректный список избранного')
        return sorted(set(current).union(_relative(s, item, game=True) for item in saved))
    if kind == 'favorites':
        if not isinstance(saved, list) or any(
                not isinstance(key, str) or len(key) > 48 or not s.theme_catalog.SLUG.fullmatch(key)
                for key in saved):
            raise ValueError('Некорректное избранное тем в архиве')
        plan['favorites_count'] = len(set(saved))
        return sorted(set(current).union(saved))
    if not isinstance(saved, dict):
        raise ValueError('Некорректные данные каталога в архиве')
    for path, value in saved.items():
        _relative(s, path, game=kind == 'cards')
        if kind == 'cards':
            if not _record(value):
                raise ValueError('Некорректная карточка игры в архиве: ' + path)
        elif not isinstance(value, bool):
            raise ValueError('Некорректный выбор игр')
    if kind == 'cards':
        plan['metadata_count'] = len(saved)
    return {**current, **saved}


def prepare(s, path, manifest, plan, merged):
    """Compute real preview counts and optional writes from the same merge rules.

    Only managed playlists are JSON here. User-supplied custom playlists may
    use other formats. The backup wins for matching paths, later additions stay.
    """
    playlists = {f'playlists/{db}.lpl' for db, *_ in s.SYSTEMS.values()}
    defaults = {'starred': [], 'save-index': {}, 'cards': {}, 'selection': {}, 'favorites': [], 'library': {'items': []}}
    with tarfile.open(path, 'r:') as archive:
        for member in archive:
            kind, rel = s.restore_member(member.name)
            if kind not in defaults or (kind == 'library' and rel not in playlists):
                continue
            if member.size > 32 * 1024**2:
                raise ValueError('Слишком большой файл каталога в архиве: ' + member.name)
            dest = s.safe_path(s.ROOT if kind == 'library' else s.STATE, rel)
            with archive.extractfile(member) as stream:
                raw = stream.read()
            if hashlib.sha256(raw).hexdigest() != manifest['files'][member.name]['sha256']:
                raise ValueError('Архив изменился во время проверки')
            current = s.read_json(dest, defaults[kind])
            saved = json.loads(raw)
            if kind == 'save-index':
                import save_archive
                result = save_archive.merge(s, saved, json.loads(json.dumps(current)), manifest['files'], plan)
            else:
                result = _merge(s, kind, current, saved, plan)
            data = raw if result == saved else json.dumps(
                result, ensure_ascii=False, indent=2, allow_nan=False).encode()
            if dest.exists():
                size = dest.stat().st_size
                plan['bytes'] += size + len(data)
                if result == current:
                    if kind == 'library' and s.digest(dest) != manifest['files'][member.name]['sha256']:
                        plan['replace'] -= 1
                        plan['unchanged'] += 1
                    data = None
            if kind != 'library' and data is not None:
                plan['state_changes'] += 1
            if merged is not None:
                merged[member.name] = data
