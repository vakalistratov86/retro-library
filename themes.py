"""Install versioned XMB packs and render private cartridge labels on the NAS."""
from contextlib import nullcontext
import hashlib
import io
import json
import re
from pathlib import Path
import tempfile
import time
import urllib.request
import zipfile

from PIL import Image, ImageDraw, ImageFont

import cartridges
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
    with package(s, row, True), wallpaper_pack(s, row):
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


def archive(s, row, download, *, wallpapers=False):
    catalog.validate_selection(row)
    key, release = row['id'], row['release']
    digest = row['wallpapers' if wallpapers else 'pack']
    if wallpapers:
        key += '-wallpapers'
    target = s.STATE / 'theme-packs' / (digest + '.zip')
    if not target.exists() and download:
        url = f'{RELEASES}/v{release}/{key}-{release}.zip'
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
    pack = archive(s, row, True, wallpapers=True)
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


# Only reshape the recessed plastic on known 976 x 896 templates. Other packs
# keep their own label coordinates, including future custom layouts.
def fit_window(canvas, system, window, ratio):
    x, y, w, h = window
    if canvas.size != (976, 896):
        return window
    if system == 'NES' and window == (382, 92, 364, 570) and .60 <= ratio <= .74:
        width = min(416, round(h * ratio))
        left = min(576 - width // 2, 778 - width)
        # The vent ends at x=344, the outside edge starts at x=792.
        # Move the recess and its accent stripe together, leaving both intact.
        box = (x - 16, 54, x + w + 16, 722)
        patch = canvas.crop(box)
        if left > x or left + width < x + w:
            # Extend plain plastic over the old border.
            canvas.paste(canvas.crop((353, 54, 365, 722)).resize((396, 668)), (366, 54))
        canvas.paste(patch.resize((width + 32, patch.height), Image.Resampling.LANCZOS),
                     (left - 16, box[1]))
        return left, y, width, h
    if system == 'DOS' and window == (248, 322, 480, 472) and .45 <= ratio <= .855:
        frame = canvas.crop((228, 304, 748, 839))
        canvas.paste(frame.resize((520, 549), Image.Resampling.LANCZOS), (228, 290))
        return x, y - 14, w, h + 14
    return window


def dos_label(cover, size, key):
    """Fill the unused strip of a portrait floppy label without cropping the art."""
    w, h = size
    gap = w - cover.width
    paper, ink = '#f6efdb', '#161c31'
    accent = {'night-air': '#d92240', 'sakura': '#a9263b', 'neon-sunset': '#af1771',
              'silent-peaks': '#18715c', 'moon-base': '#2b55a1'}.get(key, '#d92240')
    label = Image.new('RGBA', size, paper)
    draw = ImageDraw.Draw(label)
    draw.rectangle((gap-5, 0, w-1, h-1), fill=ink)
    draw.rectangle((0, 0, gap-6, 16), fill=accent)
    draw.rectangle((0, h-14, gap-6, h-1), fill=accent)
    for j, color in enumerate(('#eb4329', '#edaa22', '#178f78', '#1974b4')):
        draw.rectangle((9, 36+j*9, gap-15, 44+j*9), fill=color)
    mid = (gap-5)//2
    # Pillow bundles this scalable face even in the minimal NAS container.
    face = ImageFont.load_default(size=min(77, round((gap-16)*.96)))
    text = 'MS-DOS'
    bounds = face.getbbox(text, stroke_width=1)
    mark = Image.new('RGBA', (bounds[2]-bounds[0], bounds[3]-bounds[1]))
    ImageDraw.Draw(mark).text((-bounds[0], -bounds[1]), text, font=face,
                              fill=ink, stroke_width=1, stroke_fill=ink)
    mark = mark.transpose(Image.Transpose.ROTATE_270)
    label.alpha_composite(mark, (mid-mark.width//2, 232-mark.height//2))
    cx, cy = mid, h-65
    draw.rounded_rectangle((cx-28, cy-28, cx+28, cy+28), 5, outline=ink, width=4)
    draw.rectangle((cx-16, cy-28, cx+16, cy-11), fill=ink)
    draw.rectangle((cx+5, cy-25, cx+11, cy-15), fill=paper)
    draw.rectangle((cx-18, cy, cx+18, cy+27), fill=ink)
    for offset in (6, 13):
        draw.rectangle((cx-13, cy+offset, cx+13, cy+offset+2), fill=paper)
    label.alpha_composite(cover, (gap, 0))
    return label


def thumbnail(pack, game, system, path, key=None):
    with Image.open(io.BytesIO(pack.read(f'shells/{system}.png'))) as src:
        canvas = src.convert('RGBA')
    window = tuple(json.loads(pack.read('labels.json'))[system])
    platform = game['system']
    if path:
        with Image.open(path) as src:
            if src.width * src.height > 16000000:
                raise ValueError('Слишком большое изображение для темы')
            x, y, w, h = fit_window(canvas, platform, window, src.width / src.height)
            k = min(w / src.width, h / src.height)
            cover = src.convert('RGBA').resize((max(1, round(src.width*k)), max(1, round(src.height*k))),
                                               Image.Resampling.LANCZOS)
        if platform == 'DOS' and (w, h) == (480, 486) and w-cover.width >= 64 and cover.height == h:
            label = dos_label(cover, (w, h), key)
        else:
            # Show the recessed frame through the margins instead of dark filler.
            x += (w - cover.width)//2
            y += (h - cover.height)//2
            w, h = cover.size
            label = Image.new('RGBA', (w, h), '#141325')
            label.alpha_composite(cover)
    else:
        x, y, w, h = window
        label = Image.new('RGBA', (w, h), '#141325')
        text = game['label']
        draw = ImageDraw.Draw(label)
        font = pack.read('font.ttf')
        size = min(45, h//2)
        face = ImageFont.truetype(io.BytesIO(font), size)
        while size > 10 and draw.textlength(text, font=face) > w - 14:
            size -= 1
            face = ImageFont.truetype(io.BytesIO(font), size)
        draw.text((w//2, h//2), text, fill='#fff4dd', font=face, anchor='mm')
    mask = Image.new('L', (w, h))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w-1, h-1), radius=7, fill=255)
    canvas.paste(label, (x, y), mask)
    if key == 'after-credits' and cartridges.LABELS.get(platform) == window:
        return cartridges.render(canvas, platform)
    return canvas


def picture_paths(s, system, name):
    return [s.safe_path(s.ROOT, f'thumbnails/{system}/{kind}/{name}')
            for kind in ('Named_Snaps', 'Named_Titles', 'Named_Boxarts')]


def read_frame(path):
    if not path.is_file():
        return None
    with Image.open(path) as src:
        if src.width * src.height > 16000000:
            raise ValueError('Слишком большое изображение для карусели')
        src.thumbnail((900, 650), Image.Resampling.LANCZOS)
        return src.convert('RGBA')


def carousel(shell, frames, key, page):
    """Three native XMB preview modes, each a complete standalone PNG."""
    accent, edge = {
        'night-air': ('#ffda60', '#201638'), 'sakura': ('#b42d41', '#fff0d9'),
        'neon-sunset': ('#61faff', '#331037'), 'silent-peaks': ('#ffbd50', '#143e39'),
        'moon-base': ('#ff8641', '#152434'),
    }.get(key, ('#ffffff', '#182333'))
    screen, title, cover = frames
    if screen is None and title is None:
        return shell
    canvas = Image.new('RGBA', (1000, 1152))
    draw = ImageDraw.Draw(canvas)

    def paste(image, cx, cy, width, height):
        scale = min(width / image.width, height / image.height)
        size = (max(1, round(image.width*scale)), max(1, round(image.height*scale)))
        method = Image.Resampling.NEAREST if scale >= 1.65 else Image.Resampling.LANCZOS
        img = image.resize(size, method)
        canvas.alpha_composite(img, (cx - size[0]//2, cy - size[1]//2))

    def tile(image, cx, cy, w, h, focused):
        if image is None:
            return
        x, y = cx-w//2, cy-h//2
        radius = 4 if key == 'night-air' else 17
        draw.rounded_rectangle((x-8, y-8, x+w+8, y+h+8), radius, fill=edge,
                               outline=accent if focused else '#faf0df', width=6 if focused else 4)
        draw.rectangle((x, y, x+w, y+h), fill='#090b17')
        paste(image, cx, cy, w, h)

    if page == 0:
        paste(shell, 500, 399, 932, 834)
        if title is not None and screen is not None:
            tile(title, 273, 939, 414, 294, False)
            tile(screen, 727, 939, 414, 294, True)
        else:
            tile(screen or title, 500, 939, 450, 294, True)
    else:
        paste(shell, 500, 244, 560, 482)
        center, side = (screen, title) if page == 1 else (title, screen)
        tile(side, 138, 792, 240, 178, False)
        tile(cover, 862, 792, 240, 178, False)
        tile(center or side, 500, 781, 728, 552, True)
    for j in range(3):
        cx = 500 + (j-1)*47
        width = 16 if j == page else 9
        draw.rounded_rectangle((cx-width, 1112, cx+width, 1130), 9,
                               fill=accent if j == page else '#fff1de', outline=edge, width=3)
    return canvas


def images(s, pack, root, games, row):
    for game, system, name, path in artwork(s, games):
        if system in SHELLS:
            shell = thumbnail(pack, game, system, path, row['id'])
        else:
            # Newly registered systems can use their native cover until a shell is designed.
            shell = read_frame(path) if path else None
            if shell is None:
                continue
        frames = [read_frame(p) for p in picture_paths(s, system, name)]
        for page, kind in enumerate(('Named_Boxarts', 'Named_Snaps', 'Named_Titles')):
            output = io.BytesIO()
            carousel(shell, frames, row['id'], page).save(output, 'PNG', compress_level=2)
            yield f'{root}/thumbnails/{system}/{kind}/{name}', output.getvalue()


def wallpaper_directory(root, row):
    # Isolate bonus playlists from other themes even in the shared legacy slot.
    path = root + '/wallpapers'
    return path + '/' + row['wallpapers'][:16] if 'wallpapers' in row else path


def resources(s, row, games, root):
    with package(s, row, True) as pack, wallpaper_pack(s, row) as scenes:
        for name in ('font.ttf', 'OFL.txt', 'menu.png'):
            yield root + '/' + name, pack.read(name)
        playlist = pack.read('playlist.png')
        directory = wallpaper_directory(root, row)
        supplied = set(scenes.namelist()) if scenes else set()
        playlists = {db + '.png' for db, *_ in s.SYSTEMS.values()}
        for name in sorted(playlists | supplied):
            yield directory + '/' + name, scenes.read(name) if name in supplied else playlist
        yield from images(s, pack, root, games, row)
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


def sources(s, games, key=None):
    def stamp(path):
        return [path.stat().st_mtime_ns, path.stat().st_size] if path.is_file() else None
    result = {}
    for game, db, name, _ in artwork(s, games):
        stamps = [stamp(p) for p in picture_paths(s, db, name)]
        if game['system'] != 'PlayStation':
            stamps.append('fitted-label-v1')
        if key == 'after-credits' and game['system'] in cartridges.LABELS:
            stamps.append('perspective-25-v1')
        result[f'{db}/{name}'] = stamps
    return result


def sync_art(s, dav, games):
    """Only update cartridges when selection or source artwork changed."""
    state = s.STATE / 'theme-art.json'
    saved = s.read_json(state, {})
    if not saved.get('carousel'):
        return
    row = saved['theme']
    root = BASE if saved.get('slot') == BASE else folder(row)
    current = sources(s, games, row['id'])
    changed = {key for key in current if key not in saved['files'] or saved['files'][key] != current[key]}
    if changed:
        files = profiles.read_device(s, dav)
        if profiles.parse(files[config(files)]).get('thumbnails_directory') != ROOT + root + '/thumbnails':
            return
        selected = [game for game, db, name, _ in artwork(s, games) if db + '/' + name in changed]
        with package(s, row, True) as pack:
            count = install(s, dav, images(s, pack, root, selected, row))
        s.event('Обновлено картриджей: ' + str(count // 3))
    if current != saved['files']:
        s.atomic_json(state, dict(theme=row, files=current, slot=root, carousel=True))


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
        root = BASE if uses_slot(opts) else folder(row)
        prefix = ROOT + root + '/'
        settings = dict(SETTINGS, xmb_font=prefix + 'font.ttf', menu_wallpaper=prefix + 'menu.png',
                        dynamic_wallpapers_directory=ROOT + wallpaper_directory(root, row),
                        thumbnails_directory=prefix + 'thumbnails',
                        xmb_shadows_enable='false' if choice == 'sakura' else 'true')
        for channel, value in zip(('red', 'green', 'blue'), bytes.fromhex(row['color'])):
            settings['menu_font_color_' + channel] = str(value)
        desired = profiles.update(before, settings)
        games = s.catalog()
        stamps = sources(s, games, choice)
        count = install(s, dav, resources(s, row, games, root))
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
