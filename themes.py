"""Install shared XMB assets and a selected, verified catalog wallpaper."""
import hashlib
from itertools import chain
import io
import re
from pathlib import Path
import tempfile
import time
import urllib.request
import zipfile

from PIL import Image

import profiles
import theme_catalog as catalog

PACK = 'night-air-1.0.0.zip'
URL = 'https://github.com/vakalistratov86/retroarch-themes/releases/download/v1.0.0/' + PACK
SHA256 = 'eee3b3a430a5f98149cc2c229da2ce6f10d50d9cf7409289f6e8ba52d02f5024'
BASE = 'downloads/RetroLibrary/night-air-v1'
ROOT = '~/Library/Caches/RetroArch/'
ART = ROOT + BASE + '/'
ICONS = 'assets/xmb/custom/png'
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


def active(files):
    if not files:
        return None
    opts = profiles.parse(files[config(files)])
    look = re.search(re.escape(BASE) + r'/looks/([a-z0-9-]+)/[a-f0-9]{64}\.png$', opts.get('menu_wallpaper', ''))
    if look:
        return look[1]
    return 'night-air' if any(BASE + '/' in opts.get(k, '') for k in
                              ('menu_wallpaper', 'xmb_font', 'thumbnails_directory')) else 'original'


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
    with package(s, True):
        pass
    if 'wallpaper' in row:
        catalog.asset(s, row, 'wallpaper')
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
        # A request queued by 1.4 always referred to Night Air.
        row = job.get('theme', catalog.BUILTIN[1])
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


def package(s, download=False):
    target = s.STATE / PACK
    if not target.exists() and download:
        with urllib.request.urlopen(URL, timeout=30) as response:
            payload = response.read(2 * 1024 * 1024)
        if hashlib.sha256(payload).hexdigest() != SHA256:
            raise ValueError('Не совпадает контрольная сумма пакета темы')
        temp = target.with_suffix('.partial')
        temp.write_bytes(payload)
        temp.replace(target)
    raw = target.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError('Неверная контрольная сумма ' + PACK)
    return zipfile.ZipFile(io.BytesIO(raw))


def images(s, frame):
    """Build private CRT thumbnails for selected games from the user's local artwork."""
    for game in s.catalog():
        if not game['selected']:
            continue
        system = s.SYSTEMS[game['system']][0]
        name = s.filename(re.sub(r'[&*/:`"<>?\\|]', '_', game['label']) + '.png')
        for folder in ('Named_Titles', 'Named_Snaps', 'Named_Boxarts'):
            path = s.safe_path(s.ROOT, f'thumbnails/{system}/{folder}/{name}')
            if path.is_file():
                break
        else:
            continue
        with Image.open(path) as src:
            if src.width * src.height > 16000000:
                raise ValueError('Слишком большое изображение для темы')
            canvas = frame.copy()
            if folder == 'Named_Boxarts':
                src.thumbnail((736, 552), Image.Resampling.LANCZOS)
                canvas.paste(src, ((canvas.width - src.width) // 2, 52 + (552 - src.height) // 2))
            else:
                canvas.paste(src.resize((736, 552), Image.Resampling.NEAREST), (72, 52))
            output = io.BytesIO()
            canvas.save(output, 'PNG', compress_level=2)
        # Standard Retro Library playlists select Boxarts on the right, Snaps on the left.
        # Only the right slot is populated in the private tree, so XMB draws one large TV.
        yield f'{BASE}/thumbnails/{system}/Named_Boxarts/{name}', output.getvalue()


def resources(s):
    with package(s, True) as pack:
        for name in sorted(pack.namelist()):
            if name.endswith('/') or name in ('preview.png', 'frame.png'):
                continue
            if name.startswith('png/'):
                path = ICONS + '/' + s.filename(name[4:])
            elif name.startswith('wallpapers/') or name in ('font.ttf', 'OFL.txt'):
                path = BASE + '/' + name
            else:
                raise ValueError('Неизвестный ресурс темы')
            yield path, pack.read(name)
        with Image.open(io.BytesIO(pack.read('frame.png'))) as frame:
            yield from images(s, frame.convert('RGBA'))


def install(s, dav, extra=()):
    """Never overwrite foreign icons. Interrupted installs are resumable."""
    folders = {}
    ownership = s.read_json(s.STATE / 'theme-owned.json', {})
    count = 0
    with tempfile.TemporaryDirectory() as tmp:
        for path, data in chain(extra, resources(s)):
            folder, name = path.rsplit('/', 1)
            if folder not in folders:
                folders[folder] = {i['name'] for i in dav.listing(folder) or []}
            exists = name in folders[folder]
            digest = hashlib.sha256(data).hexdigest()
            if exists:
                actual = dav.remote_hash(path)[0]
                if actual == digest:
                    count += 1
                    continue
                if not path.startswith(BASE + '/thumbnails/') or actual != ownership.get(path):
                    raise ValueError('Файл на Apple TV отличается. Замена отменена: ' + path)
            local = Path(tmp) / digest
            local.write_bytes(data)
            dav.publish(path, local, overwrite=exists)
            if dav.remote_hash(path)[0] != digest:
                raise RuntimeError('Проверка файла темы не прошла: ' + path)
            if path.startswith(BASE + '/thumbnails/'):
                ownership[path] = digest
                s.atomic_json(s.STATE / 'theme-owned.json', ownership)
            count += 1
    return count


def apply(s, dav, current, row, items, cache):
    choice = row['id']
    path = config(current)
    before = current[path]
    existing = active(current)
    count = 0
    if choice != 'original':
        opts = profiles.parse(before)
        if opts.get('assets_directory', ROOT + 'assets').rstrip('/') != ROOT + 'assets':
            raise ValueError('Для темы требуется стандартная папка ресурсов RetroArch на tvOS')
        if existing == 'original' and opts.get('xmb_theme') == '6':
            raise ValueError('В XMB уже выбран другой пользовательский набор значков')
        settings = SETTINGS.copy()
        extra = []
        if choice != 'night-air':
            png = catalog.asset(s, row, 'wallpaper')
            rel = f'{BASE}/looks/{choice}/{png.name}'
            extra.append((rel, png.read_bytes()))
            settings.update(menu_wallpaper=ROOT + rel, menu_dynamic_wallpaper_enable='false')
            for channel, value in zip(('red', 'green', 'blue'), bytes.fromhex(row['color'])):
                settings['menu_font_color_' + channel] = str(value)
        desired = profiles.update(before, settings)
        count = install(s, dav, extra)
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
    profiles.cache_device(s, {**current, path: desired}, cache.get('active'), cache.get('undo'))
    s.event(('Проверена тема «' + row['name'] + '», файлов: ' + str(count)) if choice != 'original'
            else 'Восстановлено исходное оформление RetroArch')
    return count
