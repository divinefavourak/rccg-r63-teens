"""
Licensed translations through the YouVersion Platform (`docs/08-bible-experience.md` §10–11).

NIV, AMP, NASB and TPT are not ours to store. A `BibleTranslation` with
`source_type=REMOTE` and `remote_id` set (YouVersion's version id, e.g. '111')
is read chapter by chapter from `https://api.youversion.com/v1`, with the app
key in `settings.YVP_APP_KEY`. Which versions the key may read is decided on
platform.youversion.com, where a licence is accepted per version.

What this module does and does not do:

* A chapter is fetched as HTML and split into verses on YouVersion's verse
  markers (`<span class="yv-v" v="16">`). Headings and notes are left out, as
  they are for the self-hosted texts.
* Chapters are cached on the server for a day, which YouVersion's docs ask for
  (rate limits are per key), and never written to the database or a phone: the
  licence terms for keeping licensed text are not settled, so the app reads these
  translations online only.
* Every failure that is not "this book is not in this translation" raises
  `Unavailable`, so the reader can say "try again" rather than "not here".
"""
import html
import logging
import re

import requests
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

API = 'https://api.youversion.com/v1'
TIMEOUT = 8
CACHE_SECONDS = 60 * 60 * 24
# Bump when the cached shape changes, so old entries are not read as new.
CACHE_VERSION = 2

# OSIS codes (bible/canon.py) to the USFM codes YouVersion addresses books by.
USFM = {
    'Gen': 'GEN', 'Exod': 'EXO', 'Lev': 'LEV', 'Num': 'NUM', 'Deut': 'DEU',
    'Josh': 'JOS', 'Judg': 'JDG', 'Ruth': 'RUT', '1Sam': '1SA', '2Sam': '2SA',
    '1Kgs': '1KI', '2Kgs': '2KI', '1Chr': '1CH', '2Chr': '2CH', 'Ezra': 'EZR',
    'Neh': 'NEH', 'Esth': 'EST', 'Job': 'JOB', 'Ps': 'PSA', 'Prov': 'PRO',
    'Eccl': 'ECC', 'Song': 'SNG', 'Isa': 'ISA', 'Jer': 'JER', 'Lam': 'LAM',
    'Ezek': 'EZK', 'Dan': 'DAN', 'Hos': 'HOS', 'Joel': 'JOL', 'Amos': 'AMO',
    'Obad': 'OBA', 'Jonah': 'JON', 'Mic': 'MIC', 'Nah': 'NAM', 'Hab': 'HAB',
    'Zeph': 'ZEP', 'Hag': 'HAG', 'Zech': 'ZEC', 'Mal': 'MAL',
    'Matt': 'MAT', 'Mark': 'MRK', 'Luke': 'LUK', 'John': 'JHN', 'Acts': 'ACT',
    'Rom': 'ROM', '1Cor': '1CO', '2Cor': '2CO', 'Gal': 'GAL', 'Eph': 'EPH',
    'Phil': 'PHP', 'Col': 'COL', '1Thess': '1TH', '2Thess': '2TH', '1Tim': '1TI',
    '2Tim': '2TI', 'Titus': 'TIT', 'Phlm': 'PHM', 'Heb': 'HEB', 'Jas': 'JAS',
    '1Pet': '1PE', '2Pet': '2PE', '1John': '1JN', '2John': '2JN', '3John': '3JN',
    'Jude': 'JUD', 'Rev': 'REV',
}
_USFM_BY_LOWER = {osis.lower(): code for osis, code in USFM.items()}

# The empty anchor YouVersion puts before each verse: `v="16"`. Where a
# translation joins verses into one block (TPT does, often), the end comes as
# `ev="27" v="26"`, attributes in either order, or as a range `v="26-27"`.
_VERSE_MARK = re.compile(r'<span class="yv-v"([^>]*)>\s*</span>')
_V = re.compile(r'(?<![\w-])v="(\d+)(?:-(\d+))?')
_EV = re.compile(r'(?<![\w-])ev="(\d+)"')
_LABEL = re.compile(r'<span class="yv-vlbl">.*?</span>', re.S)
_NOTE = re.compile(r'<span class="yv-n[^"]*".*?</span>\s*</span>', re.S)
_TAG = re.compile(r'<[^>]+>')
_SPACE = re.compile(r'\s+')


class Unavailable(Exception):
    """YouVersion could not give us the chapter (key, licence, limit or outage)."""


def configured():
    return bool(getattr(settings, 'YVP_APP_KEY', ''))


def usfm_book(book_osis):
    return _USFM_BY_LOWER.get((book_osis or '').lower())


def split_verses(content):
    """
    `[(number, last, text), ...]` from a chapter's HTML, in order.

    `last` is the final verse a block covers: the same as `number`, except
    where a translation joins verses (v="25-27" gives 25, 27), so a request
    for verse 26 can still find its text. Text before the first verse marker
    (a heading) is dropped. Paragraph and poetry-line breaks become spaces, as
    in the self-hosted texts.
    """
    content = _NOTE.sub('', content)
    parts = _VERSE_MARK.split(content)
    verses = []
    # parts = [before, attributes1, text1, attributes2, text2, ...]
    for i in range(1, len(parts) - 1, 2):
        v = _V.search(parts[i])
        if not v:
            continue
        number = int(v.group(1))
        ev = _EV.search(parts[i])
        end = int(ev.group(1)) if ev else int(v.group(2)) if v.group(2) else number
        last = max(number, end)
        text = _LABEL.sub('', parts[i + 1])
        text = html.unescape(_TAG.sub(' ', text))
        text = _SPACE.sub(' ', text).strip()
        if verses and verses[-1][0] == number:
            # The same verse split across a paragraph break: join it up.
            verses[-1] = (number, max(last, verses[-1][1]), f'{verses[-1][2]} {text}'.strip())
        elif text:
            verses.append((number, last, text))
    return verses


def chapter(remote_id, book_osis, chapter_number):
    """
    The verses of one chapter, `[(number, last, text), ...]` (see `split_verses`).

    `[]` when the translation has no such book or chapter (TPT has only some of
    the Old Testament): that is "not in this translation", not a failure.
    """
    book = usfm_book(book_osis)
    if not book or not remote_id:
        return []
    key = f'yvp:{CACHE_VERSION}:{remote_id}:{book}.{chapter_number}'
    cached = cache.get(key)
    if cached is not None:
        return [tuple(v) for v in cached]
    if not configured():
        raise Unavailable('No YouVersion app key is set (YVP_APP_KEY).')

    try:
        response = requests.get(
            f'{API}/bibles/{remote_id}/passages/{book}.{chapter_number}',
            params={'format': 'html', 'include_headings': 'false', 'include_notes': 'false'},
            headers={'X-YVP-App-Key': settings.YVP_APP_KEY, 'Accept': 'application/json'},
            timeout=TIMEOUT,
        )
    except requests.RequestException as exc:
        logger.warning('[YouVersion] %s %s.%s: %s', remote_id, book, chapter_number, exc)
        raise Unavailable('YouVersion could not be reached.') from exc

    if response.status_code == 404:
        verses = []
    elif response.status_code == 200:
        try:
            verses = split_verses(response.json().get('content') or '')
        except ValueError as exc:
            raise Unavailable('YouVersion sent something that was not a chapter.') from exc
    else:
        # 401/403: the key, or a licence not accepted for this version. 429: the
        # rate limit. 5xx: their outage. None of these is the reader's fault.
        logger.warning('[YouVersion] %s %s.%s answered %s',
                       remote_id, book, chapter_number, response.status_code)
        raise Unavailable(f'YouVersion answered {response.status_code}.')

    cache.set(key, verses, CACHE_SECONDS)
    return verses
