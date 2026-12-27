"""Resolve game data from the NAS, independently of the files last seen on Apple TV."""
from graphlib import CycleError, TopologicalSorter
from pathlib import PurePosixPath
import re


_WOLF_BASE = ('audiohed', 'audiot', 'gamemaps', 'maphead', 'vgadict', 'vgagraph', 'vgahead', 'vswap')
_MISSION_EXTRA = ('gamemaps', 'maphead', 'vswap')
_MISSIONS = {'.sd1', '.sd2', '.sd3'}
_WOLF_DATA = {'.wl1', '.wl6', '.sod', '.sdm'} | _MISSIONS
_WOLF_SYSTEM = 'system/ecwolf.pk3'


def wolf_data(path):
    return PurePosixPath(path).suffix.lower() in _WOLF_DATA


def bundle_folders(files):
    """Reserve nested DOS package folders, never the shared DOS library root."""
    return {PurePosixPath(p).parent for p in files
            if p.startswith('downloads/Library/DOS/') and p.count('/') > 3 and wolf_data(p)}


def managed_only(path, folders):
    """Never auto-upload loose ECWolf data, package saves or local settings."""
    if path.casefold() == _WOLF_SYSTEM or wolf_data(path):
        return True
    return bool(folders) and any(parent in folders for parent in PurePosixPath(path).parents)


def _wolf_dependencies(rel, resolve):
    """A Spear mission uses the base SOD files plus its own three data files."""
    launch = PurePosixPath(rel)
    suffix = launch.suffix.lower()
    base = '.sod' if suffix in _MISSIONS else suffix
    expected = [part + base for part in _WOLF_BASE]
    if suffix in _MISSIONS:
        expected.extend(part + suffix for part in _MISSION_EXTRA)
    # Keep the actual case of the files on a case-sensitive NAS. Never glob
    # the whole folder into a package (saves, settings, other mission packs).
    folder = resolve(rel).parent
    names = {p.name.casefold(): p.name for p in folder.iterdir()} if folder.is_dir() else {}
    if 'gamemaps' + base not in names and 'maptemp' + base in names:
        expected[expected.index('gamemaps' + base)] = 'maptemp' + base
    deps = [(launch.parent / names.get(name, name)).as_posix()
            for name in expected if name != launch.name.casefold()]
    deps.append(_WOLF_SYSTEM)
    for path in deps:
        resolve(path)  # Reject symlinks even if the package is currently deselected.
    return deps


def _disc_references(local):
    content = local.read_text('utf-8-sig', errors='replace')
    if local.suffix.lower() == '.m3u':
        return [s for line in content.splitlines() if (s := line.strip()) and not s.startswith('#')]
    # Only FILE directives are tracks, never a REM comment containing "FILE".
    return [m.group(1) or m.group(2) for m in re.finditer(
        r'^[ \t]*FILE[ \t]+(?:"([^"\r\n]+)"|([^"\s]+))(?=\s|$)', content, re.I | re.M)]


def dependencies(rel, resolve, invalid=None):
    """Expand M3U -> CUE -> tracks and raw ECWolf packages, keeping missing paths."""
    if wolf_data(rel):
        return _wolf_dependencies(rel, resolve)
    pending = [rel]
    seen = {rel}
    descriptors = {}
    for path in pending:
        if PurePosixPath(path).suffix.lower() not in ('.cue', '.m3u'):
            continue
        local = resolve(path)
        if not local.is_file():
            continue
        refs = _disc_references(local)
        if not refs and invalid is not None:
            invalid.add(path)
        for ref in refs:
            dep = (PurePosixPath(path).parent / ref).as_posix()
            resolve(dep)
            if PurePosixPath(dep).suffix.lower() in ('.cue', '.m3u'):
                descriptors.setdefault(path, set()).add(dep)
            if dep in seen:
                continue
            if len(pending) >= 1000:
                raise ValueError('Слишком много зависимостей диска')
            seen.add(dep)
            pending.append(dep)
    if descriptors and invalid is not None:
        # A cycle can contain only existing, non-empty files and still be unplayable.
        try:
            TopologicalSorter(descriptors).prepare()
        except CycleError as exc:
            invalid.update(exc.args[1])
    return pending[1:]


def requirements(rel, resolve):
    invalid = set()
    deps = dependencies(rel, resolve, invalid)
    for path in (rel, *deps):
        file = resolve(path)
        if not file.is_file() or file.stat().st_size == 0:
            invalid.add(path)
    return deps, sorted(invalid)


def core_info(item, rel, build):
    """A playlist association is not evidence that the actual core is installed."""
    name = item.get('core_name') if isinstance(item.get('core_name'), str) else ''
    path = item.get('core_path') if isinstance(item.get('core_path'), str) else ''
    status = 'unknown'
    ecwolf = wolf_data(rel) or 'ecwolf' in (name + ' ' + path).casefold()
    if ecwolf:
        if build == 'app-store-1.22.2':
            status = 'unsupported'
            reason = 'В RetroArch 1.22.2 из App Store для Apple TV нет ядра ECWolf.'
        else:
            reason = ('Требуется ECWolf. Проверьте список ядер в RetroArch. '
                      'В версии 1.22.2 из App Store для Apple TV этого ядра нет.')
    elif not path or path.upper() == 'DETECT':
        reason = 'В записи игры не указан путь к ядру. Проверьте выбор ядра в RetroArch.'
    else:
        reason = 'Ядро указано в плейлисте. Наличие ядра на Apple TV не проверено.'
    return {'core_name': name, 'core_path': path, 'requires_ecwolf': ecwolf,
            'compatibility': status, 'compatibility_reason': reason}
