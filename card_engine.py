"""Portable XMB card reader v1. The input packages contain data only.

MIT, copyright (c) 2026 vakalistratov86. Keep this file self-contained so
a client can use a reviewed copy without installing or running a theme.
"""
import hashlib
import io
import json
import math
import re

from PIL import Image, ImageDraw, ImageFont

KINDS = ('Named_Boxarts', 'Named_Snaps', 'Named_Titles')
DEFAULT_LAYOUT = {
    'overview': [500, 399, 932, 834], 'title': [273, 939, 414, 294],
    'game': [727, 939, 414, 294], 'single': [500, 939, 450, 294],
    'small': [500, 244, 560, 482], 'side': [138, 792, 240, 178],
    'cover': [862, 792, 240, 178], 'focus': [500, 781, 728, 552],
}


def check(condition, message='Invalid card description'):
    if not condition:
        raise ValueError(message)


def contents(archive):
    names = archive.namelist()
    check(len(names) <= 1024 and len(names) == len(set(names))
          and sum(entry.file_size for entry in archive.infolist()) <= 32 * 1024**2,
          'Duplicate entries or oversized archive')
    return set(names)


def document(archive, name):
    check(name in archive.namelist() and archive.getinfo(name).file_size <= 65536)
    data = json.loads(archive.read(name))
    check(isinstance(data, dict))
    return data


def png(archive, name, size=None, mode=None):
    check(name in archive.NameToInfo, 'Missing ' + name)
    with Image.open(io.BytesIO(archive.read(name)), formats=['PNG']) as src:
        check(src.width <= 2048 and src.height <= 2048 and not src.is_animated
              and (size is None or size == src.size) and (mode is None or src.mode == mode),
              'Invalid image: ' + name)
        return src.convert(mode or 'RGBA')


def fit_window(canvas, window, rule, ratio):
    """Adapt a recessed patch relative to the single box in labels.json."""
    x, y, w, h = window
    if rule == 'stretch-width' and .60 <= ratio <= .74:
        width = min(w + 52, round(h * ratio))
        left = min(x + w//2 + 12 - width//2, x + w + 32 - width)
        frame = canvas.crop((x-16, y-38, x+w+16, y+h+60))
        if left > x or left + width < x + w:
            fill = canvas.crop((x-29, y-38, x-17, y+h+60))
            canvas.paste(fill.resize(frame.size), (x-16, y-38))
        canvas.paste(frame.resize((width+32, frame.height), Image.Resampling.LANCZOS),
                     (left-16, y-38))
        return left, y, width, h
    if rule == 'extend-top' and .45 <= ratio <= .855:
        frame = canvas.crop((x-20, y-18, x+w+20, y+h+45))
        canvas.paste(frame.resize((frame.width, frame.height+14), Image.Resampling.LANCZOS),
                     (x-20, y-32))
        return x, y-14, w, h+14
    return window


def read_frame(path):
    if not path or not path.is_file():
        return None
    with Image.open(path) as src:
        check(src.width * src.height <= 16000000, 'Artwork exceeds 16 megapixels')
        src.thumbnail((900, 650), Image.Resampling.LANCZOS)
        return src.convert('RGBA')


def carousel(shell, frames, style, layout, page):
    """Compose the upright frames separately from the decorated media."""
    accent, edge = style['accent'], style['edge']
    screen, title, cover = frames
    if screen is None and title is None:
        return shell
    canvas = Image.new('RGBA', (1000, 1152))
    draw = ImageDraw.Draw(canvas)

    def paste(image, box):
        cx, cy, width, height = box
        scale = min(width / image.width, height / image.height)
        size = (max(1, round(image.width*scale)), max(1, round(image.height*scale)))
        method = Image.Resampling.NEAREST if scale >= 1.65 else Image.Resampling.LANCZOS
        img = image.resize(size, method)
        canvas.alpha_composite(img, (cx - size[0]//2, cy - size[1]//2))

    def tile(image, box, focused):
        if image is None:
            return
        cx, cy, w, h = box
        x, y = cx-w//2, cy-h//2
        draw.rounded_rectangle((x-8, y-8, x+w+8, y+h+8), style['radius'], fill=edge,
                               outline=accent if focused else '#faf0df', width=6 if focused else 4)
        draw.rectangle((x, y, x+w, y+h), fill='#090b17')
        paste(image, box)

    if page == 0:
        paste(shell, layout['overview'])
        if title is not None and screen is not None:
            tile(title, layout['title'], False)
            tile(screen, layout['game'], True)
        else:
            tile(screen or title, layout['single'], True)
    else:
        paste(shell, layout['small'])
        center, side = (screen, title) if page == 1 else (title, screen)
        tile(side, layout['side'], False)
        tile(cover, layout['cover'], False)
        tile(center or side, layout['focus'], True)
    for j in range(3):
        cx = 500 + (j-1)*47
        width = 16 if j == page else 9
        draw.rounded_rectangle((cx-width, 1112, cx+width, 1130), 9,
                               fill=accent if j == page else '#fff1de', outline=edge, width=3)
    return canvas


class CardEngine:
    """Open one verified pack and its optional v1 companion. No extraction or imports."""

    def __init__(self, pack, recipe=None):
        self.pack, self.recipe = pack, recipe
        self.labels, self.layers = {}, {}
        self.style = dict(accent='#ffffff', edge='#182333', radius=17, shadows=True)
        self.layout = DEFAULT_LAYOUT
        if pack is not None:
            contents(pack)
            self.labels = document(pack, 'labels.json')
            check(1 <= len(self.labels) <= 32)
        self.systems = set(self.labels)
        self.rules = {db: {'fit': 'contain'} for db in self.systems}
        expected = {'cards.json'}
        if recipe is not None:
            names = contents(recipe)
            data = document(recipe, 'cards.json')
            check(set(data) == {'schema', 'pack', 'style', 'layout', 'systems'}
                  and type(data['schema']) is int and data['schema'] == 1)
            pack.fp.seek(0)
            check(data['pack'] == hashlib.file_digest(pack.fp, 'sha256').hexdigest(),
                  'Cards do not match this theme ZIP')
            style, layout = data['style'], data['layout']
            check(isinstance(style, dict) and style.keys() == self.style.keys()
                  and type(style['radius']) is int and 0 <= style['radius'] <= 64
                  and type(style['shadows']) is bool
                  and all(isinstance(style[k], str) and re.fullmatch('#[0-9a-fA-F]{6}', style[k])
                          for k in ('accent', 'edge')))
            check(isinstance(layout, dict) and layout.keys() == DEFAULT_LAYOUT.keys())
            for box in layout.values():
                check(isinstance(box, list) and len(box) == 4
                      and all(type(n) is int and 0 < n <= 1152 for n in box))
            self.rules, self.style, self.layout = data['systems'], style, layout
            check(isinstance(self.rules, dict) and self.rules.keys() == self.systems)

        for db, window in self.labels.items():
            check(isinstance(db, str) and 1 <= len(db) <= 128 and db.isprintable()
                  and not db.startswith('.') and not re.search(r'[\\/:]', db))
            shell = png(pack, f'shells/{db}.png')
            check(isinstance(window, list) and len(window) == 4 and all(type(n) is int for n in window))
            x, y, w, h = window
            check(min(x, y) >= 0 and min(w, h) >= 64 and x+w <= shell.width and y+h <= shell.height)
            rule = self.rules[db]
            check(isinstance(rule, dict) and set(rule) in ({'fit'}, {'fit', 'inverse'})
                  and rule['fit'] in ('contain', 'stretch-width', 'extend-top'))
            if rule['fit'] == 'extend-top':
                check(y >= 32 and 128 <= w <= 640 and h <= 960)
                for gap in range(64, w - round((h+14)*.45) + 1):
                    name = f'strips/{db}/{gap}.png'
                    expected.add(name)
                    png(recipe, name, (gap, h+14), 'RGBA')
            if 'inverse' in rule:
                coeffs = rule['inverse']
                check(isinstance(coeffs, list) and len(coeffs) == 8
                      and all(type(v) in (float, int) and abs(v) <= 10000 and math.isfinite(v)
                              for v in coeffs))
                plate, mask = f'body/{db}.png', f'mask/{db}.png'
                expected.update((plate, mask))
                self.layers[db] = (png(recipe, plate, shell.size, 'RGBA'),
                                   png(recipe, mask, shell.size, 'L'), coeffs)
        if recipe is not None:
            check(names == expected, 'Unexpected card archive contents')

    def thumbnail(self, db, title, path):
        canvas = png(self.pack, f'shells/{db}.png')
        window = self.labels[db]
        if path:
            with Image.open(path) as src:
                check(src.width * src.height <= 16000000, 'Artwork exceeds 16 megapixels')
                x, y, w, h = fit_window(canvas, window, self.rules[db]['fit'], src.width/src.height)
                k = min(w / src.width, h / src.height)
                cover = src.convert('RGBA').resize((max(1, round(src.width*k)), max(1, round(src.height*k))),
                                                   Image.Resampling.LANCZOS)
            gap = w - cover.width
            if gap >= 64 and cover.height == h and h != window[3]:
                label = Image.new('RGBA', (w, h), '#161c31')
                label.paste(png(self.recipe, f'strips/{db}/{gap}.png'), (0, 0))
                label.alpha_composite(cover, (gap, 0))
            else:
                x += gap//2
                y += (h - cover.height)//2
                w, h = cover.size
                label = Image.new('RGBA', (w, h), '#141325')
                label.alpha_composite(cover)
        else:
            x, y, w, h = window
            label = Image.new('RGBA', (w, h), '#141325')
            draw = ImageDraw.Draw(label)
            font = self.pack.read('font.ttf')
            for size in range(min(45, h//2), 9, -1):
                face = ImageFont.truetype(io.BytesIO(font), size)
                if draw.textlength(title, font=face) <= w - 14:
                    break
            draw.text((w//2, h//2), title, fill='#fff4dd', font=face, anchor='mm')
        mask = Image.new('L', (w, h))
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w-1, h-1), radius=7, fill=255)
        canvas.paste(label, (x, y), mask)
        if db not in self.layers:
            return canvas
        body, mask, inverse = self.layers[db]
        result = body.copy()
        front = canvas.transform(body.size, Image.Transform.PERSPECTIVE, inverse, Image.Resampling.BICUBIC)
        result.paste(front, (0, 0), mask)
        return result

    def render(self, db, title, paths):
        source = next((paths[k] for k in (KINDS[0], KINDS[2], KINDS[1])
                       if paths.get(k) and paths[k].is_file()), None)
        shell = self.thumbnail(db, title, source) if db in self.systems else read_frame(source)
        if shell is None:
            return
        frames = [read_frame(paths.get(k)) for k in (KINDS[1], KINDS[2], KINDS[0])]
        for page, kind in enumerate(KINDS):
            output = io.BytesIO()
            carousel(shell, frames, self.style, self.layout, page).save(output, 'PNG', compress_level=2)
            yield kind, output.getvalue()
