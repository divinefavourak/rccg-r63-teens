"""
The poster design of the "I'm coming" card: the look of a church programme
flier. A glowing background, the event's theme in gold at the top, the teen's
photo in a dark square frame, a ribbon over one big word ("I WILL BE /
ATTENDING"), and a bar with the date, the venue and the time.

Everything on it comes from the event, so each programme gets its own poster
without anyone designing one: the theme (`Event.theme`, the title when there
is none), the flier (blurred into the background when there is one), the
dates, the venue.

`coming_card.render` draws this when the design is `poster`; the plainer
colour-block card is still there as `classic`. The fonts are Oswald and
Pirata One, both under the SIL Open Font License (`assets/OFL-*.txt`).
"""
import io
import math
import random
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

_ASSETS = Path(__file__).resolve().parent / 'assets'
_DISPLAY = _ASSETS / 'oswald-700.woff2'      # The big condensed word.
_THEME = _ASSETS / 'pirata-one.woff2'        # The gold theme line.
_LOGO = _ASSETS / 'faith-tribe-logo.png'

WIDTH = 1080
_MARGIN = 60

_WHITE = (255, 255, 255)
_GOLD = (255, 204, 51)
_GOLD_DEEP = (255, 150, 20)
_FRAME = (52, 12, 8)


@dataclass(frozen=True)
class Palette:
    """The light of one colour choice: the glow, the dark around it, the ribbon."""
    core: tuple
    mid: tuple
    dark: tuple
    ribbon: tuple
    ribbon_deep: tuple
    bar: tuple


# Keyed like `coming_card.THEMES`, so the colour a teen picks still means something.
PALETTES = {
    'red': Palette((255, 190, 150), (200, 30, 24), (24, 2, 2),
                   (232, 170, 30), (150, 96, 8), (52, 6, 6)),
    'amber': Palette((255, 214, 110), (226, 96, 12), (22, 6, 2),
                     (214, 38, 22), (130, 16, 10), (48, 10, 6)),
    'green': Palette((222, 255, 150), (20, 150, 92), (2, 18, 12),
                     (214, 38, 22), (130, 16, 10), (6, 36, 24)),
    'violet': Palette((236, 214, 255), (120, 64, 214), (12, 6, 28),
                      (232, 60, 120), (140, 20, 70), (30, 14, 56)),
    'pink': Palette((255, 214, 228), (210, 44, 116), (28, 4, 14),
                    (120, 40, 200), (70, 16, 130), (54, 8, 28)),
    'sky': Palette((220, 240, 255), (30, 112, 214), (4, 12, 30),
                   (214, 38, 22), (130, 16, 10), (8, 24, 56)),
}


@dataclass(frozen=True)
class Layout:
    height: int
    top_y: int          # The middle of the top row: brand, theme, tag.
    frame: int          # The photo's side, inside the frame.
    frame_y: int        # The top of the photo.
    ribbon_h: int
    word_max: int       # The largest size for the big word.
    bar_h: int
    bar_y: int          # The top of the date, venue and time bar.
    foot_y: int


LAYOUTS = {
    # 9:16. WhatsApp and Instagram draw over about the top and bottom 200px.
    'story': Layout(height=1920, top_y=270, frame=600, frame_y=430,
                    ribbon_h=118, word_max=250, bar_h=220, bar_y=1440, foot_y=1700),
    # 4:5 for the feed: every pixel is seen, so everything moves to the edges.
    'post': Layout(height=1350, top_y=124, frame=440, frame_y=236,
                   ribbon_h=96, word_max=200, bar_h=190, bar_y=1094, foot_y=1318),
}

# The ribbon and the big word, by the phrase a teen picks.
WORDS = {
    'attending': ('I WILL BE', 'ATTENDING'),
    'coming': ('I AM', 'COMING'),
    'there': ('I WILL BE', 'THERE'),
}


@lru_cache(maxsize=48)
def _font(path, size, weight=None):
    font = ImageFont.truetype(str(path), size)
    if weight is not None:
        try:
            font.set_variation_by_axes([weight])
        except OSError:
            pass
    return font


def _inter(size, weight):
    from .coming_card import _FONT
    return _font(_FONT, size, weight)


def _fit(path, text, max_width, largest, smallest, weight=None):
    size = largest
    while size > smallest and _font(path, size, weight).getlength(text) > max_width:
        size -= 2
    return _font(path, size, weight)


def _mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


# ── The background ───────────────────────────────────────────────────────────

def _glow(size, centre, palette, seed):
    """
    The light: a dark sheet with a fire behind the photo, rays from it, and a
    few sparks. Drawn at a quarter of the size and scaled up, because a blur
    as wide as this costs sixteen times as much at full size.
    """
    w, h = size[0] // 4, size[1] // 4
    cx, cy = centre[0] // 4, centre[1] // 4
    base = Image.new('RGB', (w, h), palette.dark)
    draw = ImageDraw.Draw(base)
    reach = int(max(w, h) * 0.9)
    for step in range(80, 0, -1):
        t = step / 80
        r = int(reach * t)
        if t < 0.12:
            colour = palette.core
        elif t < 0.4:
            colour = _mix(palette.core, palette.mid, (t - 0.12) / 0.28)
        elif t < 0.78:
            colour = _mix(palette.mid, palette.dark, (t - 0.4) / 0.38)
        else:
            colour = palette.dark
        draw.ellipse((cx - int(r * 0.85), cy - int(r * 1.05), cx + int(r * 0.85),
                      cy + int(r * 1.05)), fill=colour)
    base = base.filter(ImageFilter.GaussianBlur(10))

    rays = Image.new('L', (w, h), 0)
    ray_draw = ImageDraw.Draw(rays)
    rng = random.Random(seed)
    for _ in range(26):
        angle = rng.uniform(0, 2 * math.pi)
        spread = rng.uniform(0.03, 0.08)
        length = reach * rng.uniform(0.7, 1.2)
        points = [(cx, cy)]
        for edge in (angle - spread, angle + spread):
            points.append((cx + math.cos(edge) * length, cy + math.sin(edge) * length))
        ray_draw.polygon(points, fill=rng.randint(40, 90))
    rays = rays.filter(ImageFilter.GaussianBlur(3))
    # Brightest near the light, fading out towards the edges.
    fade = Image.new('L', (w, h), 0)
    ImageDraw.Draw(fade).ellipse((cx - reach // 2, cy - reach // 2, cx + reach // 2, cy + reach // 2),
                                 fill=255)
    fade = fade.filter(ImageFilter.GaussianBlur(reach // 5))
    rays = Image.composite(rays, Image.new('L', (w, h), 0), fade)
    base = Image.composite(Image.new('RGB', (w, h), palette.core), base, rays)

    image = base.resize(size, Image.BICUBIC)
    sparks = ImageDraw.Draw(image, 'RGBA')
    for _ in range(70):
        x = rng.uniform(0, size[0])
        y = rng.uniform(size[1] * 0.08, size[1] * 0.9)
        r = rng.uniform(1.5, 4.5)
        sparks.ellipse((x - r, y - r, x + r, y + r),
                       fill=(*palette.core, rng.randint(80, 200)))
    return image


def _background(size, centre, palette, flier, seed):
    glow = _glow(size, centre, palette, seed)
    if flier is None:
        return glow
    # The event's own flier, blurred under the light, so each poster carries
    # its programme's colours without its words fighting the card's.
    behind = ImageOps.fit(flier.convert('RGB'), size, Image.LANCZOS)
    behind = behind.resize((size[0] // 6, size[1] // 6)).filter(
        ImageFilter.GaussianBlur(4)).resize(size, Image.BICUBIC)
    return Image.blend(behind, glow, 0.62)


def _vignette(card):
    w, h = card.size
    mask = Image.new('L', (w // 8, h // 8), 0)
    ImageDraw.Draw(mask).ellipse((-w // 40, -h // 60, w // 8 + w // 40, h // 8 + h // 60), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(14)).resize((w, h), Image.BICUBIC)
    dark = Image.new('RGB', (w, h), (0, 0, 0))
    return Image.composite(card, Image.blend(card, dark, 0.7), mask)


# ── Pieces ───────────────────────────────────────────────────────────────────

def _gradient_text(card, xy, text, font, top, bottom, anchor='mm', shadow=True):
    """Text filled with a gradient from `top` to `bottom`, with a soft shadow under it."""
    left, upper, right, lower = font.getbbox(text, anchor=anchor)
    pad = 30
    w, h = right - left + pad * 2, lower - upper + pad * 2
    mask = Image.new('L', (w, h), 0)
    ImageDraw.Draw(mask).text((pad - left, pad - upper), text, font=font, fill=255, anchor=anchor)
    origin = (int(xy[0] + left - pad), int(xy[1] + upper - pad))
    if shadow:
        blurred = mask.filter(ImageFilter.GaussianBlur(10))
        card.paste((0, 0, 0), (origin[0], origin[1] + 8), blurred.point(lambda v: v * 0.75))
    fill = Image.new('RGB', (1, 2))
    fill.putpixel((0, 0), top)
    fill.putpixel((0, 1), bottom)
    fill = fill.resize((w, h), Image.BILINEAR)
    card.paste(fill, origin, mask)


def _ribbon(card, centre, text, height, palette):
    """A banner with folded tails, tilted a little, the words in white on it."""
    font = _font(_DISPLAY, int(height * 0.7))
    text_w = font.getlength(text)
    body_w = int(text_w + height * 1.1)
    tail = int(height * 0.55)
    w, h = body_w + tail * 2 + 40, height + 60
    layer = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    x0, y0 = tail + 20, 20
    x1, y1 = x0 + body_w, y0 + height
    drop = int(height * 0.28)
    # The tails, behind the body and a little lower.
    for sx, direction in ((x0, -1), (x1, 1)):
        outer = sx + direction * (tail + 10)
        draw.polygon([(sx, y0 + drop), (outer, y0 + drop), (outer - direction * tail // 2,
                      (y0 + y1) // 2 + drop), (outer, y1 + drop), (sx, y1 + drop)],
                     fill=(*palette.ribbon_deep, 255))
    draw.rounded_rectangle((x0, y0, x1, y1), radius=height // 6, fill=(*palette.ribbon, 255),
                           outline=(*_GOLD, 255), width=5)
    draw.rectangle((x0 + 6, y0 + 6, x1 - 6, y0 + height // 3), fill=(255, 255, 255, 34))
    draw.text(((x0 + x1) // 2, (y0 + y1) // 2 + 2), text, font=font, fill=(255, 255, 255, 255),
              anchor='mm')
    layer = layer.rotate(4, resample=Image.BICUBIC, expand=True)
    shadow = layer.split()[3].filter(ImageFilter.GaussianBlur(12))
    x = centre[0] - layer.width // 2
    y = centre[1] - layer.height // 2
    card.paste((0, 0, 0), (x, y + 10), shadow.point(lambda v: v * 0.6))
    card.paste(layer, (x, y), layer)


def _frame(card, layout, photo, initial, name, palette):
    side = layout.frame
    border = max(24, side // 18)
    left = (WIDTH - side) // 2
    top = layout.frame_y
    draw = ImageDraw.Draw(card, 'RGBA')

    # Light spilling round the frame.
    halo = Image.new('L', (WIDTH, layout.height), 0)
    ImageDraw.Draw(halo).rectangle(
        (left - border - 20, top - border - 20, left + side + border + 20, top + side + border + 20),
        fill=150)
    halo = halo.filter(ImageFilter.GaussianBlur(40))
    card.paste(palette.core, (0, 0), halo)

    # A thin line set off to the side, as on a printed flier.
    offset = border + 26
    draw.rectangle((left - offset, top - border + 30, left + side - 40, top + side + border - 30),
                   outline=(255, 236, 200, 170), width=3)
    draw.rectangle((left - border, top - border, left + side + border, top + side + border),
                   fill=_FRAME)
    if photo is not None:
        card.paste(ImageOps.fit(photo.convert('RGB'), (side, side), Image.LANCZOS), (left, top))
    else:
        tile = Image.new('RGB', (1, 2))
        tile.putpixel((0, 0), palette.core)
        tile.putpixel((0, 1), palette.mid)
        card.paste(tile.resize((side, side), Image.BILINEAR), (left, top))
        draw.text((WIDTH // 2, top + side // 2 - side // 10), initial,
                  font=_font(_DISPLAY, int(side * 0.5)), fill=_FRAME, anchor='mm')
        if name:
            from .coming_card import _ellipsize
            label = _fit(_DISPLAY, name.upper(), side - 60, int(side * 0.13), 28)
            shown = _ellipsize(name.upper(), label, side - 60)
            draw.text((WIDTH // 2, top + side - side // 7), shown, font=label,
                      fill=_FRAME, anchor='mm')
    return top + side + border


def _top_row(card, layout, event, region):
    draw = ImageDraw.Draw(card, 'RGBA')
    y = layout.top_y
    third = (WIDTH - 2 * _MARGIN) // 3

    # Left: who it is from.
    logo_size = 74
    try:
        logo = Image.open(_LOGO).convert('RGBA').resize((logo_size, logo_size), Image.LANCZOS)
        disc = Image.new('L', (logo_size + 12, logo_size + 12), 0)
        ImageDraw.Draw(disc).ellipse((0, 0, logo_size + 11, logo_size + 11), fill=255)
        logo_top = max(24, y - 98)
        card.paste(_WHITE, (_MARGIN, logo_top), disc)
        card.paste(logo, (_MARGIN + 6, logo_top + 6), logo)
    except Exception:
        pass
    brand = _fit(_DISPLAY, 'FAITH TRIBE', third - 10, 40, 24)
    draw.text((_MARGIN, y + 8), 'FAITH TRIBE', font=brand, fill=_WHITE, anchor='lt')
    if region:
        small = _inter(22, 600)
        from .coming_card import _ellipsize
        draw.text((_MARGIN, y + 56), _ellipsize(region.upper(), small, third - 10),
                  font=small, fill=(255, 255, 255, 220), anchor='lt')

    # Middle: the theme, or the programme's name.
    theme = (getattr(event, 'theme', '') or '').strip()
    centre = WIDTH // 2
    if theme:
        draw.text((centre, y - 70), 'Theme:', font=_inter(30, 700), fill=_WHITE, anchor='mm')
        words = theme
    else:
        words = event.title
    from .coming_card import _clean
    words = _clean(words)
    font = _fit(_THEME, words, third + 70, 92, 44)
    if font.size <= 44 and font.getlength(words) > third + 70:
        from .coming_card import _ellipsize
        words = _ellipsize(words, font, third + 70)
    _gradient_text(card, (centre, y), words, font, _GOLD, _GOLD_DEEP)

    # Right: the programme and its year, the way it is spoken of.
    start, _ = _local(event)
    tag = f"{_clean(event.title).upper()} '{start:%y}"
    lines = _wrap_upper(tag, third - 10, 40)
    ty = y - 30 * (len(lines) - 1)
    for line, font in lines:
        draw.text((WIDTH - _MARGIN, ty), line, font=font, fill=_WHITE, anchor='rm')
        ty += 60


def _wrap_upper(text, max_width, size):
    """
    `text` on one or two lines of display type, shrinking to fit by the width
    of both lines as drawn, and cut short with an ellipsis if even the
    smallest size is too wide.
    """
    from .coming_card import _ellipsize
    smallest = 22
    font = _font(_DISPLAY, size)
    if font.getlength(text) <= max_width:
        return [(text, font)]
    words = text.split()
    best = None
    for cut in range(1, len(words)):
        first, second = ' '.join(words[:cut]), ' '.join(words[cut:])
        widest = max(font.getlength(first), font.getlength(second))
        if best is None or widest < best[0]:
            best = (widest, first, second)
    if best is None:
        font = _fit(_DISPLAY, text, max_width, size, smallest)
        return [(_ellipsize(text, font, max_width), font)]
    _, first, second = best
    current = size
    while current > smallest and max(_font(_DISPLAY, current).getlength(first),
                                     _font(_DISPLAY, current).getlength(second)) > max_width:
        current -= 2
    font = _font(_DISPLAY, current)
    return [(_ellipsize(line, font, max_width), font) for line in (first, second)]


# ── What the bar says ────────────────────────────────────────────────────────

def _local(event):
    try:
        zone = ZoneInfo(event.timezone_name or 'Africa/Lagos')
    except Exception:
        zone = ZoneInfo('Africa/Lagos')
    start = event.start_datetime.astimezone(zone)
    end = event.end_datetime.astimezone(zone) if event.end_datetime else None
    return start, end


def _ordinal(n):
    suffix = 'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')
    return f'{n}{suffix}'


def date_lines(event):
    """['21st Dec.', '2026'], or ['21st – 23rd', 'Dec. 2026'] for more than a day."""
    start, end = _local(event)
    if end and end.date() != start.date():
        if (end.year, end.month) == (start.year, start.month):
            return [f'{_ordinal(start.day)} – {_ordinal(end.day)}', f'{start:%b}. {start.year}']
        if end.year == start.year:
            return [f'{_ordinal(start.day)} {start:%b} –', f'{_ordinal(end.day)} {end:%b} {end.year}']
        return [f'{_ordinal(start.day)} {start:%b} {start.year} –',
                f'{_ordinal(end.day)} {end:%b} {end.year}']
    return [f'{_ordinal(start.day)} {start:%b}.', f'{start.year}']


def time_lines(event):
    start, end = _local(event)
    hour = start.hour % 12 or 12
    time = f'{hour}:{start:%M}{"am" if start.hour < 12 else "pm"}'
    if end and end.date() != start.date():
        return ['From', time]
    return [time, 'prompt']


def venue_text(event):
    from .coming_card import _clean
    if event.is_virtual and not event.is_hybrid:
        return 'Online'
    parts = [event.venue, event.city if event.city and event.city not in (event.venue or '') else '']
    return _clean(', '.join(p for p in parts if p)) or 'To be announced'


def _bar(card, layout, event, palette):
    draw = ImageDraw.Draw(card, 'RGBA')
    top, bottom = layout.bar_y, layout.bar_y + layout.bar_h
    draw.rounded_rectangle((_MARGIN - 6, top - 6, WIDTH - _MARGIN + 6, bottom + 6), 22,
                           fill=(*_GOLD_DEEP, 120))
    draw.rounded_rectangle((_MARGIN, top, WIDTH - _MARGIN, bottom), 18,
                           fill=(*palette.bar, 236), outline=(*_GOLD, 255), width=3)

    inner = WIDTH - 2 * _MARGIN
    side = int(inner * 0.27)
    columns = [
        ('Date:', date_lines(event), _MARGIN + side // 2, side - 24, 2),
        ('Venue:', None, WIDTH // 2, inner - 2 * side - 24, 3),
        ('Time:', time_lines(event), WIDTH - _MARGIN - side // 2, side - 24, 2),
    ]
    from .coming_card import _wrap
    label_font = _inter(32, 700)
    for label, lines, cx, width, most in columns:
        value_size = 38 if lines is not None else 30
        value_font = _inter(value_size, 800 if lines is not None else 700)
        if lines is None:
            lines = _wrap(venue_text(event), value_font, width, most)
        line_h = value_size + 8
        block = 44 + line_h * len(lines)
        y = top + (layout.bar_h - block) // 2
        draw.text((cx, y), label, font=label_font, fill=_GOLD, anchor='mt')
        y += 44
        for line in lines:
            font = value_font
            if font.getlength(line) > width:
                font = _inter(max(22, int(value_size * width / font.getlength(line))),
                              800 if label != 'Venue:' else 700)
            draw.text((cx, y), line, font=font, fill=_WHITE, anchor='mt')
            y += line_h
    for x in (_MARGIN + side, WIDTH - _MARGIN - side):
        draw.line((x, top + 26, x, bottom - 26), fill=(*_GOLD, 110), width=2)


# ── The poster ───────────────────────────────────────────────────────────────

def render(registration, *, phrase, theme, shape, photo, link, flier):
    """The poster for `registration`, as a PIL image (`coming_card.render` saves it)."""
    from .coming_card import first_name

    event = registration.event
    layout = LAYOUTS.get(shape, LAYOUTS['story'])
    palette = PALETTES.get(theme, PALETTES['amber'])
    ribbon_text, word = WORDS.get(phrase, WORDS['attending'])
    size = (WIDTH, layout.height)

    centre = (WIDTH // 2, layout.frame_y + layout.frame // 2)
    card = _background(size, centre, palette, flier, seed=str(event.pk))
    card = _vignette(card)

    region = event.scope_node.name if getattr(event, 'scope_node_id', None) else ''
    _top_row(card, layout, event, region)

    name = first_name(registration)
    frame_bottom = _frame(card, layout, photo, (name[:1] or '?').upper(), name, palette)

    ribbon_y = frame_bottom + layout.ribbon_h // 2 + 18
    word_top = ribbon_y + layout.ribbon_h // 2 + 6
    room = layout.bar_y - 24 - word_top
    word_font = _fit(_DISPLAY, word, WIDTH - 2 * _MARGIN - 20, min(layout.word_max, int(room * 1.25)), 80)
    _gradient_text(card, (WIDTH // 2, word_top + room // 2), word, word_font, _GOLD, (255, 170, 0))
    _ribbon(card, (WIDTH // 2, ribbon_y), ribbon_text, layout.ribbon_h, palette)

    _bar(card, layout, event, palette)

    if link:
        shown = link.split('://', 1)[-1].rstrip('/')
        if shown.startswith('www.'):
            shown = shown[4:]
        from .coming_card import _ellipsize
        foot = _inter(28, 600)
        ImageDraw.Draw(card).text(
            (WIDTH // 2, layout.foot_y), _ellipsize(shown, foot, WIDTH - 2 * _MARGIN),
            font=foot, fill=_WHITE, anchor='mm')
    return card


def jpeg(image, quality):
    out = io.BytesIO()
    image.save(out, 'JPEG', quality=quality, optimize=True, progressive=True)
    return out.getvalue()
