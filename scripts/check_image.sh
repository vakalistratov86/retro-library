#!/usr/bin/env bash
# Start the actual image entrypoint with disposable data and loopback only.
set -euo pipefail
image=${1:?image reference required}
version=$(cat VERSION.txt)
cid=$(docker run --detach --network none --read-only --cap-drop ALL \
    --security-opt no-new-privileges --memory 512m --cpus 1 \
    --tmpfs /tmp:mode=1777,size=64m \
    --tmpfs /library:uid=1000,gid=1000,mode=0700 \
    --tmpfs /state:uid=1000,gid=1000,mode=0700 \
    -e APPLE_TV_HOST=127.0.0.1 -e METADATA_ENABLED=false \
    -e THEME_CATALOG_ONLINE=false "$image")
cleanup() {
    if [ "$?" -ne 0 ]; then docker logs "$cid" || true; fi
    docker rm --force "$cid" >/dev/null
}
trap cleanup EXIT
docker exec -i "$cid" python -B - "$version" <<'PY'
import json
import os
import sys
import time
from urllib.request import urlopen


def get(path):
    with urlopen('http://127.0.0.1:8080/' + path, timeout=5) as response:
        return response.read()


assert os.geteuid() == 1000
for attempt in range(60):
    try:
        health = json.loads(get('health'))
        break
    except OSError:
        if attempt == 59:
            raise
        time.sleep(0.25)
assert health == {'ok': True, 'version': sys.argv[1]}, health
state = json.loads(get('api/state'))
assert state['games'] == [] and state['target'] == '127.0.0.1'
assert state['web_art_version'] and not state['theme_id']
assert get('api/art/banner?system=menu').startswith(b'\x89PNG')
from library_v2 import _web_cards
assert len(_web_cards().systems) == 5
for asset in ('', 'app.js', 'library.js', 'verification.js', 'profiles.js',
              'style.css', 'platforms.css', 'profiles.css', 'gallery.js', 'gallery.css',
              'game2.js', 'game2.css', 'library2.css', 'manage2.js', 'manage2.css',
              'i18n.js', 'icons.js', 'Hybrid.svg', 'fonts/manrope-latin.woff2'):
    assert get(asset), asset
print('Isolated container passed:', health)
PY
