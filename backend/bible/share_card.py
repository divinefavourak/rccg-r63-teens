"""
The picture under a shared verse link: the verse itself, on a card.

A chat app (WhatsApp, Telegram, X) draws a link's preview from the page's
`og:image`. Before this, every verse link showed the site's one photo, and the
words someone chose to share were nowhere in the preview. Now the preview is
the verse: its words, its reference and translation, and our name.

Licensing (`sharing.py`, docs/08 §11): the words come from `share_payload`, so
the licence's verse cap is already enforced, and a translation that requires
its copyright line gets it printed on the card, as the rule for "the
verse-share image generator" says.

Drawn with Pillow from fonts kept beside this file (Inter and Lora, the
website's own, both SIL Open Font License), so the server needs no system
fonts. 1200x630 JPEG: the size every chat app expects, and well inside
WhatsApp's ~300 KB limit for showing a picture at all.
"""
import io
from functools import lru_cache
from pathlib import Path

WIDTH, HEIGHT = 1200, 630
PAD = 72

# The website's palette (frontend/src/styles/site.css).
AMBER = (255, 200, 87)
INK = (28, 25, 22)
ON_INK = (255, 255, 255)
SOFT_INK = (74, 68, 63)

ASSETS = Path(__file__).resolve().parent / 'share_assets'
LOGO = ASSETS / 'faith-tribe-logo.png'

# Largest to smallest; the verse takes the largest that fits.
VERSE_SIZES = (84, 76, 68, 64, 58, 52, 46, 42, 38, 34, 31, 28)
VERSE_LINE = 1.32

# The least room the verse may be left: two lines at the smallest size.
MIN_VERSE_BOX = 2 * round(28 * 1.32)


class NoticeTooLong(ValueError):
    """The copyright line cannot be shown whole on the card, so no card is drawn."""


# The copyright line: (font size, line step), the smaller for a longer notice.
NOTE_SIZES = ((17, 24), (15, 21), (13, 18))


@lru_cache(maxsize=None)
def _font(name, size):
    from PIL import ImageFont
    return ImageFont.truetype(str(ASSETS / f'{name}.ttf'), size)


def _pieces(draw, word, font, width):
    """`word` cut into pieces no wider than `width` (a long URL in a notice)."""
    if draw.textlength(word, font=font) <= width:
        return [word]
    pieces, piece = [], ''
    for char in word:
        if piece and draw.textlength(piece + char, font=font) > width:
            pieces.append(piece)
            piece = char
        else:
            piece += char
    if piece:
        pieces.append(piece)
    return pieces


def _wrap(draw, text, font, width):
    """`text` as lines no wider than `width`, broken between words (inside one only when it alone is wider)."""
    lines, line = [], ''
    words = [p for w in text.split() for p in _pieces(draw, w, font, width)]
    for word in words:
        candidate = f'{line} {word}' if line else word
        if draw.textlength(candidate, font=font) <= width:
            line = candidate
            continue
        if line:
            lines.append(line)
        line = word
    if line:
        lines.append(line)
    return lines


def _fit_verse(draw, text, width, height):
    """The font, line height and lines that set `text` inside the box."""
    quoted = f'“{text}”'
    for size in VERSE_SIZES:
        font = _font('Lora-Medium', size)
        lines = _wrap(draw, quoted, font, width)
        step = round(size * VERSE_LINE)
        if len(lines) * step <= height:
            return font, step, lines
    # Too long even at the smallest size: as many lines as fit, then "…".
    size = VERSE_SIZES[-1]
    font = _font('Lora-Medium', size)
    step = round(size * VERSE_LINE)
    keep = max(1, height // step)
    lines = _wrap(draw, quoted, font, width)[:keep]
    last = lines[-1]
    while last and draw.textlength(last + '…', font=font) > width:
        last = last.rsplit(' ', 1)[0] if ' ' in last else last[:-1]
    lines[-1] = last.rstrip(' ,.;:') + '…'
    return font, step, lines


def fit_note(draw, text):
    """
    The font, line step and lines for the copyright line: all of it, never cut,
    since a licence requires the whole notice. A long one gets a smaller size,
    and the verse above gives up the room it takes.
    """
    if not text:
        return None, 0, []
    for size, step in NOTE_SIZES:
        font = _font('Inter-Medium', size)
        lines = _wrap(draw, text, font, WIDTH - 2 * PAD - 120)
        if len(lines) <= 3:
            break
    return font, step, lines


def render(text, reference, translation_code, copyright_line=''):
    """The card as JPEG bytes."""
    from PIL import Image, ImageDraw

    image = Image.new('RGB', (WIDTH, HEIGHT), AMBER)
    draw = ImageDraw.Draw(image)

    # Top: our name, in the ink pill the website puts above every heading.
    label_font = _font('Inter-ExtraBold', 22)
    label = 'FAITH TRIBE · BIBLE'
    label_w = draw.textlength(label, font=label_font)
    draw.rounded_rectangle(
        (PAD, PAD - 8, PAD + label_w + 40, PAD + 38), radius=23, fill=INK)
    draw.text((PAD + 20, PAD + 15), label, font=label_font, fill=ON_INK, anchor='lm')

    # Bottom: reference and translation, the copyright line under them.
    small, note_step, note_lines = fit_note(draw, copyright_line)
    bottom = HEIGHT - PAD + 8 - len(note_lines) * note_step
    ref_font = _font('Inter-ExtraBold', 34)
    ref_text = f'{reference} · {translation_code}' if translation_code else reference
    draw.text((PAD, bottom), ref_text, font=ref_font, fill=INK, anchor='ls')
    for i, line in enumerate(note_lines):
        draw.text((PAD, bottom + 4 + (i + 1) * note_step), line, font=small, fill=SOFT_INK, anchor='ls')

    # The logo, bottom right: the round badge, cut from its square.
    if LOGO.exists():
        size = 112
        logo = Image.open(LOGO).convert('RGBA').resize((size, size), Image.LANCZOS)
        image.paste(logo, (WIDTH - PAD - size, HEIGHT - PAD - size + 24), logo)

    # The verse, filling the space between.
    top = PAD + 74
    box_bottom = bottom - 64
    if box_bottom - top < MIN_VERSE_BOX:
        # A card that clips a licence's notice must not be drawn at all. The
        # notice is a free-text field, so this is reachable in principle.
        raise NoticeTooLong(f'{len(note_lines)} lines of notice leave no room for the verse')
    font, step, lines = _fit_verse(draw, text, WIDTH - 2 * PAD, box_bottom - top)
    y = top + (box_bottom - top - len(lines) * step) // 2
    for line in lines:
        draw.text((PAD, y + step // 2), line, font=font, fill=INK, anchor='lm')
        y += step

    out = io.BytesIO()
    image.save(out, 'JPEG', quality=86, optimize=True, progressive=True)
    return out.getvalue()
