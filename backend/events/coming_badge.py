"""
The badge design of the "I'm coming" card: the teen's photo on a white ID
badge hanging from a lanyard, on a deep colour with gold sparkles, and beside
it a script line ("I'll be"), the big word in yellow ("ATTENDING") and the
event's name in white. Underneath, a few words to bring a friend, and the
date, the venue and the time.

Everything comes from the event and the registration: the full name on the badge,
their tribe under it (`events.tribes`), the event's title, theme,
dates and venue.

The fonts are those of the sample flier this follows:

* Montserrat (ExtraBold, Bold, Medium): the big words, the name, the date and
  the small print. SIL Open Font License, `assets/OFL-montserrat.txt`.
* Sacramento: the thin script line ("I'll be"). SIL Open Font License,
  `assets/OFL-sacramento.txt`.

Both may be shipped and embedded freely under the OFL, so they live in
`assets/`. A font the church buys under a commercial licence is not kept in
the repository: put its file in `assets/` under one of the names in
`_SCRIPT_CHOICES` or `_BOLD_CHOICES` on the server, and it is used in place of
the open one.
"""
import io
import random
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

_ASSETS = Path(__file__).resolve().parent / 'assets'
# The first file that exists is used. Licensed fonts first, by the names they
# would be given when the church has the right to use them; the open ones
# that ship with the app last.
_SCRIPT_CHOICES = (
    _ASSETS / 'licensed-script.otf',
    _ASSETS / 'licensed-script.ttf',
    _ASSETS / 'sacramento.woff2',              # OFL: assets/OFL-sacramento.txt
)
_BOLD_CHOICES = (
    _ASSETS / 'licensed-bold.ttf',             # Must be variable, or a heavy weight.
    _ASSETS / 'montserrat-var.woff2',          # OFL: assets/OFL-montserrat.txt
)


def _first(choices):
    return next((path for path in choices if path.exists()), choices[-1])


_SCRIPT = _first(_SCRIPT_CHOICES)
_BOLD = _first(_BOLD_CHOICES)
_LOGO = _ASSETS / 'faith-tribe-logo.png'
# The Redeemed Christian Church of God's seal (`docs/assets/rccg-seal.png`).
_RCCG = _ASSETS / 'rccg-seal.png'
# DTCE Junior Church Global's mark (`mobile/assets/junior-church-global-logo.png`).
_DTCE = _ASSETS / 'dtce-global-logo.png'

WIDTH = 1080
_MARGIN = 56

_WHITE = (255, 255, 255)
_YELLOW = (255, 222, 40)
_INK = (24, 18, 20)
_PHOTO_BLANK = (14, 10, 12)


@dataclass(frozen=True)
class Palette:
    """One colour choice: the light in the middle, the dark at the edges, the badge's second line."""
    light: tuple
    dark: tuple
    accent: tuple
    strap: tuple


# Keyed like `coming_card.THEMES`. Red is the badge's own: a deep crimson.
PALETTES = {
    'red': Palette((206, 44, 34), (92, 8, 10), (150, 18, 30), (222, 96, 66)),
    'amber': Palette((228, 120, 20), (96, 34, 4), (170, 70, 0), (236, 170, 70)),
    'green': Palette((20, 140, 90), (4, 48, 30), (8, 110, 70), (90, 200, 150)),
    'violet': Palette((112, 64, 200), (30, 12, 70), (90, 40, 170), (180, 150, 250)),
    'pink': Palette((214, 50, 120), (80, 8, 40), (176, 22, 90), (250, 140, 180)),
    'sky': Palette((30, 110, 210), (6, 28, 76), (20, 80, 170), (130, 190, 250)),
}
DEFAULT = 'red'


@dataclass(frozen=True)
class Layout:
    height: int
    brand_y: int        # The top of the two seals.
    seal: int           # Each seal's diameter.
    badge_y: int        # The top of the badge.
    badge_w: int
    text_y: int         # The middle of the script line.
    script: int         # The script line's size.
    word_max: int       # The yellow word's largest size.
    title_max: int      # The event's name, largest size.
    message: int        # The few words under it.
    date_y: int         # The middle of the date.
    date_size: int
    foot_y: int


LAYOUTS = {
    # 9:16. WhatsApp and Instagram draw over about the top and bottom 200px.
    'story': Layout(height=1920, brand_y=170, seal=150, badge_y=560, badge_w=470,
                    text_y=640, script=190, word_max=150, title_max=118, message=31,
                    date_y=1380, date_size=76, foot_y=1640),
    # 4:5 for the feed: every pixel is seen.
    'post': Layout(height=1350, brand_y=30, seal=124, badge_y=330, badge_w=420,
                   text_y=390, script=160, word_max=130, title_max=100, message=27,
                   date_y=1020, date_size=64, foot_y=1300),
}

# The script line and the big yellow word, by the phrase a teen picks.
WORDS = {
    'attending': ('I’ll be', 'ATTENDING'),
    'coming': ('I’m', 'COMING'),
    'there': ('I’ll be', 'THERE'),
}

MESSAGE = (
    ('I’m trusting God for a life-changing time with ', False),
    ('Faith Tribe.', True),
    ('Come with me: register in the Faith Tribe app and let’s be there together!', False),
)


@lru_cache(maxsize=64)
def _font(path, size, weight=None):
    font = ImageFont.truetype(str(path), size)
    if weight is not None:
        try:
            font.set_variation_by_axes([weight])
        except OSError:
            pass
    return font


def _bold(size, weight=800):
    return _font(_BOLD, size, weight)


def _fit(text, max_width, largest, smallest, weight=800):
    size = largest
    while size > smallest and _bold(size, weight).getlength(text) > max_width:
        size -= 2
    return _bold(size, weight)


def _mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _smooth_mask(size, draw_fn, scale=4):
    """A mask drawn four times larger and scaled down, for smooth edges."""
    big = Image.new('L', (size[0] * scale, size[1] * scale), 0)
    draw_fn(ImageDraw.Draw(big), scale)
    return big.resize(size, Image.LANCZOS)


def _shadow(card, mask, xy, blur=18, strength=0.55, offset=(10, 16)):
    soft = mask.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(v * strength))
    card.paste((0, 0, 0), (xy[0] + offset[0], xy[1] + offset[1]), soft)


# ── The background ───────────────────────────────────────────────────────────

def _background(size, palette, seed):
    """A deep colour, lit from the upper right, darker to the edges, with a printed grain."""
    w, h = size
    small = Image.new('RGB', (w // 8, h // 8), palette.dark)
    draw = ImageDraw.Draw(small)
    cx, cy = int(w / 8 * 0.62), int(h / 8 * 0.38)
    reach = int(max(w, h) / 8 * 0.95)
    for step in range(60, 0, -1):
        t = step / 60
        r = int(reach * t)
        draw.ellipse((cx - r, cy - int(r * 1.1), cx + r, cy + int(r * 1.1)),
                     fill=_mix(palette.light, palette.dark, min(1.0, t ** 1.4)))
    image = small.filter(ImageFilter.GaussianBlur(6)).resize(size, Image.BICUBIC)

    # Grain and a few soft blotches, so it looks printed rather than flat.
    rng = random.Random(seed)
    grain = Image.effect_noise((w // 2, h // 2), 40).resize(size, Image.BICUBIC)
    image = Image.composite(Image.new('RGB', size, palette.dark), image,
                            grain.point(lambda v: max(0, v - 118) // 3))
    blotches = Image.new('L', (w // 4, h // 4), 0)
    bd = ImageDraw.Draw(blotches)
    for _ in range(14):
        x, y = rng.uniform(0, w / 4), rng.uniform(0, h / 4)
        r = rng.uniform(10, 50)
        bd.ellipse((x - r, y - r, x + r, y + r), fill=rng.randint(20, 46))
    blotches = blotches.filter(ImageFilter.GaussianBlur(14)).resize(size, Image.BICUBIC)
    return Image.composite(Image.new('RGB', size, (0, 0, 0)), image, blotches)


def _ghost_words(card, words, top, bottom):
    """The big word again, huge and faint behind everything, as on a printed flier."""
    layer = Image.new('L', card.size, 0)
    draw = ImageDraw.Draw(layer)
    font = _fit(words, WIDTH * 1.25, 400, 160, 900)
    y = top
    for line in (words, words):
        draw.text((WIDTH * 0.62, y), line, font=font, fill=22, anchor='mt')
        y += int(font.size * 0.92)
        if y > bottom:
            break
    card.paste(_WHITE, (0, 0), layer)


# ── Gold ─────────────────────────────────────────────────────────────────────

def _gold_fill(size):
    """A polished gold: light at the top, deep in the middle, bright again below."""
    strip = Image.new('RGB', (1, 5))
    for i, colour in enumerate(((255, 246, 200), (246, 196, 80), (168, 108, 22),
                                (238, 184, 70), (255, 230, 150))):
        strip.putpixel((0, i), colour)
    return strip.resize(size, Image.BICUBIC)


def _sparkle(card, centre, radius, tilt=0):
    """A four-pointed gold star with a soft shadow, standing for the light we carry."""
    side = radius * 2 + 4
    pinch = 0.22

    def star(draw, scale):
        c = side * scale / 2
        r = radius * scale
        p = r * pinch
        draw.polygon([(c, c - r), (c + p, c - p), (c + r, c), (c + p, c + p),
                      (c, c + r), (c - p, c + p), (c - r, c), (c - p, c - p)], fill=255)

    mask = _smooth_mask((side, side), star)
    if tilt:
        mask = mask.rotate(tilt, resample=Image.BICUBIC)
    x, y = centre[0] - side // 2, centre[1] - side // 2
    _shadow(card, mask, (x, y), blur=max(4, radius // 8), strength=0.6,
            offset=(radius // 10, radius // 7))
    card.paste(_gold_fill((side, side)), (x, y), mask)
    # A glint where the light catches it.
    glint = Image.new('L', (side, side), 0)
    ImageDraw.Draw(glint).ellipse((side * 0.4, side * 0.3, side * 0.5, side * 0.42), fill=200)
    card.paste(_WHITE, (x, y), Image.composite(
        glint.filter(ImageFilter.GaussianBlur(max(1, radius // 18))), Image.new('L', (side, side), 0),
        mask))


def _line_art(card, box, colour):
    """Faint outlined stars in a row, low in the corner, like the line art on a flier."""
    layer = Image.new('RGBA', card.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    x0, y0, x1, y1 = box
    mid = (y0 + y1) // 2
    draw.line((x0, mid, x1, mid), fill=(*colour, 70), width=3)
    step = (x1 - x0) // 4
    for i in range(1, 4):
        cx = x0 + step * i
        r = (y1 - y0) // (2 if i == 2 else 3)
        p = r * 0.25
        draw.polygon([(cx, mid - r), (cx + p, mid - p), (cx + r, mid), (cx + p, mid + p),
                      (cx, mid + r), (cx - p, mid + p), (cx - r, mid), (cx - p, mid - p)],
                     outline=(*colour, 80), width=3)
    card.paste(layer, (0, 0), layer)


# ── The top ──────────────────────────────────────────────────────────────────

def _medallion(card, path, centre, diameter, fill=0.9):
    """A logo on a white disc with a gold rim and a soft shadow, so it sits on the colour."""
    rim = max(5, diameter // 26)
    outer = diameter + rim * 2
    mask = _smooth_mask((outer, outer), lambda d, s: d.ellipse((0, 0, outer * s - 1, outer * s - 1), fill=255))
    x, y = centre[0] - outer // 2, centre[1] - outer // 2
    _shadow(card, mask, (x, y), blur=14, strength=0.55, offset=(0, 10))
    card.paste(_gold_fill((outer, outer)), (x, y), mask)
    inner = _smooth_mask((diameter, diameter), lambda d, s: d.ellipse(
        (0, 0, diameter * s - 1, diameter * s - 1), fill=255))
    face = Image.new('RGB', (diameter, diameter), _WHITE)
    try:
        logo = Image.open(path).convert('RGBA')
        # The seals carry their own white (or clear) round them: trim to what
        # is drawn, so both fill their discs alike.
        flat = Image.new('RGB', logo.size, _WHITE)
        flat.paste(logo, (0, 0), logo)
        ink = ImageOps.invert(flat.convert('L')).point(lambda v: 255 if v > 40 else 0)
        box = ink.getbbox()
        if box:
            logo = logo.crop(box)
        side = int(diameter * fill)
        logo = ImageOps.contain(logo, (side, side), Image.LANCZOS)
        face.paste(logo, ((diameter - logo.width) // 2, (diameter - logo.height) // 2), logo)
    except Exception:
        pass
    # Clipped to the disc: nothing square shows past the rim.
    card.paste(face, (x + rim, y + rim), inner)


def _brand(card, layout, region):
    """
    The church, its junior church and us, in a row at the top: the RCCG seal,
    DTCE Junior Church Global, and Faith Tribe, larger, in the middle. Our name under them.
    """
    draw = ImageDraw.Draw(card, 'RGBA')
    d = layout.seal
    side = int(d * 0.8)
    step = d // 2 + side // 2 + d // 7
    cy = layout.brand_y + d // 2
    _medallion(card, _RCCG, (WIDTH // 2 - step, cy), side)
    # Square, not round: a little smaller, so its words clear the rim.
    _medallion(card, _DTCE, (WIDTH // 2 + step, cy), side, fill=0.8)
    _medallion(card, _LOGO, (WIDTH // 2, cy), d)
    y = layout.brand_y + d + max(16, d // 7)
    name = _bold(int(d * 0.22), 800)
    draw.text((WIDTH // 2, y), 'FAITH TRIBE', font=name, fill=_WHITE, anchor='mt')
    line = region or 'RCCG Junior Church'
    from .coming_card import _ellipsize
    small = _bold(int(d * 0.15), 600)
    draw.text((WIDTH // 2, y + int(name.size * 1.3)), _ellipsize(line, small, WIDTH - 2 * _MARGIN),
              font=small, fill=(255, 236, 190, 235), anchor='mt')


# ── The badge ────────────────────────────────────────────────────────────────

def _lanyard(card, palette, top, clip_x, clip_y):
    """A woven strap from the top edge to a metal clip over the badge."""
    strap_w = 46
    start_x = clip_x - 60
    layer = Image.new('RGBA', card.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    ring_y = clip_y - 70
    strap = [(start_x - strap_w // 2, top), (start_x + strap_w // 2, top),
             (clip_x + strap_w // 2 - 6, ring_y), (clip_x - strap_w // 2 + 6, ring_y)]
    draw.polygon(strap, fill=(*palette.strap, 255))
    # The weave: fine lines across, lighter down one edge.
    for i in range(top, ring_y, 7):
        t = (i - top) / max(1, ring_y - top)
        lx = start_x + (clip_x - start_x) * t
        draw.line((lx - strap_w // 2 + 4, i, lx + strap_w // 2 - 4, i + 3),
                  fill=(*_mix(palette.strap, (0, 0, 0), 0.25), 150), width=2)
        draw.line((lx - strap_w // 2 + 6, i, lx - strap_w // 2 + 12, i),
                  fill=(255, 255, 255, 60), width=2)
    _shadow(card, layer.split()[3], (0, 0), blur=10, strength=0.5, offset=(8, 10))
    card.paste(layer, (0, 0), layer)

    # The ring, the swivel and the clip, in steel.
    draw = ImageDraw.Draw(card, 'RGBA')
    steel, steel_dark, steel_light = (190, 194, 200), (96, 100, 108), (240, 242, 246)
    draw.ellipse((clip_x - 30, ring_y - 26, clip_x + 30, ring_y + 26), outline=steel_dark, width=11)
    draw.ellipse((clip_x - 30, ring_y - 26, clip_x + 30, ring_y + 26), outline=steel, width=7)
    draw.arc((clip_x - 27, ring_y - 23, clip_x + 27, ring_y + 23), 200, 290, fill=steel_light, width=3)
    draw.rounded_rectangle((clip_x - 11, ring_y + 18, clip_x + 11, ring_y + 44), 6, fill=steel,
                           outline=steel_dark, width=2)
    draw.rounded_rectangle((clip_x - 16, ring_y + 40, clip_x + 16, clip_y + 22), 10, fill=steel,
                           outline=steel_dark, width=3)
    draw.line((clip_x - 6, ring_y + 50, clip_x - 6, clip_y + 12), fill=steel_light, width=3)
    # The hook, through the slot.
    draw.arc((clip_x - 14, clip_y + 6, clip_x + 14, clip_y + 44), 180, 360, fill=steel_dark, width=6)


def _name_lines(name, room, w):
    """
    Their full name on one line, or, when it would be too small there, on two
    split between words where the longer line is shortest. Returns the lines
    and the font.
    """
    font = _fit(name, room, int(w * 0.105), int(w * 0.075))
    words = name.split()
    if font.getlength(name) <= room or len(words) < 2:
        return [name], _fit(name, room, int(w * 0.105), 26)
    splits = [(' '.join(words[:i]), ' '.join(words[i:])) for i in range(1, len(words))]
    probe = _bold(100, 800)
    lines = min(splits, key=lambda pair: max(probe.getlength(part) for part in pair))
    longer = max(lines, key=probe.getlength)
    return list(lines), _fit(longer, room, int(w * 0.085), 26)


def _badge(card, layout, palette, photo, name, role, role_colour=None):
    """The white badge with the photo, the name and their place; a dark card tilted behind."""
    w = layout.badge_w
    h = int(w * 1.39)
    x, y = _MARGIN + 6, layout.badge_y

    # The darker card behind, turned a little, with a sheet in it.
    behind_w, behind_h = int(w * 0.92), int(h * 0.9)
    behind = Image.new('RGBA', (behind_w + 80, behind_h + 80), (0, 0, 0, 0))
    bd = ImageDraw.Draw(behind)
    bd.rounded_rectangle((40, 40, 40 + behind_w, 40 + behind_h), 26,
                         fill=(*_mix(palette.dark, (0, 0, 0), 0.45), 255))
    bd.rounded_rectangle((52, 70, 40 + behind_w - 70, 40 + behind_h - 40), 8,
                         fill=(236, 230, 226, 255))
    behind = behind.rotate(10, resample=Image.BICUBIC, expand=True)
    bx, by = x - 70, y - 70
    _shadow(card, behind.split()[3], (bx, by), blur=16, strength=0.5)
    card.paste(behind, (bx, by), behind)

    # The badge.
    radius = 30
    mask = _smooth_mask((w, h), lambda d, s: d.rounded_rectangle(
        (0, 0, w * s - 1, h * s - 1), radius * s, fill=255))
    _shadow(card, mask, (x, y), blur=22, strength=0.6, offset=(12, 20))
    card.paste(_WHITE, (x, y), mask)
    draw = ImageDraw.Draw(card, 'RGBA')

    # The slot the clip goes through.
    slot_w = int(w * 0.2)
    sx = x + (w - slot_w) // 2
    draw.rounded_rectangle((sx, y + 22, sx + slot_w, y + 44), 11, fill=(214, 214, 218),
                           outline=(170, 170, 176), width=2)

    # The photo, or their initial on black.
    inset = int(w * 0.075)
    px, py = x + inset, y + 70
    pw = w - 2 * inset
    ph = int(h * 0.66)
    if photo is not None:
        card.paste(ImageOps.fit(photo.convert('RGB'), (pw, ph), Image.LANCZOS,
                                centering=(0.5, 0.35)), (px, py))
    else:
        draw.rectangle((px, py, px + pw, py + ph), fill=_PHOTO_BLANK)
        initial = (name[:1] or '?').upper()
        draw.text((px + pw // 2, py + ph // 2), initial, font=_bold(int(ph * 0.5), 800),
                  fill=(255, 255, 255, 230), anchor='mm')

    # Their full name, and their tribe in the colour.
    from .coming_card import _ellipsize
    text_x = px
    room = pw - int(w * 0.2)
    lines, name_font = _name_lines(name or 'Faith Tribe', room, w)
    role_font = _bold(int(w * 0.068), 700)
    ny = py + ph + int(h * 0.045)
    # Both lines of a long name and the tribe under them stay on the white:
    # make them smaller together until they fit above its edge.
    bottom = y + h - int(h * 0.03)

    def block(name_size, role_size):
        names = len(lines) * int(name_size * 1.12)
        # The tribe's accents (Ọ̀, Ṅ) reach below and above the letters.
        return names + (int(name_size * 0.13) + int(role_size * 1.3) if role else 0)

    if len(lines) > 1:
        ny = py + ph + int(h * 0.03)
    while ny + block(name_font.size, role_font.size) > bottom and name_font.size > 26:
        name_font = _bold(name_font.size - 2, 800)
        role_font = _bold(max(role_font.size - 1, 24), 700)
    for line in lines:
        draw.text((text_x, ny), _ellipsize(line, name_font, room), font=name_font, fill=_INK,
                  anchor='lt')
        ny += int(name_font.size * 1.12)
    if role:
        draw.text((text_x, ny + int(name_font.size * 0.13)), _ellipsize(role, role_font, room),
                  font=role_font, fill=role_colour or palette.accent, anchor='lt')

    # Our mark in the corner.
    try:
        logo = Image.open(_LOGO).convert('RGBA')
        side = int(w * 0.17)
        logo = logo.resize((side, side), Image.LANCZOS)
        card.paste(logo, (x + w - inset - side + 6, y + h - side - int(h * 0.035)), logo)
    except Exception:
        pass
    return x, y, w, h


# ── The words ────────────────────────────────────────────────────────────────

def _rich_lines(parts, font, bold_font, max_width):
    """Words with some in bold, wrapped: [[(word, is_bold), ...], ...]."""
    words = []
    for text, strong in parts:
        for word in text.split():
            words.append((word, strong))
    lines, current, width = [], [], 0
    space = font.getlength(' ')
    for word, strong in words:
        w = (bold_font if strong else font).getlength(word)
        extra = w + (space if current else 0)
        if current and width + extra > max_width:
            lines.append(current)
            current, width = [], 0
            extra = w
        current.append((word, strong))
        width += extra
    if current:
        lines.append(current)
    return lines


def _words(card, layout, event, phrase_words, left, limit):
    """The phrase, the event's name, its theme and the message. Nothing after
    the name goes below `limit`: what does not fit is left out, so the date
    and the link under it always have their room."""
    from .coming_card import _clean, _wrap
    draw = ImageDraw.Draw(card, 'RGBA')
    script_text, word = phrase_words
    right = WIDTH - _MARGIN + 6
    width = right - left

    y = layout.text_y
    script = _font(_SCRIPT, layout.script)
    draw.text((left + 8, y), script_text, font=script, fill=_WHITE, anchor='lm')
    y += int(layout.script * 0.42)

    big = _fit(word, width, layout.word_max, 56, 800)
    draw.text((left, y), word, font=big, fill=_YELLOW, anchor='lt')
    y += int(big.size * 0.98)

    # The event's name: the largest size at which it fits in three lines whole.
    title = _clean(event.title).upper()
    size = layout.title_max
    while True:
        font = _bold(size, 800)
        lines = _wrap(title, font, width, 3)
        whole = ' '.join(lines) == title
        if (whole and all(font.getlength(line) <= width for line in lines)) or size <= 40:
            break
        size -= 2
    for line in lines:
        draw.text((left, y), line, font=font, fill=_WHITE, anchor='lt')
        y += int(font.size * 1.02)

    theme = _clean(getattr(event, 'theme', '') or '')
    if theme:
        y += 10
        theme_font = _bold(int(layout.message * 1.05), 700)
        for line in _wrap(f'Theme: {theme}', theme_font, width, 2):
            if y + int(theme_font.size * 1.3) > limit:
                break
            draw.text((left, y), line, font=theme_font, fill=_YELLOW, anchor='lt')
            y += int(theme_font.size * 1.3)

    # A few words to bring a friend, with our name in bold.
    plain, strong = _bold(layout.message, 500), _bold(layout.message, 800)
    message = _rich_lines(MESSAGE, plain, strong, width)
    # All of it or none of it: half an invitation reads as a mistake.
    if y + int(layout.message * 2.1) + len(message) * int(layout.message * 1.34) > limit:
        return y
    y += int(layout.message * 2.1)
    for line in message:
        x = left
        for word, is_bold in line:
            font = strong if is_bold else plain
            # On the baseline, so short words sit level with tall ones.
            draw.text((x, y), word, font=font, fill=_WHITE, anchor='ls')
            x += font.getlength(word) + plain.getlength(' ')
        y += int(layout.message * 1.34)
    return y


def _when_where(card, layout, event, centre_x, date_y):
    """The date in big type, and the venue and time under it. Returns the bottom."""
    from .coming_card import _ellipsize
    from .coming_poster import date_lines, time_lines, venue_text
    draw = ImageDraw.Draw(card, 'RGBA')
    date = ' '.join(date_lines(event))
    font = _fit(date, WIDTH - 2 * _MARGIN, layout.date_size, 36, 800)
    draw.text((centre_x, date_y), date, font=font, fill=_WHITE, anchor='mm')
    small = _bold(int(layout.date_size * 0.42), 600)
    # Only the venue is shortened to fit: the start time always shows whole.
    venue, when = venue_text(event), ' '.join(time_lines(event))
    room = WIDTH - 2 * _MARGIN
    if venue and when:
        room -= int(small.getlength(f' · {when}'))
        detail = f'{_ellipsize(venue, small, room)} · {when}' if room > 80 else when
    else:
        detail = _ellipsize(venue or when, small, room)
    top = date_y + int(font.size * 0.62) + 14
    draw.text((centre_x, top), detail, font=small, fill=(255, 255, 255, 225), anchor='mt')
    return top + small.size


# ── The card ─────────────────────────────────────────────────────────────────

def role_line(registration):
    """
    What goes under the name: their tribe (`events.tribes`), and the colour to
    write it in. Nothing until they have one: the line is the tribe's alone.
    """
    from .coming_card import _clean
    tribe = registration.tribe if getattr(registration, 'tribe_id', None) else None
    if tribe is None:
        return '', None
    return _clean(tribe.name), _readable_on_white(tribe.colour)


def _readable_on_white(colour):
    """`colour` ('#RRGGBB') as an RGB tuple, darkened until it reads on the white badge."""
    try:
        rgb = tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))
    except (TypeError, ValueError):
        return None

    def luminance(c):
        def channel(v):
            v /= 255
            return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
        r, g, b = (channel(v) for v in c)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    # 3:1 against white, what large bold text needs.
    while (1.05 / (luminance(rgb) + 0.05)) < 3 and any(rgb):
        rgb = tuple(int(v * 0.85) for v in rgb)
    return rgb


def render(registration, *, phrase, theme, shape, photo, link):
    """The badge card for `registration`, as a PIL image (`coming_card.render` saves it)."""
    from .coming_card import _clean, _ellipsize

    event = registration.event
    layout = LAYOUTS.get(shape, LAYOUTS['story'])
    palette = PALETTES.get(theme, PALETTES[DEFAULT])
    phrase_words = WORDS.get(phrase, WORDS['attending'])
    size = (WIDTH, layout.height)

    card = _background(size, palette, seed=str(event.pk))
    _ghost_words(card, phrase_words[1], layout.brand_y + 40, layout.badge_y + 300)

    region = event.scope_node.name if getattr(event, 'scope_node_id', None) else ''
    _brand(card, layout, region)

    name = _clean(registration.attendee_name)
    role, role_colour = role_line(registration)
    bx, by, bw, bh = _badge(card, layout, palette, photo, name, role, role_colour)
    # From the top edge: on a status the app's bar covers the end of it.
    _lanyard(card, palette, -10, bx + bw // 2, by + 33)

    # Room kept at the bottom for the date, the venue under it and the link.
    date_font = layout.date_size
    under_date = int(date_font * 0.62) + 14 + int(date_font * 0.42)
    foot_room = 80 if link else 24
    limit = layout.height - foot_room - under_date - int(date_font * 0.7) - 80

    left = bx + bw + 44
    text_end = _words(card, layout, event, phrase_words, left, limit)
    _line_art(card, (left, text_end + 10, WIDTH - _MARGIN, text_end + 70), (255, 255, 255))

    # Gold sparkles where the flier would have its ornaments.
    _sparkle(card, (bx + 20, by + bh + 60), 92, tilt=8)
    _sparkle(card, (WIDTH - 120, layout.badge_y - 120), 58, tilt=-10)
    _sparkle(card, (WIDTH - 40, layout.badge_y + 40), 34)

    lowest = max(by + bh + 30, text_end + 80)
    date_y = max(layout.date_y, lowest + int(layout.date_size * 0.7))
    bottom = _when_where(card, layout, event, WIDTH // 2, date_y)
    foot_y = min(max(layout.foot_y, bottom + 50), layout.height - 24)
    card.info['badge_layout'] = {'text_end': text_end, 'date_y': date_y,
                                 'bottom': bottom, 'foot_y': foot_y}

    if link:
        shown = link.split('://', 1)[-1].rstrip('/')
        if shown.startswith('www.'):
            shown = shown[4:]
        foot = _bold(26, 600)
        ImageDraw.Draw(card).text(
            (WIDTH // 2, foot_y), _ellipsize(shown, foot, WIDTH - 2 * _MARGIN),
            font=foot, fill=_WHITE, anchor='mm')
    return card


def jpeg(image, quality):
    out = io.BytesIO()
    image.save(out, 'JPEG', quality=quality, optimize=True, progressive=True)
    return out.getvalue()
