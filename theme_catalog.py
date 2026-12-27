"""Read a local XMB store or the public index and pin each selected archive."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from PIL import Image
import profiles

SOURCE = 'https://raw.githubusercontent.com/vakalistratov86/retroarch-themes/main/'
SLUG = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')
HASH = re.compile(r'[a-f0-9]{64}')
DEFAULTS = json.loads(Path(__file__).with_name('theme_defaults.json').read_text('utf-8'))
COMPANIONS = ('wallpapers', 'cards')


def localized(item):
    if item['id'] not in DEFAULTS['titles']:
        return item
    name, style = DEFAULTS['titles'][item['id']]
    return dict(item, name=name, style=style)


BUILTIN = [localized(item) for item in DEFAULTS['themes']]
ORIGINAL = dict(id='original', name='Исходная', style='Стандартная')
_update = threading.Lock()
_stars = threading.Lock()
_files = [threading.Lock() for _ in range(16)]


def validate(doc):
    rows = doc.get('themes') if isinstance(doc, dict) else None
    if not isinstance(rows, list) or doc.get('schema') != 2 or not 1 <= len(rows) <= 1000:
        raise ValueError('Неизвестный формат каталога')
    ids = set()
    for row in rows:
        key = row.get('id') if isinstance(row, dict) else None
        if not isinstance(key, str) or not SLUG.fullmatch(key) or len(key) > 48 or key in ids:
            raise ValueError('Ошибка идентификатора темы')
        fields = {'id', 'name', 'style', 'preview', 'color', 'release', 'pack', 'font'}
        if set(row) != fields or any(not isinstance(v, str) or not v.strip() or len(v) > 80
                                     or not v.isprintable() for v in row.values()):
            raise ValueError('Неизвестные данные в каталоге')
        if (key == 'original' or not HASH.fullmatch(row['preview']) or not HASH.fullmatch(row['pack'])
                or not re.fullmatch('[a-fA-F0-9]{6}', row['color'])
                or not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', row['release'])):
            raise ValueError('Некорректная запись темы')
        ids.add(key)
    # Keep schema 2 rows unchanged for older clients. Each optional asset
    # is tied to an exact base ZIP and cannot double as another type of ZIP.
    packs = {row['pack'] for row in rows}
    used = set(packs)
    for kind in COMPANIONS:
        mapping = doc.get(kind, {})
        if not isinstance(mapping, dict) or any(
                key not in packs or not isinstance(digest, str) or not HASH.fullmatch(digest)
                or digest in used for key, digest in mapping.items()):
            raise ValueError(f'Некорректный список архивов темы ({kind})')
        used.update(mapping.values())
    return rows


def validate_selection(item):
    """Recheck a pinned selection, including one read from the offline queue."""
    if not isinstance(item, dict) or not isinstance(item.get('pack'), str):
        raise ValueError('Некорректная запись темы')
    row = dict(item)
    extra = {kind: {row['pack']: row.pop(kind)} for kind in COMPANIONS if kind in row}
    validate(dict(schema=2, themes=[row], **extra))


def stored_index(s):
    return s.read_json(s.STATE / 'theme-index-v2.json',
                       dict(themes=BUILTIN, wallpapers=DEFAULTS['wallpapers']))


def cached(s):
    index = dict(stored_index(s))
    # Include every companion digest in the UI version and any queued selection.
    for kind in COMPANIONS:
        mapping = index.pop(kind, {})
        if mapping:
            index['themes'] = [dict(row, **{kind: mapping[row['pack']]})
                               if row['pack'] in mapping else row for row in index['themes']]
    return index


def find(s, key):
    if key == ORIGINAL['id']:
        return ORIGINAL
    for item in cached(s)['themes']:
        if item['id'] == key:
            return item
    raise ValueError('Тема больше не доступна. Обновите каталог.')


def unlinked(path):
    if path.is_symlink() or path.is_junction():
        raise ValueError('Ссылки в локальном каталоге тем запрещены')
    return path


def local_store(s):
    """Local or explicitly offline installations never contact GitHub for themes."""
    store = unlinked(s.STATE / 'theme-store')
    marker = store / 'catalog.json'
    try:
        mode = marker.lstat().st_mode
    except FileNotFoundError:
        online = os.getenv('THEME_CATALOG_ONLINE', 'true').lower() == 'true'
        return None if online and s.read_json(s.STATE / 'preferences.json', {}).get('themes_online', True) else store
    if not stat.S_ISREG(mode):
        raise ValueError('Ожидается обычный файл theme-store/catalog.json')
    return store


def bounded_read(stream, limit):
    data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError('Превышен размер файла темы')
    return data


def _local_file(store, relative):
    """Resolve a regular file in the local mirror without following links."""
    if not isinstance(relative, str):
        raise ValueError('Недопустимый путь к файлу темы')
    path = unlinked(store)
    for part in relative.split('/'):
        if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9._-]*', part) or part.endswith('.'):
            raise ValueError('Недопустимый путь к файлу темы')
        path = unlinked(path / part)
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError('Ожидается обычный файл темы')
    return path


def read_local(store, relative, limit):
    path = _local_file(store, relative)
    with path.open('rb') as stream:
        return bounded_read(stream, limit)


def fetch(path, limit):
    with urllib.request.urlopen(SOURCE + path, timeout=15) as response:
        return bounded_read(response, limit)


def asset(s, item, kind, store=None):
    key, digest = item.get('id'), item.get(kind)
    if (kind != 'preview' or not isinstance(key, str) or not SLUG.fullmatch(key)
            or not isinstance(digest, str) or not HASH.fullmatch(digest)):
        raise ValueError('Неверный ресурс')
    path = s.STATE / 'theme-assets' / (digest + '.png')
    with _files[int(digest[0], 16)]:
        if path.is_file() and s.digest(path) == digest:
            return path
        if store is None:
            store = local_store(s)
        relative = f'catalog/{key}/{kind}-{digest}.png'
        raw = read_local(store, relative, 2 * 1024**2) if store else fetch(relative, 2 * 1024**2)
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError('Контрольная сумма изображения не совпадает')
        with Image.open(io.BytesIO(raw), formats=['PNG']) as image:
            if image.width > 3840 or image.height > 2160 or image.width * 9 != image.height * 16 or image.is_animated:
                raise ValueError('Требуется статичный PNG 16:9 до 3840 × 2160')
            image.load()
        path.parent.mkdir(exist_ok=True)
        tmp = path.with_suffix('.tmp')
        tmp.write_bytes(raw)
        tmp.replace(path)
        return path


def favorites(s):
    return s.read_json(s.STATE / 'theme-favorites.json', [])


def favorite(s, body):
    key = find(s, body.get('id'))['id']
    if not isinstance(body.get('starred'), bool):
        raise ValueError('Не выбрано состояние избранного')
    with _stars:
        ids = set(favorites(s))
        (ids.add if body['starred'] else ids.discard)(key)
        s.atomic_json(s.STATE / 'theme-favorites.json', sorted(ids))
        return sorted(ids)


def _has_preview(s, item, store):
    """Check only the current digest. Catalog reads never download an image."""
    digest = item['preview']
    if not HASH.fullmatch(digest):
        return False
    try:
        cache = unlinked(s.STATE / 'theme-assets')
        path = unlinked(cache / (digest + '.png'))
        if path.is_file() and path.stat().st_size <= 2 * 1024**2 and s.digest(path) == digest:
            return True
        if store:
            source = _local_file(store, f"catalog/{item['id']}/preview-{digest}.png")
            return source.stat().st_size <= 2 * 1024**2 and s.digest(source) == digest
    except (OSError, ValueError):
        pass  # Missing or unreadable artwork must not hide a theme.
    return False


def public(s):
    updating = _update.locked()
    catalog = cached(s)
    try:
        store = local_store(s)
        online = store is None and not catalog.get('error')
    except (OSError, ValueError):
        store, online = None, False
    # Availability is transient UI state. Do not include it in pinned versions.
    rows = [dict(item, version=profiles.version(item), preview_available=online or _has_preview(s, item, store))
            for item in catalog['themes']]
    return dict(catalog, themes=rows, updating=updating or _update.locked(),
                favorites=sorted(set(favorites(s)) & {t['id'] for t in catalog['themes']}))


def refresh(s):
    if not _update.acquire(blocking=False):
        return
    try:
        try:
            store = local_store(s)
            if store and not (store / 'catalog.json').exists():
                # Cache-only mode. There is no mirror to poll or preview to prefetch.
                return
            raw = read_local(store, 'catalog.json', 512 * 1024) if store else fetch('catalog.json', 512 * 1024)
            doc = json.loads(raw)
            rows = validate(doc)
            result = dict(themes=[localized(item) for item in rows], checked=s.now(), error='',
                          **{kind: doc.get(kind, {}) for kind in COMPANIONS})
        except Exception as exc:
            result = dict(stored_index(s), error='Не удалось обновить каталог. Показываем сохранённые темы.')
            s.event('Каталог тем: ' + str(exc))
        s.atomic_json(s.STATE / 'theme-index-v2.json', result)
        if not result['error']:
            # Cache previews separately so a single missing image cannot hide the entire list.
            def warm(row):
                try:
                    asset(s, row, 'preview', store)
                except Exception:
                    return False
                return True
            with ThreadPoolExecutor(max_workers=4) as pool:
                failed = list(pool.map(warm, rows)).count(False)
            if failed:
                s.event(f'Недоступно превью тем: {failed}')
    finally:
        _update.release()


def loop(s):
    while True:
        try:
            refresh(s)
        except Exception as exc:
            s.event('Ошибка обновления каталога тем: ' + str(exc))
        time.sleep(900)
