"""Read-only integrity checks. A size match is never advertised as a hash match."""
import hashlib
import time

# Avoid reading multi-GB disc images back during every automatic pass.
AUTO_LIMIT = 8 * 1024**2
RECHECK = 3600


def fingerprint(path):
    stat = path.stat()
    return [stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino]


def hash_local(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def targets(server, games, sources, path):
    if path == '':
        return set(sources)
    game = next((g for g in games if g['path'] == path and g['selected']), None)
    if not game:
        raise ValueError('Выберите игру для синхронизации, затем повторите проверку')
    db = server.SYSTEMS[game['system']][0]
    return ({path, *game['dependencies'], *game['artwork'], 'playlists/' + db + '.lpl'} & sources.keys())


def hold_conflicting_sets(games, results):
    """Prevent mixing a device revision with new parts of a different revision."""
    hold, needed = set(), set()
    for game in games:
        if not game['selected']:
            continue
        parts = {game['path'], *game['dependencies']}
        unsafe = any(results.get(p, {}).get('state') in ('conflict', 'blocked') for p in parts)
        (hold if unsafe else needed).update(parts.union(game['artwork']))
    for path in hold - needed:
        if results.get(path, {}).get('state') == 'missing':
            results[path]['state'] = 'held'


class Checks:
    """Cache per-device evidence separately from selection and backup data."""

    def __init__(self, server):
        self.server = server
        self.path = server.STATE / 'integrity.json'
        previous = server.read_json(self.path, {})
        self.previous = previous.get('files', {}) if previous.get('target') == server.TARGET else {}
        self.records = {}
        self.fresh = set()

    def record(self, rel, stamp, match):
        self.records[rel] = dict(local=stamp, match=match, time=time.time(), checked=self.server.now())
        self.fresh.add(rel)
        return self.result(rel)

    def confirm(self, rel, local, dav):
        """Only reuse hashes read or published on this pass, never the disk cache."""
        if rel in self.fresh and self.records[rel]['local'] == fingerprint(local):
            return self.result(rel)
        return self.compare(rel, local, dav, force=True)

    def result(self, rel):
        item = self.records[rel]
        return dict(state='present' if item['match'] else 'conflict',
                    verification='sha256', verified_at=item['checked'])

    def compare(self, rel, local, dav, force=False):
        stamp = fingerprint(local)
        old = self.previous.get(rel)
        if not force:
            unchanged = old and old['local'] == stamp
            if unchanged and old.get('match') and 0 <= time.time() - old['time'] < RECHECK:
                self.records[rel] = old
                return self.result(rel)
            # Large discs and artwork are verified on request or on local change.
            # A known conflict must never become "present" on size alone.
            if stamp[0] > AUTO_LIMIT or rel.startswith('thumbnails/'):
                if unchanged and old.get('match'):
                    self.records[rel] = old
                    return self.result(rel)
                if old is None or (unchanged and 'match' not in old):
                    self.records[rel] = {'local': stamp}
                    return dict(state='present', verification='size')
        actual, size = dav.remote_hash(rel)
        match = size == stamp[0] and actual == hash_local(local)
        if stamp != fingerprint(local):
            raise RuntimeError('Файл на NAS изменился во время проверки: ' + rel)
        return self.record(rel, stamp, match)

    def save(self):
        # A temporary deselection or disconnect must not turn a known mismatch
        # into a size-only success when that game is selected again.
        for path, old in self.previous.items():
            if old.get('match') is False:
                self.records.setdefault(path, old)
        if self.records != self.previous:
            self.server.atomic_json(self.path, {'target': self.server.TARGET, 'files': self.records})
