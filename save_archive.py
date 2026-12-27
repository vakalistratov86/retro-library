"""Portable versions for per-game saves. Never import remote acknowledgements."""
import re
from pathlib import PurePosixPath

import save_sync as saves


def objects(index):
    for slots in index['games'].values():
        for row in slots.values():
            for record in [row.get('local'), row.get('remote'), *row['history']]:
                if record:
                    yield record['sha256']


def members(s):
    file = s.STATE / 'save-v2/index.json'
    if file.exists():
        yield file, 'state/save-v2/index.json'
        for key in sorted(set(objects(saves.ledger(s)))):
            p = saves.object_path(s, key)
            if s.digest(p) != key:
                raise ValueError('Не прошла проверка сохранения в истории')
            yield p, 'state/save-v2/objects/' + key


def merge(s, src, dest, files, plan):
    """Preserve live local slots. Imported versions do not authorize TV writes."""
    if not isinstance(src, dict) or not isinstance(src.get('games'), dict):
        raise ValueError('Повреждён индекс сохранений')
    dest.setdefault('games', {})
    dest['migrated'] = True
    for path, slots in src['games'].items():
        s.safe_path(s.ROOT, path)
        if not path.startswith('downloads/') or not isinstance(slots, dict):
            raise ValueError('Некорректная запись игры')
        target = dest['games'].setdefault(path, {})
        for slot, data in slots.items():
            s.safe_path(s.STATE, slot)
            root = slot.partition('/')[0]
            match = root in saves.EXT and saves.EXT[root].fullmatch(PurePosixPath(slot).name)
            if (not match or saves.norm(match[1]) != saves.norm(PurePosixPath(path).stem)
                    or not isinstance(data, dict) or not saves.HEX.fullmatch(data.get('binding', ''))):
                raise ValueError('Сохранение не соответствует игре')
            if slot in target and target[slot]['binding'] != data['binding']:
                raise ValueError('Разные версии игры для одного файла сохранения: ' + slot)
            for record in [data.get('local'), data.get('remote'), *data.get('history', [])]:
                if record is None:
                    continue
                key = record.get('sha256', '')
                info = files.get('state/save-v2/objects/' + key, {})
                if (not saves.HEX.fullmatch(key) or info.get('sha256') != key
                        or not 0 < info['size'] <= saves.LIMIT or not isinstance(record.get('time'), str)
                        or not re.fullmatch(r'[\d:TZ.+-]{10,40}', record['time'])):
                    raise ValueError('Отсутствует или повреждена версия сохранения')
                entry = dict(sha256=key, size=info['size'], time=record['time'], source='capture')
                if slot not in target:
                    target[slot] = dict(path=slot, binding=data['binding'], local=None,
                                        kind='state' if root == 'states' else 'save', remote=None,
                                        base=None, status='local', message='', hold=True, history=[])
                if not target[slot].get('local'):
                    target[slot].update(local=entry, hold=True)
                elif key != target[slot]['local']['sha256']:
                    saves.remember(target[slot], entry)
            plan['save_slots'] += 1
    return dest
