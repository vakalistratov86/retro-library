"""Validate exact tags before granting a container a release identity."""
import os
from pathlib import Path
import re


def validate(version, tag, prerelease):
    num = r'(?:0|[1-9]\d*)'
    if not re.fullmatch(rf'{num}\.{num}\.{num}(?:-rc\.[1-9]\d*)?', version, re.ASCII):
        raise ValueError('Expected X.Y.Z or X.Y.Z-rc.N in VERSION.txt')
    if tag != 'v' + version:
        raise ValueError('Release tag does not match VERSION.txt')
    if prerelease != ('-rc.' in version):
        raise ValueError('RC tags must be prereleases and stable tags must be final releases')


if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    version = (root / 'VERSION.txt').read_text('ascii').strip()
    tag = os.getenv('RELEASE_TAG', 'v' + version)
    kind = os.getenv('IS_PRERELEASE', str('-rc.' in version).lower())
    if kind not in ('true', 'false'):
        raise ValueError('Invalid prerelease flag')
    validate(version, tag, kind == 'true')
    if f'    image: retro-library:{version}' not in (root / 'compose.yaml').read_text('utf-8').splitlines():
        raise ValueError('Compose image version does not match VERSION.txt')
    print(version)
