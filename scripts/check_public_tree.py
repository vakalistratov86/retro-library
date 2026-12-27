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
    'docs/screenshots/home-en.jpg': 'ac81342a3127d7ecf29701dd183998fc09ecca91560925c853783bbeca6365ad',
    'docs/screenshots/settings-en.jpg': '8dab085951df5f4302eb19e7ab8fd5da2a1e6b5304654759ef2ade29796406ac',
    'docs/screenshots/home-ru.jpg': 'f9542ce8ce13006255e34f7a91a742b8352f40d991d46a8db9c1b6565a372353',
    'docs/screenshots/settings-ru.jpg': 'bd78027ee5266db4ab98154be34b2f4f859d5f5d9615dba5b30bbeefa6d8cb9c',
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
