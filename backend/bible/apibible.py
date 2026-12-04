"""
Licensed translations through API.Bible (American Bible Society; docs.api.bible).

The second licensed source beside YouVersion (`bible/youversion.py`), for
versions YouVersion does not offer to outside apps: NLT, NKJV and The Message.
A `BibleTranslation` with `source_type=REMOTE`, `remote_provider=api_bible` and
`remote_id` set (API.Bible's Bible id, e.g. '6f11a7de016f942e-01') is read
chapter by chapter from `https://rest.api.bible/v1`, with the key in
`settings.API_BIBLE_KEY`. Which Bibles the key may read is set on the plan at
api.bible (the free Starter plan: three copyrighted Bibles, 5,000 calls a
month, non-commercial, up to 1,000 end users).

Fair use (FUMS): every response carries `meta.fumsToken`, and a *web* page that
shows the text must report it to fums.api.bible (docs.api.bible/guides/fair-use;
an app from the app stores with no web side is exempt). The token is cached
with the chapter and handed to the reader, which reports it on the web.

Chapters are cached on the server for a week: fewer calls against the monthly
allowance, well inside API.Bible's 30-day limit on keeping text. Never written to
the database or a phone. Failures other than "not in this translation" raise
`youversion.Unavailable`, so the reader's "try again" handling covers both
sources.
"""
import html
import logging
import re

import requests
from django.conf import settings
from django.core.cache import cache

from .youversion import Unavailable, usfm_book

logger = logging.getLogger(__name__)

API = 'https://rest.api.bible/v1'
TIMEOUT = 8
CACHE_SECONDS = 60 * 60 * 24 * 7
# Bump when the cached shape changes, so old entries are not read as new.
CACHE_VERSION = 1

# The verse number API.Bible puts before each verse:
#   <span data-number="16" data-sid="JHN 3:16" class="v">16</span>
# or a joined block, which The Message has often: data-number="1-2". The
# Message also splits a verse between blocks: "27-29a" then "29b-30" (the first
# and second halves of 29), so a letter may follow either number.
_VERSE_MARK = re.compile(r'<span\b[^>]*\bclass="v"[^>]*>.*?</span>', re.S)
_NUMBER = re.compile(r'\bdata-number="(\d+)[a-z]?(?:-(\d+)[a-z]?)?"')
_NOTE = re.compile(r'<span\b[^>]*\bclass="f"[^>]*>.*?</span>', re.S)
# A paragraph or poetry line (<p class="q1">) separates words. An inline span
# (the divine name, words of Jesus, italics) goes without a space, or
# "<span class="nd">Lord</span>." would read "Lord .", except between two
# letters: NKJV sets its supplied words as spans right against the word before
# ("Blessed</span><span class="wj"><span class="it">are"), with no space.
_BLOCK = re.compile(r'</?(?:p|div|br|li|h\d)\b[^>]*>', re.I)
_TAG = re.compile(r'(?:<[^>]+>)+')
_SPACE = re.compile(r'\s+')


def _plain(fragment):
    text = _BLOCK.sub(' ', fragment)
    text = _TAG.sub(
        lambda m: ' ' if (m.start() and m.end() < len(text)
                          and text[m.start() - 1].isalnum() and text[m.end()].isalnum()) else '',
        text,
    )
    return _SPACE.sub(' ', html.unescape(text)).strip()


def configured():
    return bool(getattr(settings, 'API_BIBLE_KEY', ''))


def split_verses(content):
    """
    `[(number, last, text), ...]` from a chapter's HTML, in order, as
    `youversion.split_verses` gives them: `last` is the end of a joined block.
    """
    content = _NOTE.sub('', content)
    marks = list(_VERSE_MARK.finditer(content))
    verses = []
    for i, mark in enumerate(marks):
        found = _NUMBER.search(mark.group(0))
        if not found:
            continue
        number = int(found.group(1))
        last = max(number, int(found.group(2))) if found.group(2) else number
        end = marks[i + 1].start() if i + 1 < len(marks) else len(content)
        text = _plain(content[mark.end():end])
        if verses and verses[-1][0] == number:
            verses[-1] = (number, max(last, verses[-1][1]), f'{verses[-1][2]} {text}'.strip())
        elif text:
            verses.append((number, last, text))
    return verses


def chapter(remote_id, book_osis, chapter_number):
    """
    `(verses, fums_token)` for one chapter: the verses as `split_verses` gives
    them, and the token the web reader reports when it shows them.

    `([], None)` when the Bible has no such book or chapter.
    """
    book = usfm_book(book_osis)
    if not book or not remote_id:
        return [], None
    key = f'apib:{CACHE_VERSION}:{remote_id}:{book}.{chapter_number}'
    cached = cache.get(key)
    if cached is not None:
        return [tuple(v) for v in cached['verses']], cached['fums']
    if not configured():
        raise Unavailable('No API.Bible key is set (API_BIBLE_KEY).')

    try:
        response = requests.get(
            f'{API}/bibles/{remote_id}/chapters/{book}.{chapter_number}',
            params={
                'content-type': 'html',
                'include-notes': 'false',
                'include-titles': 'false',
                'include-chapter-numbers': 'false',
                'include-verse-numbers': 'true',
                'include-verse-spans': 'false',
                'fums-version': '3',
            },
            headers={'api-key': settings.API_BIBLE_KEY, 'Accept': 'application/json'},
            timeout=TIMEOUT,
        )
    except requests.RequestException as exc:
        logger.warning('[API.Bible] %s %s.%s: %s', remote_id, book, chapter_number, exc)
        raise Unavailable('API.Bible could not be reached.') from exc

    if response.status_code in (400, 404):
        # API.Bible answers 400 for a chapter id the Bible does not have.
        verses, fums = [], None
    elif response.status_code == 200:
        try:
            body = response.json()
            verses = split_verses((body.get('data') or {}).get('content') or '')
            fums = (body.get('meta') or {}).get('fumsToken')
        except ValueError as exc:
            raise Unavailable('API.Bible sent something that was not a chapter.') from exc
    else:
        # 401/403: the key, or a Bible not on the plan. 429: the monthly calls
        # are used up. 5xx: their outage.
        logger.warning('[API.Bible] %s %s.%s answered %s',
                       remote_id, book, chapter_number, response.status_code)
        raise Unavailable(f'API.Bible answered {response.status_code}.')

    cache.set(key, {'verses': verses, 'fums': fums}, CACHE_SECONDS)
    return verses, fums
