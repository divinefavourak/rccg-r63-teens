"""
The page behind a shared verse link, and the verse card it shows as a preview.

A verse shared from the app reads `thefaithtribe.live/bible/Hab/2?verse=3&t=NKJV`.
The website (frontend/vercel.json) hands that address to the page here, which
does what `events/share_views.py` does for an event:

- A chat app's preview fetcher runs no script and reads the og: tags: the
  reference as the title, the verse as the line under it, and the verse card
  (`share_card.py`) as the picture.
- A person is sent on to the reader at that verse: in the Android app where it
  is installed, otherwise in the web app.

Before this the website had no page at that address, so the link opened "page
not found" and its preview was the site's photo.

Plain Django views rather than DRF: they answer preview fetchers and browsers,
with HTML and a JPEG, and need no login.
"""
import logging
from urllib.parse import quote, urlencode

from django.conf import settings
from django.core.cache import cache
from django.http import Http404, HttpResponse, HttpResponseRedirect
from django.shortcuts import render
from django.views import View
from rest_framework.throttling import SimpleRateThrottle

from events.share import api_base

from . import canon, services, share_card, sharing
from .youversion import Unavailable

logger = logging.getLogger(__name__)

# A verse does not change; the hour is for a translation switched off or on.
_PAGE_CACHE = 'public, max-age=3600'
_CARD_CACHE = 'public, max-age=86400'
CARD_CACHE_SECONDS = 60 * 60 * 24

# A link to a whole chapter previews its opening verses, not all of it.
CHAPTER_PREVIEW_VERSES = 3


def _int(value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _payload(translation, osis, chapter, start, end):
    """
    `share_payload` within this translation's own verse cap (a link may ask for
    more than may be shown), or None when the words cannot be had.
    """
    cap = translation.max_consecutive_verses
    if cap and end and end - start + 1 > cap:
        end = start + cap - 1
    try:
        return sharing.share_payload(translation, osis, chapter, start, end)
    except (Unavailable, LookupError, sharing.ShareLimitExceeded):
        return None


class _ShareThrottle(SimpleRateThrottle):
    """
    Per address, for a passage in a licensed translation. These are plain
    Django views, outside DRF's anonymous limit, and a licensed chapter not yet
    cached is a call against the provider's shared monthly quota. A
    self-hosted translation is read from our own database and is not limited,
    so a verse going round a WhatsApp group is never turned away.
    """

    scope = 'bible_share'
    rate = '60/min'

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}


def _licensed(translation):
    """Read from a provider (and its quota) rather than our own database."""
    return services.is_remote(translation)


def _limited(request, book, chapter):
    """A 429 when this address has asked for too many licensed passages, else None."""
    asked = request.GET.get('t') or request.GET.get('translation')
    translation = services.resolve_translation(asked) if asked else None
    if translation is None or not _licensed(translation):
        return None
    throttle = _ShareThrottle()
    if throttle.allow_request(request, None):
        return None
    response = HttpResponse('Too many requests. Try again in a minute.',
                            status=429, content_type='text/plain')
    wait = throttle.wait()
    if wait:
        response['Retry-After'] = str(int(wait) + 1)
    return response


class _Passage:
    """What a share link names, read from its address. `payload` is None when it cannot be shown."""

    def __init__(self, request, book, chapter):
        self.osis = canon.canonical_osis(book)
        self.chapter = _int(chapter)
        self.verse = _int(request.GET.get('verse'))
        self.end = _int(request.GET.get('end'))
        if self.verse and self.end and self.end < self.verse:
            self.end = None
        asked = request.GET.get('t') or request.GET.get('translation')
        self.translation = services.resolve_translation(asked)
        self.payload = None
        if self.osis and self.chapter and self.translation:
            self.payload = self._read()

    def _read(self):
        start, end = self.verse, self.end
        if not start:
            start, end = 1, CHAPTER_PREVIEW_VERSES
        payload = _payload(self.translation, self.osis, self.chapter, start, end)
        if payload is not None:
            return payload
        # A licensed translation that cannot be read right now: the default's
        # words are better than no preview at all.
        fallback = services.default_translation()
        if fallback and fallback.pk != self.translation.pk:
            payload = _payload(fallback, self.osis, self.chapter, start, end)
            if payload is not None:
                self.translation = fallback
            return payload
        return None

    @property
    def title(self):
        """"Habakkuk 2:3", or "Habakkuk 2" for a link to the whole chapter."""
        if self.verse:
            return self.payload['reference']
        return f'{self.payload["verses"][0].chapter.book.name} {self.chapter}'

    def reader_query(self):
        """The reader's own parameters (mobile/app/(tabs)/bible.tsx)."""
        query = {'book': self.osis, 'chapter': self.chapter}
        if self.verse:
            query['verse'] = self.verse
            if self.end and self.end != self.verse:
                query['to'] = self.end
        if self.translation:
            query['translation'] = self.translation.code
        return urlencode(query)

    def card_url(self, request):
        query = {}
        if self.verse:
            query['verse'] = self.verse
            if self.end and self.end != self.verse:
                query['end'] = self.end
        query['t'] = self.translation.code
        return (
            f'{api_base(request)}/api/v1/bible/share/{quote(self.osis)}/{self.chapter}/card.jpg'
            f'?{urlencode(query)}'
        )


def _site_card_url():
    """The site-wide preview card (frontend/public/og-image.jpg)."""
    base = (settings.FRONTEND_URL or 'https://www.thefaithtribe.live').rstrip('/')
    return f'{base}/og-image.jpg?v=2'


def _web_url(query):
    return f'{settings.WEB_APP_URL}/bible' + (f'?{query}' if query else '')


def _intent_url(query):
    """The Android app at the verse; Chrome opens `browser_fallback_url` where it is not installed."""
    fallback = quote(_web_url(query), safe='')
    return (
        f'intent://bible?{query}#Intent;scheme={settings.MOBILE_APP_SCHEME};'
        f'package={settings.ANDROID_APP_PACKAGE};S.browser_fallback_url={fallback};end'
    )


class VerseSharePageView(View):
    """`/bible/share/<book>/<chapter>/?verse=&end=&t=`: what a shared verse link opens."""

    def get(self, request, book, chapter):
        limited = _limited(request, book, chapter)
        if limited:
            return limited
        passage = _Passage(request, book, chapter)
        if passage.payload is None:
            # Still somewhere to go: the reader, at the chapter when it exists.
            query = urlencode({'book': passage.osis, 'chapter': passage.chapter}) \
                if passage.osis and passage.chapter else ''
            return render(request, 'bible/share.html', {
                'missing': True,
                'web_url': _web_url(query),
            }, status=404)

        payload = passage.payload
        query = passage.reader_query()
        response = render(request, 'bible/share.html', {
            'title': passage.title,
            'translation': passage.translation,
            'text': payload['text'],
            'summary': _cut(payload['text'], 200),
            'copyright': payload['attribution'] if payload['attribution_required'] else '',
            'share_url': sharing.deep_link(
                passage.osis, passage.chapter, passage.verse, passage.end, passage.translation.code),
            'image': passage.card_url(request),
            'web_url': _web_url(query),
            'intent_url': _intent_url(query),
            # API.Bible's fair-use report, for a web page that shows its text.
            'fums_token': getattr(payload['verses'], 'fums_token', None),
        })
        response['Cache-Control'] = _PAGE_CACHE
        return response


class VerseShareCardView(View):
    """`/bible/share/<book>/<chapter>/card.jpg`: the verse as a picture."""

    def get(self, request, book, chapter):
        # Keyed by the address asked for, so a card already drawn is served
        # without reading the passage (or counting against the limit) again.
        key = 'bible:share-card:v2:' + ':'.join(str(part).lower() for part in (
            request.GET.get('t') or request.GET.get('translation') or '',
            book, chapter, request.GET.get('verse') or '', request.GET.get('end') or '',
        ))
        data = cache.get(key)
        if data is None:
            limited = _limited(request, book, chapter)
            if limited:
                return limited
            passage = _Passage(request, book, chapter)
            if passage.payload is None:
                raise Http404
            payload = passage.payload
            try:
                data = share_card.render(
                    payload['text'],
                    payload['reference'],
                    passage.translation.code,
                    payload['attribution'] if payload['attribution_required'] else '',
                )
            except share_card.NoticeTooLong:
                # Never a card that cuts a licence's notice: the site's own card
                # instead. The page itself still prints the notice whole.
                return HttpResponseRedirect(_site_card_url())
            except Exception:
                logger.exception('Could not draw the share card for %s', key)
                raise Http404
            cache.set(key, data, CARD_CACHE_SECONDS)
        response = HttpResponse(data, content_type='image/jpeg')
        response['Cache-Control'] = _CARD_CACHE
        return response


def _cut(text, limit):
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(' ', 1)[0].rstrip(',.;:!?-') + '…'
