"""Fail CI when tracked files contain forbidden runtime artifacts or obvious secrets."""
from pathlib import Path
import hashlib
import re
import subprocess

root = Path(__file__).resolve().parents[1]
files = subprocess.check_output(['git', 'ls-files', '-z'], cwd=root).decode().split('\0')
forbidden_suffixes = {'.nes', '.bin', '.iso', '.chd', '.cue', '.rom', '.bios', '.srm', '.dosz', '.tar', '.zip', '.7z', '.rar', '.cache', '.png', '.jpg', '.jpeg'}
forbidden_dirs = {'data', 'library', 'payload', 'state', 'backups', 'metadata-cache', '__pycache__'}
# Allow only reviewed UI templates and screenshots of the sample catalog. Keep arbitrary
# archives, game artwork and device exports out of the public tree.
web_assets = {
    'docs/screenshots/home-en.jpg': 'aeeb02861b19a0d1f61817cb9609fe87f5ad7664bb6b1de5ea445ffbcca150d1',
    'docs/screenshots/home-ru.jpg': 'c45df7005b4bfd7704489aaf4545a7ccf12fa99ae42f6bbb1b7aa3f2268641b6',
    'docs/screenshots/sync-en.jpg': '996378e2ab987825a70da93658b9987c349c2410a1faf8e06e0267b42341765d',
    'docs/screenshots/sync-ru.jpg': '4698911a591a6b630f0dda0e555cf70115d4b2112ff99f07709802ce540fd834',
    'docs/screenshots/saves-en.jpg': '5176687ebc5ef35b50cc1f39e141b1130b650949bbf841312c4c71271d502e3c',
    'docs/screenshots/saves-ru.jpg': '2e771363affbe4b373f9058f5e70e567fd630b4896dd3221392b2a3da7d1ae7f',
    'docs/screenshots/library-en.jpg': 'd4b6704aa55b23ded86f968129e806030c5e38c97286850558d32edc2f41b646',
    'docs/screenshots/library-ru.jpg': '4e7cb1416a157277b3ed4675af26d24b4fafbb32d5796d3c7a1a6a9bfe1b6479',
    'docs/screenshots/game-en.jpg': 'c57f910a793b5b47e3814d6615015a83db21c0281e400446099c122586a2c943',
    'docs/screenshots/game-ru.jpg': 'c408553abd5886641dcd8945df3df3ca574f3b952dd32b8f29c5cdaf47b6348e',
    'docs/screenshots/settings-en.jpg': '09d93a3454a9e524ac9ab67b848948599fc0a27d8074b96fb0f7a062f863c9d0',
    'docs/screenshots/settings-ru.jpg': '4716c9e9172d2a349742d9b0b6329ff099347d33f8a31e7fd0e35ccfb22c9d73',
    'web-art/media.zip': '19215eb4e2971392cae17b085e979d20af7bb227fc21262bf27e1bd4385e9039',
    'web-art/layers.zip': '0f65fd2603f2add80c0e5c2d76baaf30a9c50bda6e222d8f6d2100b89c26b769',
    'web-art/scenes.zip': '4000157026fe7670a701d4fa7d8164b82f4c3d1ea19d1922712e6ddcf28c6f63',
}
problems = [key + ': missing UI asset' for key in web_assets if key not in files]
for rel in filter(None, files):
    path = root / rel
    if rel in web_assets:
        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != web_assets[rel]:
            problems.append(rel + ': unexpected UI asset contents')
        continue
    if path.suffix.lower() in forbidden_suffixes or forbidden_dirs.intersection(Path(rel).parts) or Path(rel).name == '.env':
        problems.append(rel + ': runtime/binary artifact')
        continue
    if path.stat().st_size > 1024 * 1024:
        problems.append(rel + ': unexpectedly large source file')
        continue
    if path.parent == root / 'fonts' and path.suffix == '.woff2' and path.read_bytes()[:4] == b'wOF2':
        continue
    text = path.read_text('utf-8')
    if re.search(r'(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----)', text):
        problems.append(rel + ': potential credential')
    if re.search(r'192\.168\.\d+\.\d+|C:[\\/]Users[\\/]', text):
        problems.append(rel + ': personal deployment address/path')
if problems:
    raise SystemExit('\n'.join(problems))
print(f'Public tree check passed: {len(list(filter(None, files)))} source files')
