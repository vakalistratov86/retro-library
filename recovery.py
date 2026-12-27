"""Single-writer recovery measurements. Readers never wait on WebDAV or disk I/O."""
import time


class Recovery:
    def __init__(self, games, results):
        self.results = results
        self.required = {}
        self.owner = {}
        for game in games:
            if not game['selected']:
                continue
            path = game['path']
            self.required[path] = {path, *game['dependencies']}
            for rel in (*self.required[path], *game['artwork']):
                self.owner.setdefault(rel, path)
            self.owner[path] = path
        self.rates = {}
        self.overhead = 0
        self.completed = 0
        self.current = None
        self.update_counts()
        self.previous_end = time.monotonic()

    def update_counts(self):
        queue = dict(downloads=0, thumbnails=0, system=0, playlists=0)
        present = set()
        remaining = conflicts = 0
        for path, item in self.results.items():
            if item['state'] == 'present':
                present.add(path)
            elif item['state'] in ('conflict', 'blocked', 'held'):
                conflicts += 1
            elif item['state'] in ('missing', 'update'):
                group = path.partition('/')[0]
                if group in ('saves', 'states'):
                    group = 'saves'
                queue[group] = queue.get(group, 0) + 1
                remaining += item['size']
        self.remaining = remaining
        self.counts = {
            'games': sum(paths <= present for paths in self.required.values()),
            'games_total': len(self.required), 'files': len(present),
            'files_total': len(self.results), 'conflicts': conflicts, 'queue': queue,
        }

    def start(self, path):
        self.last = time.monotonic()
        self.stage_seconds = 0
        self.current = {'path': path, 'game': self.owner.get(path),
                        'size': self.results[path]['size'], 'stage': 'prepare',
                        'done': 0, 'speed': None, 'eta': None, 'queue_eta': self.estimate()}

    def estimate(self, stage=None, done=0, speed=None):
        # A file travels in both directions. Use the first measured direction
        # for both until a separate read-back rate becomes available.
        send = self.rates.get('send')
        verify = self.rates.get('verify')
        if speed and (not send or self.current['size'] >= 256 * 1024):
            if stage == 'send':
                send = speed
            else:
                verify = speed
        if not (send or verify):
            return None
        upload = readback = self.remaining
        if stage == 'send':
            upload -= done
        elif stage == 'verify':
            upload -= self.current['size']
            readback -= done
        seconds = max(0, upload) / (send or verify) + max(0, readback) / (verify or send)
        if self.completed:
            seconds += self.overhead / self.completed * sum(self.counts['queue'].values())
        return seconds

    def measure(self, stage, done):
        now = time.monotonic()
        if stage != self.current['stage']:
            self.stage_start = self.sample_time = now
            self.sample_bytes = 0
            self.speed = None
        elapsed = now - self.sample_time
        size = self.current['size']
        if elapsed >= 0.4 or (done and done >= size):
            if elapsed > 0 and done > self.sample_bytes:
                rate = (done - self.sample_bytes) / elapsed
                self.speed = rate if not self.speed else 0.6 * self.speed + 0.4 * rate
            self.sample_bytes, self.sample_time = done, now
        if done and done == size:
            # Small files are dominated by per-request latency.
            if size >= 256 * 1024 and now > self.stage_start:
                self.stage_seconds += now - self.stage_start
                self.rates[stage] = size / (now - self.stage_start)
        left = max(0, size - done)
        eta = left / self.speed if self.speed else None
        queue_eta = self.estimate(stage, done, self.speed)
        self.last = now
        self.current = dict(self.current, stage=stage, done=done, speed=self.speed,
                            eta=eta, queue_eta=queue_eta)

    def finish(self):
        now = time.monotonic()
        self.overhead += max(0, now - self.previous_end - self.stage_seconds)
        self.previous_end = now
        self.completed += 1
        self.current = None
        self.update_counts()

    def snapshot(self, phase):
        current = self.current
        if current:
            stalled = time.monotonic() - self.last > 5
            if stalled or phase != 'syncing':
                current = dict(current, stalled=stalled, speed=None, eta=None, queue_eta=None)
        return dict(self.counts, current=current)
