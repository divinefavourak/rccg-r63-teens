"""
The "I'm coming" card: a picture a teen posts to a WhatsApp status or an
Instagram story once they have registered for an event.

It is drawn here, on the server, rather than in each client, so the website,
the Android app and the web app all make exactly the same card from one piece
of code, and none of them needs a drawing library.

Nothing is kept. A photo uploaded for the card is read, drawn and dropped with
the request; the card goes back in the answer. A teen who wants it again makes
it again, which takes a moment.

It comes in two shapes (`LAYOUTS`): full screen for a status or a story, the
default, and 4:5 for a post in the Instagram feed. And in three designs
(`DESIGNS`): the badge, the default, the teen's photo on an ID badge on a
lanyard (`coming_badge.py`); the poster, which looks like a programme flier
(`coming_poster.py`); and the classic colour-block card drawn here.
"""
import base64
import io
import logging
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont, ImageOps

logger = logging.getLogger(__name__)

_ASSETS = Path(__file__).resolve().parent / 'assets'
# The website's own Inter, one variable file for every weight.
_FONT = _ASSETS / 'inter-var.woff2'
_LOGO = _ASSETS / 'faith-tribe-logo.png'

WIDTH = 1080


@dataclass(frozen=True)
class Layout:
    """Where everything goes on one shape of card. Sizes in pixels."""
    height: int
    brand_y: int
    logo: int
    brand_size: int
    headline_y: int
    headline_max: int
    diameter: int
    photo_y: int          # The middle of the photo.
    initial_size: int
    name_size: int
    pill_height: int
    box: tuple            # Top and bottom of the event panel.
    title_size: int
    title_line: int
    detail_size: int
    detail_line: int
    foot_y: int
    foot_size: int
    rings: tuple          # (x, y, radius, alpha) of the soft rings behind it all.

    @property
    def photo_centre(self):
        return (WIDTH // 2, self.photo_y)


# The shapes a teen can choose. The key is what clients send.
LAYOUTS = {
    # 1080 by 1920 (9:16): the full screen of a WhatsApp status or an
    # Instagram story. Both draw their own bars over its top and bottom (the
    # poster's name above, the reply box below), so everything that matters
    # sits between about 200 and 1680, and only colour runs to the edges.
    'story': Layout(
        height=1920, brand_y=210, logo=84, brand_size=38,
        headline_y=440, headline_max=150,
        diameter=600, photo_y=854, initial_size=280,
        name_size=54, pill_height=92,
        box=(1300, 1560), title_size=48, title_line=58, detail_size=32, detail_line=44,
        foot_y=1630, foot_size=34,
        rings=((980, 260, 380, 46), (40, 1240, 300, 34), (1050, 1080, 140, 40),
               (180, 1860, 220, 30)),
    ),
    # 1080 by 1350 (4:5): the tallest shape Instagram shows whole in the feed.
    'post': Layout(
        height=1350, brand_y=64, logo=76, brand_size=34,
        headline_y=250, headline_max=136,
        diameter=470, photo_y=589, initial_size=220,
        name_size=48, pill_height=84,
        box=(1000, 1232), title_size=44, title_line=54, detail_size=30, detail_line=42,
        foot_y=1290, foot_size=30,
        rings=((980, 120, 330, 46), (60, 980, 260, 34), (1040, 900, 120, 40)),
    ),
}
DEFAULT_SHAPE = 'story'
_MARGIN = 72

# The words at the top of the card. The key is what clients send.
PHRASES = {
    'attending': 'I’ll be attending!',
    'coming': 'I’m coming!',
    'there': 'I’ll be there!',
}
# How each one opens the caption: "coming to" a camp, but "at" it once there.
_CAPTIONS = {
    'attending': 'I’ll be attending',
    'coming': 'I’m coming to',
    'there': 'I’ll be at',
}
PHOTO_SOURCES = ('profile', 'upload', 'none')
DEFAULT_PHRASE = 'attending'

DESIGNS = ('badge', 'poster', 'classic')
DEFAULT_DESIGN = 'badge'

# The app's colour-block cards (`mobile/global.css`, `--pop-*`). Text on every
# one of them is `pop-on`, so each needs only its background.
THEMES = {
    'red': (230, 57, 70),
    'green': (16, 185, 129),
    'amber': (255, 200, 87),
    'violet': (185, 165, 255),
    'pink': (255, 123, 172),
    'sky': (142, 197, 255),
}
DEFAULT_THEME = 'green'
# The poster glows like fire unless the teen picks another colour.
DEFAULT_POSTER_THEME = 'amber'
# The badge is deep crimson, like the flier it follows.
DEFAULT_BADGE_THEME = 'red'

_INK = (28, 25, 22)          # pop-on
_WHITE = (255, 255, 255)
_INK_SOFT = (28, 25, 22, 170)

# An uploaded photo larger than this is refused before it is decoded. The
# request itself is capped at 10 MB (DATA_UPLOAD_MAX_MEMORY_SIZE).
MAX_PHOTO_BYTES = 8 * 1024 * 1024
# Guards against a small file that decodes to an enormous picture.
_MAX_PHOTO_PIXELS = 50_000_000

_JPEG_QUALITY = 88


class PhotoError(ValueError):
    """An uploaded photo that cannot be used, with a sentence to show the teen."""


# ── Fonts ────────────────────────────────────────────────────────────────────

@lru_cache(maxsize=32)
def _font(size, weight):
    font = ImageFont.truetype(str(_FONT), size)
    try:
        font.set_variation_by_axes([weight])
    except OSError:
        # A FreeType built without variable-font support draws the default
        # weight. Plainer, but the card still reads.
        pass
    return font


def _clean(text):
    """
    `text` without what Inter cannot draw: emoji and other pictographs come
    out as empty boxes, so they are left out of the picture. The words the teen
    shares alongside it keep them.
    """
    kept = []
    for ch in text or '':
        category = unicodedata.category(ch)
        if category in ('So', 'Cs', 'Co') or ch in '️‍':
            continue
        kept.append(ch)
    return ' '.join(''.join(kept).split())


def _width(text, font):
    return font.getlength(text)


def _wrap(text, font, max_width, max_lines):
    """
    `text` broken into at most `max_lines` lines of `max_width`, the last one
    cut with an ellipsis when the rest does not fit.
    """
    lines = []
    current = ''
    for word in text.split():
        trial = f'{current} {word}'.strip()
        if _width(trial, font) <= max_width:
            current = trial
            continue
        if current:
            lines.append(current)
        current = word
    if current:
        lines.append(current)

    cut = len(lines) > max_lines
    lines = lines[:max_lines]
    if cut:
        lines[-1] = _ellipsize(lines[-1], font, max_width, force=True)
    return [_ellipsize(line, font, max_width) for line in lines]


def _ellipsize(text, font, max_width, force=False):
    if not force and _width(text, font) <= max_width:
        return text
    while text and _width(text + '…', font) > max_width:
        text = text[:-1]
    return text.rstrip(' ,.;:-') + '…'


def _fit_size(text, weight, max_width, largest, smallest):
    """The largest size from `largest` down to `smallest` at which `text` fits."""
    size = largest
    while size > smallest and _width(text, _font(size, weight)) > max_width:
        size -= 4
    return size


# ── What the card says ───────────────────────────────────────────────────────

def first_name(registration):
    name = _clean(registration.attendee_name)
    return name.split(' ')[0] if name else ''


def when_label(event):
    """'Sat 14 Dec · 10:00 AM', or 'Fri 12 – Sun 14 Dec' for more than a day."""
    try:
        zone = ZoneInfo(event.timezone_name or 'Africa/Lagos')
    except Exception:
        zone = ZoneInfo('Africa/Lagos')
    start = event.start_datetime.astimezone(zone)
    end = event.end_datetime.astimezone(zone) if event.end_datetime else None

    def day(moment, month=True):
        label = f'{moment:%a} {moment.day}'
        return f'{label} {moment:%b}' if month else label

    if end and end.date() != start.date():
        if (end.year, end.month) == (start.year, start.month):
            return f'{day(start, month=False)} – {day(end)}'
        return f'{day(start)} – {day(end)}'

    hour = start.hour % 12 or 12
    time = f'{hour}:{start:%M} {"AM" if start.hour < 12 else "PM"}'
    return f'{day(start)} · {time}'


def where_label(event):
    if event.is_virtual and not event.is_hybrid:
        return 'Online'
    return _clean(event.venue or event.city or '')


def share_text(event, phrase_key, link):
    opening = _CAPTIONS.get(phrase_key, _CAPTIONS[DEFAULT_PHRASE])
    when = when_label(event)
    return f'{opening} {event.title}! {when}. Register and come with me: {link}'


# ── Pictures ─────────────────────────────────────────────────────────────────

def open_upload(upload):
    """
    An uploaded photo, upright and decoded, or PhotoError. Read here, while
    the request is open, so a broken file is refused before anything is drawn.
    """
    if upload.size and upload.size > MAX_PHOTO_BYTES:
        raise PhotoError('That photo is larger than 8 MB. Choose a smaller one.')
    try:
        image = Image.open(upload)
        if image.width * image.height > _MAX_PHOTO_PIXELS:
            raise PhotoError('That photo is too large. Choose a smaller one.')
        return _upright(image)
    except PhotoError:
        raise
    except Exception:
        raise PhotoError('We couldn’t read that photo. Choose a JPEG or PNG.')


def profile_photo(user):
    """
    The teen's own photo, the way every screen picks it: the profile's
    `avatar` first, then the account's `profile_picture`. None when there is
    none, or it cannot be read; the card then shows their initial instead.
    """
    files = []
    profile = getattr(user, 'teen_profile', None) if user else None
    try:
        if profile is not None and profile.avatar:
            files.append(profile.avatar)
    except Exception:
        pass
    if user is not None and getattr(user, 'profile_picture', None):
        files.append(user.profile_picture)

    for field in files:
        try:
            with field.open('rb') as handle:
                image = Image.open(io.BytesIO(handle.read()))
            # Opening reads only the header. A small file can still decode to
            # an enormous picture (a 12000px PNG is a few MB), and a PNG is not
            # scaled down as it decodes, so the size is checked first, as for
            # an upload. Too big counts as no photo: the card shows the initial.
            if image.width * image.height > _MAX_PHOTO_PIXELS:
                logger.warning('Skipped the photo %s for a coming card: %sx%s is too large',
                               field.name, image.width, image.height)
                continue
            return _upright(image)
        except Exception:
            logger.warning('Could not read the photo %s for a coming card', field.name)
    return None


def _upright(image):
    # Lets the JPEG decoder scale down as it reads: a phone photo is never
    # held in memory at full size just to fill a circle.
    image.draft('RGB', (1200, 1200))
    image = ImageOps.exif_transpose(image)
    image.load()
    if image.mode not in ('RGB', 'RGBA'):
        image = image.convert('RGBA')
    return image


def _flier(event):
    from . import share

    data = share.flier_jpeg(event)
    if not data:
        return None
    try:
        return _upright(Image.open(io.BytesIO(data)))
    except Exception:
        return None


def _circle(image, diameter):
    square = ImageOps.fit(image.convert('RGB'), (diameter, diameter), Image.LANCZOS)
    mask = Image.new('L', (diameter * 4, diameter * 4), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, diameter * 4 - 1, diameter * 4 - 1), fill=255)
    return square, mask.resize((diameter, diameter), Image.LANCZOS)


def _rounded(image, size, radius):
    fitted = ImageOps.fit(image.convert('RGB'), size, Image.LANCZOS)
    scale = 4
    mask = Image.new('L', (size[0] * scale, size[1] * scale), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, size[0] * scale - 1, size[1] * scale - 1), radius * scale, fill=255)
    return fitted, mask.resize(size, Image.LANCZOS)


# ── Drawing ──────────────────────────────────────────────────────────────────

def render(registration, *, phrase=DEFAULT_PHRASE, theme=None, shape=DEFAULT_SHAPE,
           photo=None, link='', design=DEFAULT_DESIGN):
    """
    The card for `registration`, as JPEG bytes.

    `design` is `poster` (`coming_poster.py`) or `classic`, drawn here.

    `shape` is a key of `LAYOUTS`. `photo` is an opened picture
    (`open_upload`, `profile_photo`) or None for the teen's initial on a plain
    disc. `link` is the event's share link, printed at the foot so a friend
    can find it from a screenshot.
    """
    event = registration.event
    if design == 'badge':
        from . import coming_badge
        image = coming_badge.render(
            registration, phrase=phrase, theme=theme or DEFAULT_BADGE_THEME,
            shape=shape if shape in LAYOUTS else DEFAULT_SHAPE, photo=photo, link=link)
        return coming_badge.jpeg(image, _JPEG_QUALITY)
    if design == 'poster':
        from . import coming_poster
        image = coming_poster.render(
            registration, phrase=phrase, theme=theme or DEFAULT_POSTER_THEME,
            shape=shape if shape in LAYOUTS else DEFAULT_SHAPE, photo=photo, link=link,
            flier=_flier(event))
        return coming_poster.jpeg(image, _JPEG_QUALITY)

    theme = theme or DEFAULT_THEME
    layout = LAYOUTS.get(shape, LAYOUTS[DEFAULT_SHAPE])
    background = THEMES.get(theme, THEMES[DEFAULT_THEME])
    headline = PHRASES.get(phrase, PHRASES[DEFAULT_PHRASE])

    card = Image.new('RGB', (WIDTH, layout.height), background)
    draw = ImageDraw.Draw(card, 'RGBA')

    # A few soft rings behind everything, so the colour is not one flat sheet.
    for (rx, ry, r, alpha) in layout.rings:
        draw.ellipse((rx - r, ry - r, rx + r, ry + r), fill=(255, 255, 255, alpha))

    # ── Brand line ──
    y, logo_size = layout.brand_y, layout.logo
    try:
        logo = Image.open(_LOGO).convert('RGBA').resize((logo_size, logo_size), Image.LANCZOS)
        card.paste(logo, (_MARGIN, y), logo)
        brand_x = _MARGIN + logo_size + 20
    except Exception:
        brand_x = _MARGIN
    draw.text((brand_x, y + logo_size // 2), 'Faith Tribe',
              font=_font(layout.brand_size, 700), fill=_INK, anchor='lm')

    # ── Headline ──
    size = _fit_size(headline, 900, WIDTH - 2 * _MARGIN, layout.headline_max, 72)
    draw.text((WIDTH // 2, layout.headline_y), headline, font=_font(size, 900),
              fill=_INK, anchor='mm')

    # ── Photo, as a sticker: an ink disc offset behind it ──
    diameter = layout.diameter
    ring = 14
    cx, cy = layout.photo_centre
    outer = diameter // 2 + ring
    draw.ellipse((cx - outer + 18, cy - outer + 18, cx + outer + 18, cy + outer + 18), fill=_INK)
    draw.ellipse((cx - outer, cy - outer, cx + outer, cy + outer), fill=_INK)
    if photo is not None:
        face, mask = _circle(photo, diameter)
        card.paste(face, (cx - diameter // 2, cy - diameter // 2), mask)
    else:
        inner = diameter // 2
        disc = THEMES['amber'] if theme != 'amber' else THEMES['violet']
        draw.ellipse((cx - inner, cy - inner, cx + inner, cy + inner), fill=disc)
        initial = (first_name(registration)[:1] or '?').upper()
        draw.text((cx, cy), initial, font=_font(layout.initial_size, 800), fill=_INK, anchor='mm')

    # ── Name, on a pill across the bottom of the photo ──
    name = first_name(registration)
    if name:
        name_font = _font(layout.name_size, 700)
        name = _ellipsize(name, name_font, diameter + 40)
        pill_w = int(_width(name, name_font)) + 88
        pill_h = layout.pill_height
        top = cy + outer - pill_h // 2 - 4
        draw.rounded_rectangle(
            (cx - pill_w // 2, top, cx + pill_w // 2, top + pill_h), pill_h // 2,
            fill=_WHITE, outline=_INK, width=6)
        draw.text((cx, top + pill_h // 2), name, font=name_font, fill=_INK, anchor='mm')

    # ── The event ──
    box_top, box_bottom = layout.box
    draw.rounded_rectangle((_MARGIN - 12, box_top, WIDTH - _MARGIN + 12, box_bottom), 40, fill=_WHITE)
    text_left = _MARGIN + 24
    flier = _flier(event)
    if flier is not None:
        thumb = box_bottom - box_top - 48
        image, mask = _rounded(flier, (thumb, thumb), 24)
        card.paste(image, (text_left, box_top + 24), mask)
        text_left += thumb + 28
    text_width = WIDTH - _MARGIN - 12 - 28 - text_left

    title_font = _font(layout.title_size, 800)
    title_lines = _wrap(_clean(event.title), title_font, text_width, 2)
    details = [line for line in (when_label(event), where_label(event)) if line]
    detail_font = _font(layout.detail_size, 500)
    details = [_ellipsize(line, detail_font, text_width) for line in details]

    gap = 12
    block = len(title_lines) * layout.title_line + gap + len(details) * layout.detail_line
    ty = box_top + (box_bottom - box_top - block) // 2
    for line in title_lines:
        draw.text((text_left, ty), line, font=title_font, fill=_INK)
        ty += layout.title_line
    ty += gap
    for line in details:
        draw.text((text_left, ty), line, font=detail_font, fill=_INK_SOFT)
        ty += layout.detail_line

    # ── Where to find it ──
    if link:
        shown = link.split('://', 1)[-1].rstrip('/')
        if shown.startswith('www.'):
            shown = shown[4:]
        foot = _font(layout.foot_size, 600)
        draw.text((WIDTH // 2, layout.foot_y), _ellipsize(shown, foot, WIDTH - 2 * _MARGIN),
                  font=foot, fill=_INK, anchor='mm')

    out = io.BytesIO()
    card.save(out, 'JPEG', quality=_JPEG_QUALITY, optimize=True, progressive=True)
    return out.getvalue()


def data_url(jpeg):
    return 'data:image/jpeg;base64,' + base64.b64encode(jpeg).decode('ascii')


def filename(event, shape=DEFAULT_SHAPE):
    stem = (event.slug or 'event')[:60]
    return f'im-coming-{stem}-{shape}-{datetime.now():%Y%m%d}.jpg'
