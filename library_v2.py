"""Preferences, editing and local presentation assets for the web library."""
from functools import lru_cache
import hashlib
import io
import os
from pathlib import Path
import re
import threading
import time
import zipfile

from card_engine import CardEngine
import save_sync

# These read-only assets belong to the web application. They are never
# sourced from the device, the XMB catalog or a mutable installation cache.
WEB_ART = Path(__file__).with_name('web-art')
WEB_ART_VERSION = 'library-1'
_render_lock = threading.Lock()
KINDS = ('Named_Boxarts', 'Named_Snaps', 'Named_Titles', 'Named_Banners')


def capabilities():
    return dict(metadata=os.getenv('METADATA_ENABLED', 'true').lower() == 'true',
                themes_online=os.getenv('THEME_CATALOG_ONLINE', 'true').lower() == 'true')


def settings(s):
    values = dict(interval=s.INTERVAL, auto=True, upload_selected=True, pull_saves=True,
                  push_saves=True, remember_view=True, **capabilities())
    saved = s.read_json(s.STATE / 'preferences.json', {})
    for k in values:
        if k in saved and type(values[k]) is type(saved[k]):
            values[k] = saved[k]
    for k, enabled in capabilities().items():
        values[k] = enabled and values[k]
    return values


def configure(s, body):
    with s.lock:
        current = settings(s)
        if not isinstance(body, dict) or not body:
            raise ValueError('Укажите параметры')
        for k, val in body.items():
            if k not in current or type(val) is not type(current[k]):
                raise ValueError('Некорректный параметр')
            if k == 'interval' and not 15 <= val <= 3600:
                raise ValueError('Интервал от 15 до 3600 секунд')
            if val and not capabilities().get(k, True):
                raise ValueError('Возможность отключена в настройках контейнера')
            current[k] = val
        s.atomic_json(s.STATE / 'preferences.json', current)
        s.event('Настройки библиотеки сохранены')
    s.wake.set()
    return {'settings': current}


def game_by_path(s, path):
    game = next((g for g in s.catalog() if g['path'] == path), None)
    if not game:
        raise ValueError('Игра не найдена')
    return game


def favorite(s, body):
    with s.lock:
        path = game_by_path(s, body.get('path'))['path']
        if type(body.get('favorite')) is not bool:
            raise ValueError('Не указан выбор')
        target = s.STATE / 'game-favorites.json'
        selected = set(s.read_json(target, []))
        (selected.add if body['favorite'] else selected.discard)(path)
        s.atomic_json(target, sorted(selected))
        return dict(ok=True, favorites=sorted(selected))


def art_paths(s, game):
    from metadata import artwork_label
    name = artwork_label(game['label'])
    db = s.SYSTEMS[game['system']][0]
    return [f'thumbnails/{db}/{kind}/{name}.png' for kind in KINDS]


def enrich(s, snap, files):
    index = save_sync.ledger(s)
    theme = s.read_json(s.STATE / 'theme-art.json', {}).get('theme', {})
    snap.update(version=s.VERSION, theme_id=theme.get('id'), theme_version=(theme.get('wallpapers') or theme.get('pack', ''))[:16],
                web_art_version=WEB_ART_VERSION, settings=settings(s),
                build=os.getenv('RETROARCH_BUILD', 'unknown'), capabilities=capabilities(),
                favorites=s.read_json(s.STATE / 'game-favorites.json', []))
    snap['interval'] = snap['settings']['interval']
    for game in snap['games']:
        path = game['path']
        info = save_sync.describe(s, path, index)
        art = [rel if rel in files else None for rel in art_paths(s, game)]
        stamps = [str((s.ROOT / rel).stat().st_mtime_ns) for rel in art if rel]
        game.update(save_count=sum(bool(x['local']) for x in info['slots']),
                    save_conflicts=sum(x['status'] == 'conflict' for x in info['slots']),
                    save_warning=info['warning'] or next((x['message'] for x in info['slots']
                        if x['status'] in ('blocked', 'error')), ''),
                    artwork=art[:3], banner=art[3], art_version='-'.join([WEB_ART_VERSION, *stamps]),
                    added=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(
                        (s.ROOT / path).stat().st_mtime)) if path in files else None)
        for x in info['slots']:
            if game['selected'] and x.get('local'):
                data = snap['files'].get(x['path'], {})
                snap['inventory'].append(dict(path=x['path'], size=x['local']['size'],
                                              state='unknown') | data)


def edit(s, body):
    import metadata
    with s.lock:
        game = game_by_path(s, body.get('path'))
        if s.metadata_manager and game['path'] in s.metadata_manager.pending:
            raise ValueError('Дождитесь завершения поиска сведений об игре')
        label = body.get('label', game['label'])
        if not isinstance(label, str):
            raise ValueError('Некорректное название')
        label = label.strip()
        s.filename(metadata.artwork_label(label) + '.png')
        if not label or any(g['path'] != game['path'] and g['system'] == game['system']
                and metadata.artwork_label(g['label']).casefold() == metadata.artwork_label(label).casefold()
                for g in s.catalog()):
            raise ValueError('Введите уникальное название для этой платформы')
        record = dict(game['metadata'], manual=True, state='ready', updated=s.now())
        for field in ('year', 'genre', 'developer', 'publisher', 'language', 'description'):
            if field not in body:
                continue
            value = body[field]
            if field == 'year' and type(value) is int:
                value = str(value)
            if value is None:
                value = ''
            if not isinstance(value, str) or len(value) > (6000 if field == 'description' else 240):
                raise ValueError('Некорректное значение поля ' + field)
            if field == 'year' and value and not re.fullmatch('[0-9]{4}', value):
                raise ValueError('Год должен содержать четыре цифры')
            if field == 'description':
                if value != (record.get(field) or {}).get('text', ''):
                    record[field] = {'text': value.strip()} if value else None
            else:
                record[field] = value.strip()
        record['title'] = label
        record.setdefault('original_label', game['label'])
        images = {kind: s.safe_path(s.ROOT, rel).read_bytes() for kind, rel in
                  zip(KINDS, art_paths(s, game)) if (s.ROOT / rel).is_file()}
        for dest, key in zip(art_paths(s, dict(game, label=label)), KINDS):
            target = s.safe_path(s.ROOT, dest)
            if target.is_file() and target.read_bytes() != images.get(key):
                raise ValueError('Изображения с таким именем уже существуют')
        metadata.MetadataManager(s).apply_canonical(game, record, images)
    s.event('Изменена карточка: ' + label)
    s.wake.set()
    return dict(ok=True)


@lru_cache(maxsize=1)
def _web_cards():
    # Keep one validated projection engine for all covers. Access is serialized
    # by _render_lock, including ZipFile reads. No network or user files here.
    media = zipfile.ZipFile(io.BytesIO((WEB_ART / 'media.zip').read_bytes()))
    layers = zipfile.ZipFile(io.BytesIO((WEB_ART / 'layers.zip').read_bytes()))
    return CardEngine(media, layers)


def art(s, kind, query):
    """Render the same web artwork regardless of the Apple TV theme."""
    if kind == 'banner':
        system = query.get('system', [''])[0]
        if system not in (*s.SYSTEMS, 'menu'):
            return None
        name = 'menu' if system == 'menu' else s.SYSTEMS[system][0]
        with zipfile.ZipFile(WEB_ART / 'scenes.zip') as scenes:
            return scenes.read(name + '.png')
    if kind not in ('hero', 'card'):
        return None
    game = game_by_path(s, query.get('path', [''])[0])
    if kind == 'hero':
        path = s.safe_path(s.ROOT, art_paths(s, game)[3])
        return path.read_bytes() if path.is_file() else None
    cover = s.safe_path(s.ROOT, game['cover']) if game['cover'] else None
    db = s.SYSTEMS[game['system']][0]
    key = hashlib.sha256(repr((WEB_ART_VERSION, db, game['label'],
                               s.digest(cover) if cover else '')).encode()).hexdigest()
    dest = s.safe_path(s.STATE, 'card-cache/' + key + '.png')
    with _render_lock:
        if not dest.is_file():
            engine = _web_cards()
            if db not in engine.systems:
                return cover.read_bytes() if cover else None
            card = engine.thumbnail(db, game['label'], cover)
            output = io.BytesIO()
            card.crop(card.getbbox()).save(output, 'PNG', compress_level=2)
            dest.parent.mkdir(parents=True, exist_ok=True)
            temp = dest.with_suffix('.partial')
            temp.write_bytes(output.getvalue())
            temp.replace(dest)
        return dest.read_bytes()
