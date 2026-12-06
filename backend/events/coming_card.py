"""
The "I'm coming" card: a picture a teen posts to a WhatsApp status or an
Instagram story once they have registered for an event.

It is drawn here, on the server, rather than in each client, so the website,
the Android app and the web app all make exactly the same card from one piece
of code, and none of them needs a drawing library.

Nothing is kept. A photo uploaded for the card is read, drawn and dropped with
the request; the card goes back in the answer. A teen who wants it again makes
it again, which takes a moment.

The card is 1080 by 1350 (4:5): the shape Instagram shows whole in the feed,
and one that sits comfortably in a status or a story.
"""
import base64
import io
import logging
import unicodedata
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

WIDTH, HEIGHT = 1080, 1350
_MARGIN = 72

# The words at the top of the card. The key is what clients send.
PHRASES = {
    'coming': 'I’m coming!',
    'there': 'I’ll be there!',
}
DEFAULT_PHRASE = 'coming'

# The app's colour-block cards (`mobile/global.css`, `--pop-*`). Text on every
# one of them is `pop-on`, so each needs only its background.
THEMES = {
    'green': (16, 185, 129),
    'amber': (255, 200, 87),
    'violet': (185, 165, 255),
    'pink': (255, 123, 172),
    'sky': (142, 197, 255),
}
DEFAULT_THEME = 'green'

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
    phrase = PHRASES.get(phrase_key, PHRASES[DEFAULT_PHRASE]).rstrip('!')
    when = when_label(event)
    return f'{phrase} to {event.title}! {when}. Register and come with me: {link}'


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

def render(registration, *, phrase=DEFAULT_PHRASE, theme=DEFAULT_THEME, photo=None, link=''):
    """
    The card for `registration`, as JPEG bytes.

    `photo` is an opened picture (`open_upload`, `profile_photo`) or None for
    the teen's initial on a plain disc. `link` is the event's share link,
    printed at the foot so a friend can find it from a screenshot.
    """
    event = registration.event
    background = THEMES.get(theme, THEMES[DEFAULT_THEME])
    headline = PHRASES.get(phrase, PHRASES[DEFAULT_PHRASE])

    card = Image.new('RGB', (WIDTH, HEIGHT), background)
    draw = ImageDraw.Draw(card, 'RGBA')

    # A few soft rings behind everything, so the colour is not one flat sheet.
    for (cx, cy, r, alpha) in ((980, 120, 330, 46), (60, 980, 260, 34), (1040, 900, 120, 40)):
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(255, 255, 255, alpha))

    # ── Brand line ──
    y = 64
    try:
        logo = Image.open(_LOGO).convert('RGBA').resize((76, 76), Image.LANCZOS)
        card.paste(logo, (_MARGIN, y), logo)
        brand_x = _MARGIN + 76 + 18
    except Exception:
        brand_x = _MARGIN
    draw.text((brand_x, y + 38), 'Faith Tribe', font=_font(34, 700), fill=_INK, anchor='lm')

    # ── Headline ──
    size = _fit_size(headline, 900, WIDTH - 2 * _MARGIN, 136, 72)
    draw.text((WIDTH // 2, 250), headline, font=_font(size, 900), fill=_INK, anchor='mm')

    # ── Photo, as a sticker: an ink disc offset behind it ──
    diameter = 470
    ring = 14
    cx, cy = WIDTH // 2, 340 + diameter // 2 + ring
    outer = diameter // 2 + ring
    draw.ellipse((cx - outer + 18, cy - outer + 18, cx + outer + 18, cy + outer + 18), fill=_INK)
    draw.ellipse((cx - outer, cy - outer, cx + outer, cy + outer), fill=_INK)
    if photo is not None:
        face, mask = _circle(photo, diameter)
        card.paste(face, (cx - diameter // 2, cy - diameter // 2), mask)
    else:
        inner = diameter // 2
        draw.ellipse((cx - inner, cy - inner, cx + inner, cy + inner), fill=THEMES['amber']
                     if theme != 'amber' else THEMES['violet'])
        initial = (first_name(registration)[:1] or '?').upper()
        draw.text((cx, cy), initial, font=_font(220, 800), fill=_INK, anchor='mm')

    # ── Name, on a pill across the bottom of the photo ──
    name = first_name(registration)
    if name:
        name_font = _font(48, 700)
        name = _ellipsize(name, name_font, 520)
        pill_w = int(_width(name, name_font)) + 80
        top = cy + outer - 46
        draw.rounded_rectangle(
            (cx - pill_w // 2, top, cx + pill_w // 2, top + 84), 42,
            fill=_WHITE, outline=_INK, width=6)
        draw.text((cx, top + 42), name, font=name_font, fill=_INK, anchor='mm')

    # ── The event ──
    box_top, box_bottom = 1000, 1232
    draw.rounded_rectangle((_MARGIN - 12, box_top, WIDTH - _MARGIN + 12, box_bottom), 40, fill=_WHITE)
    text_left = _MARGIN + 24
    flier = _flier(event)
    if flier is not None:
        thumb = box_bottom - box_top - 48
        image, mask = _rounded(flier, (thumb, thumb), 24)
        card.paste(image, (text_left, box_top + 24), mask)
        text_left += thumb + 28
    text_width = WIDTH - _MARGIN - 12 - 28 - text_left

    title_font = _font(44, 800)
    title_lines = _wrap(_clean(event.title), title_font, text_width, 2)
    details = [line for line in (when_label(event), where_label(event)) if line]
    detail_font = _font(30, 500)
    details = [_ellipsize(line, detail_font, text_width) for line in details]

    block = len(title_lines) * 54 + 10 + len(details) * 42
    ty = box_top + (box_bottom - box_top - block) // 2
    for line in title_lines:
        draw.text((text_left, ty), line, font=title_font, fill=_INK)
        ty += 54
    ty += 10
    for line in details:
        draw.text((text_left, ty), line, font=detail_font, fill=_INK_SOFT)
        ty += 42

    # ── Where to find it ──
    if link:
        shown = link.split('://', 1)[-1].rstrip('/')
        if shown.startswith('www.'):
            shown = shown[4:]
        foot = _font(30, 600)
        draw.text((WIDTH // 2, 1290), _ellipsize(shown, foot, WIDTH - 2 * _MARGIN),
                  font=foot, fill=_INK, anchor='mm')

    out = io.BytesIO()
    card.save(out, 'JPEG', quality=_JPEG_QUALITY, optimize=True, progressive=True)
    return out.getvalue()


def data_url(jpeg):
    return 'data:image/jpeg;base64,' + base64.b64encode(jpeg).decode('ascii')


def filename(event):
    stem = (event.slug or 'event')[:60]
    return f'im-coming-{stem}-{datetime.now():%Y%m%d}.jpg'
