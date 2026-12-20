"""Private RetroArch settings snapshots and scoped Apple TV 4K (A10X) presets."""
import base64
import hashlib
import json
from pathlib import PurePosixPath, Path
import re
import tempfile
import time
from urllib.parse import quote
import uuid

# Keep driver/output selection and controller bindings specific to the device.
COMMON = dict(audio_sync='true', audio_rate_control='true', audio_out_rate='48000',
              video_vsync='true', video_swap_interval='1', video_shader_enable='false',
              video_hard_sync='false', video_frame_delay='0', video_frame_delay_auto='false',
              rewind_enable='false', run_ahead_enabled='false', preemptive_frames_enable='false')
PRESETS = {
    'NES': ('Nestopia', 'Моно, запас аудиобуфера 128 мс и штатная частота процессора. Без фильтра NTSC.',
            dict(audio_latency='128', audio_resampler='sinc', audio_rate_control_delta='0.010000'),
            dict(nestopia_audio_type='mono', nestopia_blargg_ntsc_filter='disabled',
                 nestopia_overclock='1x', nestopia_favored_system='auto')),
    'SNES': ('Snes9x', 'Автовыбор региона, интерполяция Gaussian и штатная скорость без разгона.',
             dict(audio_latency='80'), dict(snes9x_region='auto', snes9x_blargg='disabled',
             snes9x_audio_interpolation='gaussian', snes9x_overclock_cycles='disabled')),
    'Mega Drive': ('Genesis Plus GX', 'Автовыбор региона и синтез звука MAME YM2612 без тяжёлого фильтра NTSC.',
                   dict(audio_latency='80'), dict(genesis_plus_gx_region_detect='auto',
                   genesis_plus_gx_blargg_ntsc_filter='disabled', genesis_plus_gx_ym2612='mame (ym2612)')),
    'PlayStation': ('PCSX-ReARMed', 'Исходное разрешение, вывод без пропуска кадров и звук без отдельного потока SPU.',
                    dict(audio_latency='96'), dict(pcsx_rearmed_neon_enhancement_enable='disabled',
                    pcsx_rearmed_spu_thread='disabled', pcsx_rearmed_frameskip_type='disabled',
                    pcsx_rearmed_spu_reverb='enabled', pcsx_rearmed_dithering='enabled')),
    'DOS': ('DOSBox-pure', 'Вывод 60 Гц, автоматические циклы и обычное ядро без JIT. Для Future Wars — отдельный режим 286.',
            dict(audio_latency='96', video_waitable_swapchains='false'),
            dict(dosbox_pure_force60fps='true', dosbox_pure_cpu_core='normal',
                 dosbox_pure_audiorate='48000', dosbox_pure_cycles='auto')),
}
EXTENSIONS = {'.cfg', '.opt', '.rmp', '.ini', '.slangp', '.glslp', '.cgp', '.vcp'}
MAX_TOTAL = 32 * 1024 * 1024
ID = re.compile('[a-f0-9]{32}')
SETTING = re.compile(r'^([ \t]*)([a-zA-Z0-9_.-]+)[ \t]*=[ \t]*(.*)$')
VISIBLE = set(COMMON) | {k for _, _, cfg, opts in PRESETS.values() for k in (*cfg, *opts)}


def allowed(path):
    parts = path.split('/')
    return (len(parts) < 22 and all(p and not p.startswith('.') and not re.search(r'[\\\x00-\x1f]', p)
                                  and len(p.encode()) <= 220 for p in parts)
            and PurePosixPath(path).suffix.lower() in EXTENSIONS
            and (parts[0] in ('config', 'remaps', 'autoconfig') and len(parts) > 1
                 or len(parts) == 1 and path.startswith('retroarch')))


def encode(files):
    return {p: base64.b64encode(b).decode('ascii') for p, b in sorted(files.items())}


def decode(data):
    if not isinstance(data, dict) or not data or len(data) > 4000:
        raise ValueError('Некорректный состав конфигурации')
    files = {}
    total = 0
    for path, value in data.items():
        if not allowed(path) or not isinstance(value, str):
            raise ValueError('Недопустимый файл настроек')
        files[path] = base64.b64decode(value, validate=True)
        total += len(files[path])
        if total > MAX_TOTAL or len(files[path]) > 8 * 1024 * 1024:
            raise ValueError('Конфигурация слишком велика')
    if not any(files.get(p) for p in ('retroarch.cfg', 'config/retroarch.cfg')):
        raise ValueError('Не найден retroarch.cfg. Проверьте подключение к RetroArch.')
    return files


def fingerprint(files):
    h = hashlib.sha256()
    for path, data in sorted(files.items()):
        h.update(path.encode() + b'\0' + hashlib.sha256(data).digest())
    return h.hexdigest()


def validate(record, ident):
    if not isinstance(record, dict) or record.get('id') != ident or not ID.fullmatch(ident):
        raise ValueError('Некорректный идентификатор профиля')
    for key, limit in [('name', 70), ('desc', 320), ('created', 32)]:
        value = record.get(key)
        if not isinstance(value, str) or len(value) > limit or (key != 'desc' and not value.strip()):
            raise ValueError('Проверьте название и описание профиля')
    if record.get('kind') == 'preset':
        if record.get('system') not in (*PRESETS, 'all') or 'files' in record:
            raise ValueError('Неизвестный профиль системы')
    elif record.get('kind') in ('snapshot', 'rollback') and 'system' not in record:
        decode(record['files'])
    else:
        raise ValueError('Неизвестный тип профиля')
    return record


def records(s):
    out = []
    for path in (s.STATE / 'profiles').glob('*.json'):
        if path.is_symlink() or not ID.fullmatch(path.stem):
            raise ValueError('Недопустимый файл профиля')
        out.append(validate(s.read_json(path, {}), path.stem))
    return sorted(out, key=lambda x: x['created'], reverse=True)


def save(s, record):
    ident = record['id']
    validate(record, ident)
    (s.STATE / 'profiles').mkdir(mode=0o700, exist_ok=True)
    s.atomic_json(s.STATE / 'profiles' / (ident + '.json'), record)


def seed(s):
    marker = s.STATE / 'profile-presets-v1.json'
    if marker.exists():
        return
    for system in ('all', *PRESETS):
        ident = uuid.uuid5(uuid.NAMESPACE_URL, 'retro-library/a10x/v1/' + system).hex
        if not (s.STATE / 'profiles' / (ident + '.json')).exists():
            save(s, dict(id=ident, created=s.now(), kind='preset', system=system,
                         name='Apple TV 4K · Все системы' if system == 'all' else system + ' · Apple TV 4K',
                         desc='Пять профилей для A10X и экрана 60 Гц. Настройки каждого ядра применяются отдельно.'
                         if system == 'all' else PRESETS[system][1]))
    s.atomic_json(marker, {'version': 1})


def snapshot(s, files, name, desc, kind='snapshot'):
    record = dict(id=uuid.uuid4().hex, created=s.now(), kind=kind, name=name, desc=desc, files=encode(files))
    save(s, record)
    return record


def import_capture(s, directory, created):
    """Make archived settings accessible separately from game saves."""
    files = {}
    total = 0
    for path in directory.rglob('*'):
        rel = path.relative_to(directory).as_posix()
        if path.is_file() and allowed(rel):
            size = path.stat().st_size
            total += size
            if size > 8 * 1024 * 1024 or len(files) >= 4000 or total > MAX_TOTAL:
                raise ValueError('Превышен размер профиля')
            files[rel] = path.read_bytes()
    if not any(files.get(p) for p in ('retroarch.cfg', 'config/retroarch.cfg')):
        return
    content = encode(files)
    if not any(p.get('files') == content for p in records(s)):
        snapshot(s, files, 'Из архива · ' + str(created)[:19], 'Настройки Apple TV на момент резервирования')


def read_device(s, dav):
    files = {}
    total = 0

    def walk(folder, depth):
        nonlocal total
        if depth > 20:
            raise ValueError('Слишком много вложенных папок настроек')
        for entry in dav.listing(folder) or []:
            name = s.filename(entry['name'])
            rel = folder + '/' + name if folder else name
            if 'size' not in entry:
                if folder or name in ('config', 'autoconfig', 'remaps'):
                    walk(rel, depth + 1)
            elif allowed(rel):
                total += entry['size']
                if entry['size'] > 8 * 1024 * 1024 or total > MAX_TOTAL or len(files) >= 4000:
                    raise ValueError('Превышен размер профиля')
                with tempfile.TemporaryDirectory() as tmp:
                    dest = Path(tmp) / 'settings'
                    _, length = dav.remote_hash(rel, dest)
                    if length != entry['size']:
                        raise ValueError('Настройки изменились при чтении. Обновите список.')
                    files[rel] = dest.read_bytes()
    walk('', 0)
    return decode(encode(files))


def update(data, values):
    lines = data.decode('utf-8-sig').splitlines(keepends=True)
    missing = dict(values)
    for i, line in enumerate(lines):
        match = SETTING.match(line)
        if match and match[2] in values:
            key = match[2]
            missing.pop(key, None)
            if match[3].strip().strip('"') != values[key]:
                lines[i] = f'{key} = "{values[key]}"\n'
    if not missing and ''.join(lines) == data.decode('utf-8-sig'):
        return data
    text = ''.join(lines)
    if text and not text.endswith('\n'):
        text += '\n'
    text += ''.join(f'{key} = "{value}"\n' for key, value in missing.items())
    return text.encode('utf8')


def target(record, current):
    if record['kind'] != 'preset':
        return decode(record['files'])
    out = {}
    defaults = parse(current.get('config/retroarch.cfg', current.get('retroarch.cfg', b'')))
    for system, (core, _, cfg, opts) in PRESETS.items():
        if record['system'] not in (system, 'all'):
            continue
        folder = 'config/' + core + '/'
        for ext, values in [('.cfg', {**COMMON, **cfg}), ('.opt', opts)]:
            rel = folder + core + ext
            existing = current.get(rel, b'')
            own = parse(existing)
            needed = {k: v for k, v in values.items() if ext == '.opt' or k in own or defaults.get(k) != v}
            if needed or existing:
                out[rel] = update(existing, needed)
            # Existing per-game profiles outrank core settings. Preserve unrelated keys.
            for path, data in current.items():
                if path.startswith(folder) and path.endswith(ext) and path != rel:
                    keys = parse(data)
                    overrides = {k: v for k, v in values.items() if k in keys}
                    if overrides:
                        out[path] = update(data, overrides)
        if system == 'DOS':
            future = folder + 'Future Wars.opt'
            out[future] = update(current.get(future, out[folder + core + '.opt']),
                                 {**opts, 'dosbox_pure_cycles': '1320'})
    return out


def parse(data):
    return {m[2]: m[3].strip().strip('"') for line in data.decode('utf-8-sig', 'replace').splitlines()
            if (m := SETTING.match(line))}


def differences(current, desired, removed):
    changes = []
    defaults = parse(current.get('config/retroarch.cfg', current.get('retroarch.cfg', b'')))
    for path, data in sorted(desired.items()):
        if current.get(path) == data:
            continue
        old, new = parse(current.get(path, b'')), parse(data)
        hidden = 0
        count = len(changes)
        for key in sorted(old.keys() | new.keys()):
            if old.get(key) == new.get(key):
                continue
            if key not in VISIBLE:
                hidden += 1
                continue
            inherited = defaults.get(key) if path.startswith('config/') and path.endswith('.cfg') else None
            changes.append(dict(path=path, key=key, old=old.get(key, inherited), new=new.get(key)))
        if hidden or len(changes) == count:
            changes.append(dict(path=path, key=f'Другие параметры ({hidden})' if hidden else 'Файл настроек',
                                old='Есть' if path in current else 'Нет', new='Обновить' if path in current else 'Создать'))
    for path in sorted(removed):
        changes.append(dict(path=path, key='Лишнее переопределение', old='Есть', new='Убрать'))
    return changes


def plan(record, current):
    desired = target(record, current)
    removed = set()
    if record['kind'] != 'preset':
        # Exact restoration of core overrides. Never remove device drivers or global configs.
        removed = {p for p in current.keys() - desired.keys() if p.startswith(('config/', 'remaps/'))
                   and p.endswith(('.opt', '.rmp', '.cfg')) and p != 'config/retroarch.cfg'}
    return desired, removed


def version(item):
    return hashlib.sha256(json.dumps(item, sort_keys=True).encode()).hexdigest()


def report(s, selected=None):
    import themes
    records_list = records(s)
    cache = s.read_json(s.STATE / 'profile-device.json', {})
    current = decode(cache['files']) if cache else {}
    result = []
    for record in records_list:
        desired, removed = plan(record, current)
        row = {k: record[k] for k in ('id', 'kind', 'name', 'desc', 'created')}
        row.update(version=version(record), system=record.get('system'), files=sorted(desired),
                   changes=differences(current, desired, removed) if current else None)
        result.append(row)
    order = ['all', *PRESETS]
    result.sort(key=lambda p: order.index(p['system']) if p['kind'] == 'preset' else -1)
    matches = [p for p in result if p['changes'] == []]
    active = next((p for p in matches if p['id'] == cache.get('active')), None)
    if not active:
        active = next((p for p in matches if p['kind'] != 'preset' or p['system'] == 'all'), None)
    baseline = themes.baseline(records_list)
    queued = themes.pending(s)
    return dict(profiles=result, selected=selected, checked=cache.get('checked'),
                theme=themes.active(current, s), themeBase=baseline and baseline['id'],
                themeQueued=bool(queued), queuedTheme=queued.get('theme', themes.catalog.BUILTIN[0])['name'] if queued else '',
                active=active and active['id'], undo=cache.get('undo'),
                revision=fingerprint(current) if current else None)


def cache_device(s, files, active=None, undo=None):
    s.atomic_json(s.STATE / 'profile-device.json',
                  dict(checked=s.now(), files=encode(files), active=active, undo=undo))


def apply(s, dav, record, current):
    desired, removed = plan(record, current)
    writes = {p: v for p, v in desired.items() if current.get(p) != v}
    if not writes and not removed:
        raise ValueError('Настройки уже совпадают')
    rollback = snapshot(s, current, 'До замены · ' + time.strftime('%d.%m %H:%M:%S'),
                        'Перед отправкой «' + record['name'] + '»', 'rollback')
    cache_device(s, current, undo=rollback['id'])
    changed = []
    try:
        with tempfile.TemporaryDirectory() as tmp:
            for path in sorted(writes.keys() | removed, key=lambda p: (p.endswith('retroarch.cfg'), p)):
                if path in current and dav.remote_hash(path)[0] != hashlib.sha256(current[path]).hexdigest():
                    raise RuntimeError('Настройки на устройстве изменились')
                if path in removed:
                    dav.request('DELETE', '/' + quote(path, safe='/'))
                else:
                    local = Path(tmp) / 'config'
                    local.write_bytes(writes[path])
                    dav.publish(path, local, overwrite=path in current)
                changed.append(path)
        after = read_device(s, dav)
        if any(after.get(p) != v for p, v in desired.items()) or removed.intersection(after):
            raise RuntimeError('Проверка записанных настроек не прошла')
        cache_device(s, after, record['id'], rollback['id'])
    except Exception as exc:
        raise RuntimeError(f'Отправлено файлов: {len(changed)}. На NAS сохранена копия «{rollback["name"]}». {exc}') from exc
    s.event('Отправлена конфигурация: ' + record['name'])


def handle(s, op, body):
    import themes
    if not s.backup_lock.acquire(blocking=False):
        raise ValueError('Дождитесь завершения операции с профилями или архивом')
    try:
        items = records(s)
        ident = body.get('id')
        item = next((p for p in items if p['id'] == ident), None)
        if op in ('delete', 'edit', 'send') and not item:
            raise ValueError('Профиль не найден')
        if op in ('save', 'edit'):
            name = body.get('name', '').strip()
            desc = body.get('desc', '').strip()
            if not name or len(name) > 70 or len(desc) > 320:
                raise ValueError('Введите название и проверьте длину описания')
            if any(p['name'].casefold() == name.casefold() and (op != 'edit' or p != item) for p in items):
                raise ValueError('Такое название уже есть')
        if op == 'theme-queue':
            themes.queue(s, body)
            return report(s)
        if op == 'theme-cancel':
            (s.STATE / 'theme-request.json').unlink(missing_ok=True)
            s.event('Отменена отложенная установка темы')
            return report(s)
        if op == 'theme' and themes.pending(s):
            raise ValueError('Сначала отмените отложенную установку темы.')
        if op == 'delete' and item == themes.baseline(items):
            raise ValueError('Этот снимок нужен для возврата к исходному оформлению.')
        if op == 'delete':
            (s.STATE / 'profiles' / (ident + '.json')).unlink()
            s.event('Удалён профиль с NAS: ' + item['name'])
            ident = None
        elif op == 'edit':
            save(s, dict(item, name=name, desc=desc))
        elif op in ('refresh', 'send', 'save', 'theme'):
            if not s.sync_lock.acquire(blocking=False):
                raise ValueError('Идёт проверка или передача игр. Повторите после её завершения.')
            try:
                dav = s.DAV()
                current = read_device(s, dav)
                cache = s.read_json(s.STATE / 'profile-device.json', {})
                cache_device(s, current, cache.get('active'), cache.get('undo'))
                if op == 'theme':
                    if body.get('revision') != fingerprint(current):
                        raise ValueError('Настройки изменились. Обновите список.')
                    count = themes.apply(s, dav, current, themes.selection(s, body), items, cache)
                    return dict(report(s), verifiedAssets=count)
                if op == 'save':
                    ident = snapshot(s, current, name, desc)['id']
                    cache_device(s, current, ident, cache.get('undo'))
                    s.event('Сохранена конфигурация с Apple TV: ' + name)
                elif op == 'send':
                    if body.get('revision') != fingerprint(current) or body.get('version') != version(item):
                        raise ValueError('Настройки изменились. Обновите сравнение и подтвердите заново.')
                    apply(s, dav, item, current)
            finally:
                s.sync_lock.release()
        elif op != 'list':
            raise ValueError('Неизвестная операция')
        return report(s, ident)
    finally:
        s.backup_lock.release()
