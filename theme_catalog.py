"""Read the public XMB index. Verified packs are fetched from versioned GitHub releases."""
import hashlib
import io
import json
from pathlib import Path
import re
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
LOCAL_TITLES = {
    'night-air': ('Ночной эфир', 'Пиксельная'),
    'sakura': ('Сакура', 'Японская'),
    'neon-sunset': ('Неоновый закат', 'Ретровейв'),
    'silent-peaks': ('Тихие вершины', 'Природа'),
    'moon-base': ('Лунная база', 'Космос'),
    'after-credits': ('After Credits', 'Затерянные миры'),
}


def localized(item):
    if item['id'] not in LOCAL_TITLES:
        return item
    name, style = LOCAL_TITLES[item['id']]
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
    # Keep schema 2 rows unchanged so clients without wallpaper support can
    # still read the same catalog. Bind each companion to an exact base ZIP.
    wallpapers = doc.get('wallpapers', {})
    packs = {row['pack'] for row in rows}
    if not isinstance(wallpapers, dict) or any(
            key not in packs or not isinstance(digest, str) or not HASH.fullmatch(digest)
            or digest in packs for key, digest in wallpapers.items()):
        raise ValueError('Некорректный список фонов плейлистов')
    return rows


def validate_selection(item):
    """Recheck a pinned selection, including one read from the offline queue."""
    row = dict(item)
    extra = {}
    if 'wallpapers' in row:
        extra[row.get('pack')] = row.pop('wallpapers')
    validate(dict(schema=2, themes=[row], wallpapers=extra))


def stored_index(s):
    return s.read_json(s.STATE / 'theme-index-v2.json',
                       dict(themes=BUILTIN, wallpapers=DEFAULTS['wallpapers']))


def cached(s):
    index = stored_index(s)
    # A selection, including its version and offline queue entry, pins both ZIPs.
    wallpapers = index.pop('wallpapers', {})
    if wallpapers:
        index['themes'] = [dict(row, wallpapers=wallpapers[row['pack']])
                           if row['pack'] in wallpapers else row for row in index['themes']]
    return index


def find(s, key):
    if key == ORIGINAL['id']:
        return ORIGINAL
    for item in cached(s)['themes']:
        if item['id'] == key:
            return item
    raise ValueError('Тема больше не доступна. Обновите каталог.')


def fetch(path, limit):
    with urllib.request.urlopen(SOURCE + path, timeout=15) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError('Превышен размер файла темы')
    return data


def asset(s, item, kind):
    key, digest = item['id'], item[kind]
    if kind != 'preview' or not SLUG.fullmatch(key) or not HASH.fullmatch(digest):
        raise ValueError('Неверный ресурс')
    path = s.STATE / 'theme-assets' / (digest + '.png')
    with _files[int(digest[0], 16)]:
        if path.is_file() and s.digest(path) == digest:
            return path
        raw = fetch(f'catalog/{key}/{kind}-{digest}.png', 2 * 1024**2)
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


def public(s):
    catalog = cached(s)
    return dict(catalog, themes=[dict(item, version=profiles.version(item)) for item in catalog['themes']],
                favorites=sorted(set(favorites(s)) & {t['id'] for t in catalog['themes']}), updating=_update.locked())


def refresh(s):
    if not _update.acquire(blocking=False):
        return
    try:
        try:
            doc = json.loads(fetch('catalog.json', 512 * 1024))
            rows = validate(doc)
            result = dict(themes=[localized(item) for item in rows], wallpapers=doc.get('wallpapers', {}),
                          checked=s.now(), error='')
        except Exception as exc:
            result = dict(stored_index(s), error='Нет обновления с GitHub. Показываем сохранённые темы.')
            s.event('Каталог тем: ' + str(exc))
        s.atomic_json(s.STATE / 'theme-index-v2.json', result)
        if not result['error']:
            # Cache previews separately so a single missing image cannot hide the entire list.
            def warm(row):
                try:
                    asset(s, row, 'preview')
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
