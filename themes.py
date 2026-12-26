"""Verify and install XMB resources. Themes supply all artwork and projection data."""
from contextlib import contextmanager, nullcontext
import hashlib
import io
import json
import re
from pathlib import Path
import tempfile
import time
import urllib.request
import zipfile

from PIL import Image, ImageFont

from card_engine import CardEngine, KINDS
import profiles
import theme_catalog as catalog

RELEASES = 'https://github.com/vakalistratov86/retroarch-themes/releases/download'
BASE = 'downloads/RetroLibrary/night-air-v1'
ROOT = '~/Library/Caches/RetroArch/'
ART = ROOT + BASE + '/'
ICONS = 'assets/xmb/custom/png'
# Shell templates are independent of the much larger XMB playlist icon registry.
SHELLS = {name for name in catalog.DEFAULTS['platforms']
          if name + '-content.png' in catalog.DEFAULTS['legacy']}
PLATFORM_ICONS = {'png/' + name + '.png' for name in catalog.DEFAULTS['platforms']}
WALLPAPER_NAMES = {name + '.png' for name in catalog.DEFAULTS['platforms']}
SETTINGS = dict(menu_driver='xmb', xmb_theme='6', xmb_font=ART + 'font.ttf',
                menu_shader_pipeline='0', xmb_menu_color_theme='10',
                menu_wallpaper=ART + 'wallpapers/Nintendo - Nintendo Entertainment System.png',
                menu_wallpaper_opacity='1.000000', menu_dynamic_wallpaper_enable='true',
                dynamic_wallpapers_directory=ART + 'wallpapers', xmb_shadows_enable='true',
                xmb_alpha_factor='100', menu_font_color_red='255', menu_font_color_green='245',
                menu_font_color_blue='213', menu_left_thumbnails='0', menu_thumbnails='3',
                menu_thumbnail_background_enable='false', xmb_vertical_thumbnails='true',
                thumbnails_directory=ART + 'thumbnails', network_on_demand_thumbnails='false',
                playlist_show_sublabels='false', menu_xmb_thumbnail_scale_factor='100')


def config(files):
    return 'config/retroarch.cfg' if 'config/retroarch.cfg' in files else 'retroarch.cfg'


def active(files, s=None):
    if not files:
        return None
    opts = profiles.parse(files[config(files)])
    # tvOS can rewrite the previous config on suspension. For upgraded installations
    # the old paths remain valid, and the last verified pack identifies the active slot.
    if s and uses_slot(opts):
        installed = s.read_json(s.STATE / 'theme-art.json', {})
        if installed.get('slot') == BASE:
            return installed['theme']['id']
    edition = re.search(r'downloads/RetroLibrary/xmb/([a-z0-9-]+)/[a-f0-9]{16}/menu\.png$', opts.get('menu_wallpaper', ''))
    if edition:
        return edition[1]
    look = re.search(re.escape(BASE) + r'/looks/([a-z0-9-]+)/[a-f0-9]{64}\.png$', opts.get('menu_wallpaper', ''))
    if look:
        return look[1]
    return 'night-air' if any(BASE + '/' in opts.get(k, '') for k in
                              ('menu_wallpaper', 'xmb_font', 'thumbnails_directory')) else 'original'


def uses_slot(opts):
    return (opts.get('xmb_font') == ART + 'font.ttf'
            and opts.get('thumbnails_directory') == ART + 'thumbnails'
            and opts.get('menu_wallpaper') in (ART + 'menu.png', SETTINGS['menu_wallpaper']))


def baseline(items):
    return max((i for i in items if i['kind'] == 'rollback' and i.get('theme_base') == 'night-air'),
               key=lambda i: i['created'], default=None)


def signature(files):
    values = profiles.parse(files[config(files)])
    return profiles.version({k: values.get(k) for k in (*SETTINGS, 'assets_directory')})


def pending(s):
    return s.read_json(s.STATE / 'theme-request.json', {})


def selection(s, body):
    row = catalog.find(s, body.get('theme'))
    if row.get('preview') and body.get('version') != profiles.version(row):
        raise ValueError('Тема изменилась. Откройте каталог заново.')
    return row


def has_legacy_effects(saved):
    """Some old file records have extra rendering markers after the three sources."""
    return any(isinstance(v, list) and len(v) > 3 for v in saved.get('files', {}).values())


def verify_upgrade(s, row):
    """Do not replace an installed design with a flat fallback from a stale index."""
    catalog.validate_selection(row)
    if 'cards' not in row:
        saved = s.read_json(s.STATE / 'theme-art.json', {})
        previous = saved.get('theme', {})
        if previous.get('pack') == row['pack'] and ('cards' in previous or has_legacy_effects(saved)):
            raise ValueError('В каталоге нет данных для установленных карточек. Обновите каталог тем.')


def queue(s, body):
    cache = s.read_json(s.STATE / 'profile-device.json', {})
    row = selection(s, body)
    if not cache or row['id'] == 'original':
        raise ValueError('Сначала получите настройки Apple TV.')
    if pending(s):
        raise ValueError('Сначала отмените предыдущую установку.')
    files = profiles.decode(cache['files'])
    if body.get('revision') != profiles.fingerprint(files):
        raise ValueError('Обновите сравнение с Apple TV.')
    verify_upgrade(s, row)
    with package(s, row, True) as pack, wallpaper_pack(s, row):
        if 'cards' in row:
            with compositor(s, row, pack):
                pass
    s.atomic_json(s.STATE / 'theme-request.json',
                  dict(target=s.TARGET, signature=signature(files), created=s.now(), theme=row))
    s.event('«' + row['name'] + '» ожидает подключения RetroArch')
    s.wake.set()


def run_pending(s, dav):
    """Run inside the sync lock. Never reapply automatically after a failed attempt."""
    if not pending(s) or not s.backup_lock.acquire(blocking=False):
        return
    try:
        job = pending(s)
        if not job:
            return
        if job['target'] != s.TARGET:
            raise ValueError('Изменился адрес Apple TV')
        current = profiles.read_device(s, dav)
        cache = s.read_json(s.STATE / 'profile-device.json', {})
        profiles.cache_device(s, current, cache.get('active'), cache.get('undo'))
        if signature(current) != job['signature']:
            raise ValueError('Настройки оформления изменились. Примените тему вручную.')
        row = job.get('theme', {})
        if not row.get('pack'):
            raise ValueError('Изменился формат темы. Выберите тему в новом каталоге.')
        apply(s, dav, current, row, profiles.records(s), cache)
        s.event('Перезапустите RetroArch, чтобы увидеть «' + row['name'] + '»')
    except Exception as exc:
        s.event('Автоустановка темы остановлена: ' + str(exc))
    finally:
        (s.STATE / 'theme-request.json').unlink(missing_ok=True)
        s.backup_lock.release()


def original(current, saved):
    """Preserve unrelated edits since installation, including controller and audio changes."""
    keys = profiles.parse(saved)
    lines = current.decode('utf-8-sig').splitlines(keepends=True)
    keep = [line for line in lines if not ((m := profiles.SETTING.match(line)) and m[2] in SETTINGS and m[2] not in keys)]
    return profiles.update(''.join(keep).encode(), {k: keys[k] for k in SETTINGS if k in keys})


def folder(row):
    return f"downloads/RetroLibrary/xmb/{row['id']}/{row['pack'][:16]}"


def archive(s, row, download, *, kind='pack'):
    catalog.validate_selection(row)
    key, release = row['id'], row['release']
    digest = row[kind]
    target = s.STATE / 'theme-packs' / (digest + '.zip')
    if not target.exists() and download:
        store = catalog.local_store(s)
        if kind == 'cards':
            relative = f'catalog/cards/{digest}.zip'
            url = catalog.SOURCE + relative
        else:
            suffix = '-wallpapers' if kind == 'wallpapers' else ''
            relative = f'{key}{suffix}-{release}.zip'
            url = f'{RELEASES}/v{release}/{relative}'
        if store:
            payload = catalog.read_local(store, relative, 16 * 1024**2)
        else:
            with urllib.request.urlopen(url, timeout=60) as response:
                payload = response.read(16 * 1024**2 + 1)
        if len(payload) > 16 * 1024**2 or hashlib.sha256(payload).hexdigest() != digest:
            raise ValueError('Не совпадает контрольная сумма пакета темы')
        target.parent.mkdir(exist_ok=True)
        temp = target.with_suffix('.partial')
        temp.write_bytes(payload)
        temp.replace(target)
    if target.stat().st_size > 16 * 1024**2:
        raise ValueError('Слишком большой пакет')
    raw = target.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError('Неверная контрольная сумма темы')
    pack = zipfile.ZipFile(io.BytesIO(raw))
    if sum(m.file_size for m in pack.infolist()) > 32 * 1024**2:
        pack.close()
        raise ValueError('Слишком большой пакет')
    return pack


def wallpaper_pack(s, row):
    if 'wallpapers' not in row:
        return nullcontext()
    pack = archive(s, row, True, kind='wallpapers')
    try:
        names = pack.namelist()
        if not names or not set(names) <= WALLPAPER_NAMES or len(names) != len(set(names)):
            raise ValueError('Неверный список фонов плейлистов')
        for name in names:
            with Image.open(io.BytesIO(pack.read(name)), formats=['PNG']) as img:
                if (img.width > 3840 or img.height > 2160 or img.is_animated
                        or img.width * 9 != img.height * 16):
                    raise ValueError('Фон плейлиста должен быть статичным PNG 16:9 до 3840 × 2160')
                img.load()
        return pack
    except Exception:
        pack.close()
        raise


def package(s, row, download=False):
    pack = archive(s, row, download)
    try:
        expected = {'font.ttf', 'OFL.txt', 'labels.json', 'menu.png', 'playlist.png'}
        expected.update('png/' + name for name in catalog.DEFAULTS['legacy'])
        expected.update('shells/' + db + '.png' for db in SHELLS)
        expanded = expected | PLATFORM_ICONS | {'ATTRIBUTION.txt'}
        names = pack.namelist()
        if set(names) not in (expected, expanded) or len(names) != len(set(names)):
            raise ValueError('Неполный комплект ресурсов темы')
        if pack.testzip() or pack.read('font.ttf')[:4] != b'\x00\x01\x00\x00':
            raise ValueError('Повреждён пакет темы')
        ImageFont.truetype(io.BytesIO(pack.read('font.ttf')), 28)
        for name in names:
            if name.endswith('.png'):
                with Image.open(io.BytesIO(pack.read(name)), formats=['PNG']) as img:
                    if img.width > 3840 or img.height > 2160 or img.is_animated:
                        raise ValueError('Недопустимый размер изображения темы')
                    img.load()
        labels = json.loads(pack.read('labels.json'))
        if set(labels) != SHELLS:
            raise ValueError('Неверный список шаблонов')
        for db in SHELLS:
            with Image.open(io.BytesIO(pack.read('shells/' + db + '.png'))) as img:
                x, y, w, h = labels[db]
                if (not all(type(v) is int for v in (x, y, w, h)) or min(x, y) < 0
                        or min(w, h) < 64 or x + w > img.width or y + h > img.height):
                    raise ValueError('Неверная область этикетки')
        return pack
    except Exception:
        pack.close()
        raise


def artwork(s, games):
    for game in games:
        if not game['selected']:
            continue
        system = s.SYSTEMS[game['system']][0]
        name = s.filename(re.sub(r'[&*/:`"<>?\\|]', '_', game['label']) + '.png')
        for kind in ('Named_Boxarts', 'Named_Titles', 'Named_Snaps'):
            path = s.safe_path(s.ROOT, f'thumbnails/{system}/{kind}/{name}')
            if path.is_file():
                yield game, system, name, path
                break
        else:
            yield game, system, name, None


@contextmanager
def compositor(s, row, pack):
    """Only the locally reviewed reader sees the declarative layers, never theme code."""
    with archive(s, row, True, kind='cards') if 'cards' in row else nullcontext() as recipe:
        yield CardEngine(pack, recipe)


def picture_paths(s, system, name):
    return [s.safe_path(s.ROOT, f'thumbnails/{system}/{kind}/{name}')
            for kind in ('Named_Snaps', 'Named_Titles', 'Named_Boxarts')]


def ready_paths(s, row, db, name):
    """Optional prebuilt PNGs take priority as a complete set for one game."""
    if not row:
        return None
    edition = row.get('cards', row['pack'])
    prefix = f'theme-ready/{edition}/thumbnails/{db}'
    files = {k: s.safe_path(s.STATE, f'{prefix}/{k}/{name}') for k in KINDS}
    if not any(path.exists() for path in files.values()):
        return None
    if not all(path.is_file() for path in files.values()):
        raise ValueError('Неполный комплект миниатюр: ' + db + '/' + name)
    return files


def read_ready(path):
    if path.stat().st_size > 16 * 1024**2:
        raise ValueError('Слишком большая миниатюра')
    data = path.read_bytes()
    with Image.open(io.BytesIO(data), formats=['PNG']) as img:
        if img.width > 3840 or img.height > 2160 or img.is_animated:
            raise ValueError('Недопустимый размер миниатюры')
        img.load()
    return data


def images(s, engine, root, games, row):
    for game, db, name, _ in artwork(s, games):
        ready = ready_paths(s, row, db, name)
        if ready:
            pages = ((kind, read_ready(path)) for kind, path in ready.items())
        else:
            if engine is None:
                raise ValueError('Изменился комплект готовых миниатюр. Повторите синхронизацию.')
            paths = {path.parent.name: path for path in picture_paths(s, db, name)}
            pages = engine.render(db, game['label'], paths)
        for kind, data in pages:
            yield f'{root}/thumbnails/{db}/{kind}/{name}', data


def wallpaper_directory(root, row):
    # Keep the canonical directory specific to the pinned wallpaper pack.
    path = root + '/wallpapers'
    return path + '/' + row['wallpapers'][:16] if 'wallpapers' in row else path


def resources(s, row, games, root, settings):
    with package(s, row, True) as pack, wallpaper_pack(s, row) as scenes:
        for name in ('font.ttf', 'OFL.txt', 'menu.png'):
            yield root + '/' + name, pack.read(name)
        playlist = pack.read('playlist.png')
        directory = wallpaper_directory(root, row)
        supplied = set(scenes.namelist()) if scenes else set()
        playlists = {db + '.png' for db, *_ in s.SYSTEMS.values()}
        names = playlists | supplied
        for name in sorted(names):
            data = scenes.read(name) if name in supplied else playlist
            yield directory + '/' + name, data
            # tvOS can save the old Night Air directory from memory on exit.
            if root == BASE and scenes:
                yield BASE + '/wallpapers/' + name, data
        if root == BASE:
            # Replace our previous bonus scenes with this theme's generic
            # background. Leave all other files in the shared folder alone.
            owned = s.read_json(s.STATE / 'theme-owned.json', {})
            for name in sorted(WALLPAPER_NAMES - names):
                path = BASE + '/wallpapers/' + name
                if path in owned:
                    yield path, playlist
        if games or 'cards' in row:
            with compositor(s, row, pack) as engine:
                settings['xmb_shadows_enable'] = str(engine.style['shadows']).lower()
                yield from images(s, engine, root, games, row)
        if 'ATTRIBUTION.txt' in pack.namelist():
            yield root + '/ATTRIBUTION.txt', pack.read('ATTRIBUTION.txt')
        for path in sorted(pack.namelist()):
            if path.startswith('png/'):
                yield ICONS + '/' + path[4:], pack.read(path)


def install(s, dav, files):
    """Check all conflicts before replacing any shared icon. Remember verified writes."""
    folders, planned = {}, []
    ownership = s.read_json(s.STATE / 'theme-owned.json', {})
    count = 0
    # The read-only TrueNAS deployment has a 64 MiB /tmp. A full library
    # requires more room for preflight, so stage privately on the state volume.
    with tempfile.TemporaryDirectory(dir=s.STATE, prefix='.xmb-') as tmp:
        for path, data in files:
            folder_name, name = path.rsplit('/', 1)
            if folder_name not in folders:
                folders[folder_name] = {i['name'] for i in dav.listing(folder_name) or []}
            digest = hashlib.sha256(data).hexdigest()
            count += 1
            actual = None
            if name in folders[folder_name]:
                actual = dav.remote_hash(path)[0]
                if actual == digest:
                    ownership[path] = digest
                    continue
                legacy = catalog.DEFAULTS['legacy'].get(name) if folder_name == ICONS else None
                if path.startswith(BASE + '/'):
                    legacy = catalog.DEFAULTS['legacy_files'].get(path[len(BASE)+1:])
                if actual != ownership.get(path) and actual != legacy:
                    raise ValueError('Файл на Apple TV отличается. Замена отменена: ' + path)
            local = Path(tmp) / digest
            local.write_bytes(data)
            planned.append((path, local, actual))
        for path, local, actual in planned:
            if actual and dav.remote_hash(path)[0] != actual:
                raise ValueError('Во время передачи изменился файл: ' + path)
            dav.publish(path, local, overwrite=bool(actual))
            if dav.remote_hash(path)[0] != local.name:
                raise RuntimeError('Проверка файла темы не прошла: ' + path)
            ownership[path] = local.name
            s.atomic_json(s.STATE / 'theme-owned.json', ownership)
    s.atomic_json(s.STATE / 'theme-owned.json', ownership)
    return count


def sources(s, games, row=None):
    """Pin output to the content and the input files, independent of theme IDs."""
    result = {}
    for game, db, name, _ in artwork(s, games):
        ready = ready_paths(s, row, db, name)
        files = ready.values() if ready else picture_paths(s, db, name)
        result[f'{db}/{name}'] = dict(
            format=1, mode='ready' if ready else 'local', title=game['label'],
            pack=row.get('pack') if row else None, cards=row.get('cards') if row else None,
            inputs=[s.digest(p) if p.is_file() else None for p in files])
    return result


def sync_art(s, dav, games):
    """Keep installed companions pinned. Migrate old state only for the same base ZIP."""
    state = s.STATE / 'theme-art.json'
    saved = s.read_json(state, {})
    if not saved.get('carousel'):
        return
    row = saved['theme']
    catalog.validate_selection(row)
    if 'cards' not in row:
        # A previous installer generated its own projections. Never silently flatten
        # those thumbnails while waiting for the matching data to arrive.
        upgrade = next((r for r in catalog.cached(s)['themes']
                        if r['pack'] == row['pack'] and 'cards' in r), None)
        if upgrade:
            row = dict(row, cards=upgrade['cards'])
        elif has_legacy_effects(saved):
            return
    root = BASE if saved.get('slot') == BASE else folder(row)
    current = sources(s, games, row)
    changed = {key for key, stamp in current.items() if stamp != saved['files'].get(key)}
    if changed:
        files = profiles.read_device(s, dav)
        if profiles.parse(files[config(files)]).get('thumbnails_directory') != ROOT + root + '/thumbnails':
            return
        selected = [game for game, db, name, _ in artwork(s, games) if db + '/' + name in changed]
        if all(current[key]['mode'] == 'ready' for key in changed):
            count = install(s, dav, images(s, None, root, selected, row))
        else:
            with package(s, row, True) as pack, compositor(s, row, pack) as engine:
                count = install(s, dav, images(s, engine, root, selected, row))
        s.event('Обновлено комплектов миниатюр: ' + str(count // 3))
    if current != saved['files'] or row != saved['theme']:
        s.atomic_json(state, dict(theme=row, files=current, slot=root, carousel=True))


def apply(s, dav, current, row, items, cache):
    choice = row['id']
    path = config(current)
    before = current[path]
    existing = active(current)
    count = 0
    if choice != 'original':
        verify_upgrade(s, row)
        opts = profiles.parse(before)
        if opts.get('assets_directory', ROOT + 'assets').rstrip('/') != ROOT + 'assets':
            raise ValueError('Для темы требуется стандартная папка ресурсов RetroArch на tvOS')
        if existing == 'original' and opts.get('xmb_theme') == '6':
            raise ValueError('В XMB уже выбран другой пользовательский набор значков')
        root = BASE if uses_slot(opts) else folder(row)
        prefix = ROOT + root + '/'
        settings = dict(SETTINGS, xmb_font=prefix + 'font.ttf', menu_wallpaper=prefix + 'menu.png',
                        dynamic_wallpapers_directory=ROOT + wallpaper_directory(root, row),
                        thumbnails_directory=prefix + 'thumbnails')
        for channel, value in zip(('red', 'green', 'blue'), bytes.fromhex(row['color'])):
            settings['menu_font_color_' + channel] = str(value)
        games = s.catalog()
        stamps = sources(s, games, row)
        count = install(s, dav, resources(s, row, games, root, settings))
        desired = profiles.update(before, settings)
    elif existing != 'original':
        base = baseline(items)
        if not base:
            raise ValueError('Снимок исходной темы не найден. Восстановите профили из архива.')
        saved = profiles.decode(base['files'])
        desired = original(before, saved[config(saved)])
    else:
        raise ValueError('Проверьте выбранную тему')
    if before != desired:
        if dav.remote_hash(path)[0] != hashlib.sha256(before).hexdigest():
            raise ValueError('Настройки изменились при передаче. Обновите список.')
        record = profiles.snapshot(s, current, 'До смены темы · ' + time.strftime('%d.%m %H:%M:%S'),
                                   'Копия настроек перед сменой оформления XMB', 'rollback')
        if existing == 'original':
            record['theme_base'] = 'night-air'
            profiles.save(s, record)
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp) / 'retroarch.cfg'
            local.write_bytes(desired)
            dav.publish(path, local, overwrite=True)
        if dav.remote_hash(path)[0] != hashlib.sha256(desired).hexdigest():
            raise RuntimeError('Проверка retroarch.cfg не прошла. Исходная копия сохранена на NAS.')
    if choice == 'original':
        (s.STATE / 'theme-art.json').unlink(missing_ok=True)
    else:
        s.atomic_json(s.STATE / 'theme-art.json', dict(theme=row, files=stamps, slot=root, carousel=True))
    s.wake.set()
    profiles.cache_device(s, {**current, path: desired}, cache.get('active'), cache.get('undo'))
    s.event(('Проверена тема «' + row['name'] + '», файлов: ' + str(count)) if choice != 'original'
            else 'Восстановлено исходное оформление RetroArch')
    return count
