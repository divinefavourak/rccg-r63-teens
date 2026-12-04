"""
Bible API.

Scripture endpoints are public and read-mostly; writes require `bible.manage`.
Personal-layer endpoints are owner-scoped twice over: `get_queryset` filters to
`request.user` (so a foreign object 404s rather than 403s, leaking nothing), and
`IsOwner` guards object access. Business logic lives in `bible.services`.
"""
import django_filters
from django.http import FileResponse
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.generics import RetrieveAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from identity.authorization import HasPermissionOrReadOnly, has_any_permission
from identity.permissions_registry import Perm

from . import apibible, packs, references, search, services, sharing, youversion
from .models import (
    BibleBook, BibleChapter, BibleTranslation, BibleVerse, Bookmark,
    Highlight, Note, ReadingHistory, ReadingProgress,
)
from .permissions import IsOwner
from .serializers import (
    BibleBookSerializer, BibleChapterDetailSerializer, BibleChapterSerializer,
    BibleTranslationSerializer, BibleVerseSerializer, BookmarkSerializer, PassageVerseSerializer,
    ContinueReadingSerializer, HighlightSerializer, NoteSerializer,
    ReadingHistorySerializer, ReadingProgressSerializer, RecordReadSerializer,
    ScriptureSearchGroupSerializer, VerseShareSerializer,
)


# ---------------------------------------------------------------------------
# Scripture — public read, `bible.manage` write
# ---------------------------------------------------------------------------

class BibleTranslationViewSet(viewsets.ModelViewSet):
    queryset = BibleTranslation.objects.all()
    serializer_class = BibleTranslationSerializer
    permission_classes = [HasPermissionOrReadOnly(Perm.BIBLE_MANAGE)]
    filterset_fields = ['language_code', 'is_active', 'is_offline_capable']
    search_fields = ['code', 'name', 'full_name']
    ordering = ['sort_order', 'code']

    def get_queryset(self):
        queryset = super().get_queryset()
        # Readers only ever see active translations; managers see everything,
        # including on reads — otherwise they could create a translation and
        # then be unable to read it back.
        if not has_any_permission(self.request.user, Perm.BIBLE_MANAGE):
            queryset = queryset.filter(is_active=True)
            # A licensed translation this server has no key to read would only
            # ever fail to open, so readers do not see it offered.
            for provider, source in (
                (BibleTranslation.RemoteProvider.YOUVERSION, youversion),
                (BibleTranslation.RemoteProvider.API_BIBLE, apibible),
            ):
                if not source.configured():
                    remote = queryset.filter(source_type=BibleTranslation.SourceType.REMOTE)
                    if provider == BibleTranslation.RemoteProvider.YOUVERSION:
                        # Blank is YouVersion (rows made before the field).
                        remote = remote.filter(remote_provider__in=('', provider))
                    else:
                        remote = remote.filter(remote_provider=provider)
                    queryset = queryset.exclude(pk__in=remote.values('pk'))
        return queryset

    @action(detail=False, methods=['get'], permission_classes=[AllowAny])
    def default(self, request):
        """The translation the reader opens by default."""
        translation = services.default_translation()
        if not translation:
            return Response(
                {'detail': 'No translation is available yet.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(BibleTranslationSerializer(translation).data)


class BibleBookViewSet(viewsets.ModelViewSet):
    queryset = BibleBook.objects.select_related('translation')
    serializer_class = BibleBookSerializer
    permission_classes = [HasPermissionOrReadOnly(Perm.BIBLE_MANAGE)]
    filterset_fields = ['translation', 'testament', 'osis_code']
    search_fields = ['name', 'abbreviation', 'osis_code']
    ordering = ['translation', 'book_number']

    def get_queryset(self):
        queryset = super().get_queryset()
        # `?translation=WEB` (code) is friendlier than a UUID for clients.
        code = self.request.query_params.get('translation_code')
        if code:
            queryset = queryset.filter(translation__code__iexact=code)
        return queryset

    @action(detail=True, methods=['get'], permission_classes=[AllowAny])
    def chapters(self, request, pk=None):
        book = self.get_object()
        chapters = book.chapters.select_related('book', 'book__translation').order_by('number')
        page = self.paginate_queryset(chapters)
        if page is not None:
            return self.get_paginated_response(
                BibleChapterSerializer(page, many=True).data
            )
        return Response(BibleChapterSerializer(chapters, many=True).data)


class BibleChapterViewSet(viewsets.ModelViewSet):
    queryset = BibleChapter.objects.select_related('book', 'book__translation')
    permission_classes = [HasPermissionOrReadOnly(Perm.BIBLE_MANAGE)]
    filterset_fields = ['book', 'number']
    ordering = ['book', 'number']

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return BibleChapterDetailSerializer
        return BibleChapterSerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action == 'retrieve':
            # One query for the chapter + one for its verses, never one per verse.
            queryset = queryset.prefetch_related('verses')
        return queryset


class BibleVerseViewSet(viewsets.ModelViewSet):
    queryset = BibleVerse.objects.select_related(
        'chapter', 'chapter__book', 'chapter__book__translation'
    )
    serializer_class = BibleVerseSerializer
    permission_classes = [HasPermissionOrReadOnly(Perm.BIBLE_MANAGE)]
    filterset_fields = ['chapter', 'number']
    ordering = ['chapter', 'number']
    # No `search_fields` here on purpose. DRF's SearchFilter would compile to an
    # unindexed ILIKE '%...%' over every verse in the Bible. Scripture search is
    # `/bible/search/` (see `bible/search.py`), which is full-text and indexed.


class ScriptureLookupView(APIView):
    """
    Resolve a reference: the `ScriptureRef` read path.

    Two input shapes, one output shape:

    * **Free text** — `?q=jn 3:16`, `?q=1 cor 13`, `?q=ps 23`. What the reader's
      search field and any content-side reference detection send. Parsed by
      `bible.references`, the one parser (`docs/08-bible-experience.md` §12).
    * **Structured** — `?book=John&chapter=3&start_verse=16`. What a caller that
      already holds an address sends (a devotional's stored anchor Scripture).

    Omitting `translation` uses the default. Omitting the verse numbers returns
    the whole chapter. An unimported passage yields an empty `verses` list, not a
    404 — the address is valid even before the text lands.
    """

    permission_classes = [AllowAny]

    def get(self, request, *args, **kwargs):
        translation = services.resolve_translation(request.query_params.get('translation'))
        if translation is None:
            return Response(
                {'detail': 'No translation is available yet.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        # A licensed translation has no books of its own: addresses are read
        # against the self-hosted text it borrows from (services.text_base).
        base = services.text_base(translation)
        query = (request.query_params.get('q') or '').strip()
        if query:
            parsed = references.parse_reference(query, base)
            if parsed is None:
                # Not a reference. A 404 would imply the passage is missing; this
                # is a shape problem, and the caller (search) needs to tell the two
                # apart so it can fall through to keyword search.
                return Response(
                    {'detail': f'{query!r} is not a Scripture reference.',
                     'parsed': False},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            book_osis = parsed['osis_code']
            book_name = parsed['book'].name
            chapter_number = parsed['chapter']
            start_verse = parsed['start_verse']
            end_verse = parsed['end_verse']
        else:
            book_osis = request.query_params.get('book')
            chapter = request.query_params.get('chapter')
            if not book_osis or not chapter:
                return Response(
                    {'detail': 'Provide either q, or book and chapter.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            try:
                chapter_number = int(chapter)
                start = request.query_params.get('start_verse')
                end = request.query_params.get('end_verse')
                start_verse = int(start) if start else None
                end_verse = int(end) if end else None
            except (TypeError, ValueError):
                return Response(
                    {'detail': 'chapter, start_verse and end_verse must be integers.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            resolved = references.resolve_book(base, book_osis)
            book_name = resolved.name if resolved else book_osis

        try:
            verses = services.passage(
                translation, book_osis, chapter_number, start_verse, end_verse)
        except youversion.Unavailable:
            return _licensed_unavailable(translation)
        return Response({
            'translation': BibleTranslationSerializer(translation).data,
            'book': book_osis,
            'book_name': book_name,
            'chapter': chapter_number,
            'start_verse': start_verse,
            'end_verse': end_verse,
            # The canonical rendering of the address — every surface that displays
            # a reference uses this, so they cannot drift apart.
            'reference': references.format_reference(
                book_name, chapter_number, start_verse, end_verse),
            'verses': PassageVerseSerializer(verses, many=True).data,
            # API.Bible's fair-use token: the web reader reports it when it shows
            # these verses (docs/08 §11). Null for every other source.
            'fums_token': getattr(verses, 'fums_token', None),
        })


def _licensed_unavailable(translation):
    """503 for a licensed text that cannot be read right now: try again, or switch."""
    return Response(
        {'detail': f'{translation.code} could not be loaded just now. Try again, '
                   'or switch to a translation kept on this phone.',
         'licensed_unavailable': True},
        status=status.HTTP_503_SERVICE_UNAVAILABLE,
    )


class TranslationPackView(APIView):
    """
    A whole translation in one download, for keeping on a phone.

    `GET /bible/pack/?translation=WEB`

    One request, served from a file that is built once (see `bible/packs.py` for
    why and for the shape). Public, like the rest of Scripture: a guest may read
    the Bible, so a guest may keep it.

    **Only translations whose licence allows it.** Offline storage is the thing
    licensed translations most often restrict, so `is_offline_capable` is checked
    here, on the server, and a refusal is a 403 with the reason.
    """

    permission_classes = [AllowAny]

    def get(self, request, *args, **kwargs):
        translation = services.resolve_translation(request.query_params.get('translation'))
        if translation is None:
            return Response(
                {'detail': 'No translation is available yet.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        if not translation.is_offline_capable:
            return Response(
                {'detail': f'{translation.code} may be read here, but its licence does '
                           'not allow keeping it on a device.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        path = packs.ensure(translation)
        response = FileResponse(open(path, 'rb'), content_type='application/json')
        # The text can change (a re-import), so a day, not for ever.
        response['Cache-Control'] = 'public, max-age=86400'
        return response


class ScriptureSearchView(APIView):
    """
    Scripture search — one field, two behaviours (`docs/08-bible-experience.md` §4).

    `GET /bible/search/?q=...&translation=WEB&testament=new&book=John&limit=50`

    The response's `kind` tells the client which it got:

    * `reference` — the query was an address ("jn 3:16"); `verses` is the passage.
      The client opens the reader there rather than rendering a result list.
    * `keyword`  — `results` is a list of `{book, verses}` groups, best match first.

    Public: reading Scripture never requires an account.
    """

    permission_classes = [AllowAny]

    def get(self, request, *args, **kwargs):
        query = (request.query_params.get('q') or '').strip()
        if not query:
            return Response(
                {'detail': 'q is required.'}, status=status.HTTP_400_BAD_REQUEST,
            )

        translation = services.resolve_translation(request.query_params.get('translation'))
        if translation is None:
            return Response(
                {'detail': 'No translation is available yet.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        try:
            limit = int(request.query_params.get('limit', search.DEFAULT_LIMIT))
        except (TypeError, ValueError):
            return Response(
                {'detail': 'limit must be an integer.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Licensed text cannot be indexed here, so a keyword search runs in the
        # self-hosted text and says so (`translation` in the answer is that one).
        remote = translation if services.is_remote(translation) else None
        if remote:
            translation = services.text_base(remote)
        kind, payload = search.search(
            translation,
            query,
            testament=request.query_params.get('testament'),
            book_osis=request.query_params.get('book'),
            limit=limit,
        )

        body = {
            'query': query,
            'kind': kind,
            'translation': BibleTranslationSerializer(translation).data,
        }
        if kind == 'reference':
            parsed = payload['parsed']
            body['reference'] = references.format_reference(
                parsed['book'].name, parsed['chapter'],
                parsed['start_verse'], parsed['end_verse'],
            )
            body['book'] = parsed['osis_code']
            body['chapter'] = parsed['chapter']
            verses = payload['verses']
            if remote:
                try:
                    verses = services.passage(
                        remote, parsed['osis_code'], parsed['chapter'],
                        parsed['start_verse'], parsed['end_verse'])
                    body['translation'] = BibleTranslationSerializer(remote).data
                except youversion.Unavailable:
                    # The answer stays the base's (and `translation` says so). The
                    # search screen only takes the address from it; the reader then
                    # asks for the licensed chapter itself and, if YouVersion is
                    # still out, says so with Try again, rather than this
                    # silently switching the reader to another translation.
                    pass
            body['verses'] = PassageVerseSerializer(verses, many=True).data
            body['fums_token'] = getattr(verses, 'fums_token', None)
        else:
            body['results'] = ScriptureSearchGroupSerializer(payload, many=True).data
            body['total'] = sum(len(group['verses']) for group in payload)
        return Response(body)


class VerseShareView(APIView):
    """
    The share payload for a passage (`docs/08-bible-experience.md` §3).

    `GET /bible/share/?q=John 3:16&translation=WEB`
    `GET /bible/share/?book=John&chapter=3&start_verse=16&end_verse=18`

    Returns the licence-correct content — text, canonical reference, required
    attribution, and a deep link back into the reader — for the client to compose
    into a share card. The backend owns what is legal to display; the client owns
    how it looks.

    Public: a verse card is how someone who has never heard of us first meets the
    product.
    """

    permission_classes = [AllowAny]

    def get(self, request, *args, **kwargs):
        translation = services.resolve_translation(request.query_params.get('translation'))
        if translation is None:
            return Response(
                {'detail': 'No translation is available yet.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        query = (request.query_params.get('q') or '').strip()
        if query:
            parsed = references.parse_reference(query, services.text_base(translation))
            if parsed is None:
                return Response(
                    {'detail': f'{query!r} is not a Scripture reference.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            book_osis = parsed['osis_code']
            chapter = parsed['chapter']
            start_verse, end_verse = parsed['start_verse'], parsed['end_verse']
        else:
            book_osis = request.query_params.get('book')
            try:
                chapter = int(request.query_params['chapter'])
                start = request.query_params.get('start_verse')
                end = request.query_params.get('end_verse')
                start_verse = int(start) if start else None
                end_verse = int(end) if end else None
            except (KeyError, TypeError, ValueError):
                return Response(
                    {'detail': 'Provide either q, or book and an integer chapter.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if not book_osis:
                return Response(
                    {'detail': 'Provide either q, or book and chapter.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        try:
            payload = sharing.share_payload(
                translation, book_osis, chapter, start_verse, end_verse,
            )
        except sharing.ShareLimitExceeded as exc:
            # 403, not 400: the request is well-formed, we are simply not licensed
            # to serve that much of this translation at once.
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except youversion.Unavailable:
            return _licensed_unavailable(translation)
        except LookupError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_404_NOT_FOUND)

        return Response(VerseShareSerializer(payload).data)


# ---------------------------------------------------------------------------
# Personal layer — owner-only
# ---------------------------------------------------------------------------

class OwnedViewSetMixin:
    """Scopes every queryset to the requester and stamps ownership on create."""

    permission_classes = [IsAuthenticated, IsOwner]

    def get_queryset(self):
        return super().get_queryset().filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class BookmarkViewSet(OwnedViewSetMixin,
                      mixins.CreateModelMixin,
                      mixins.ListModelMixin,
                      mixins.RetrieveModelMixin,
                      mixins.DestroyModelMixin,
                      viewsets.GenericViewSet):
    """
    A bookmark has no mutable field — you either have one or you don't — so it is
    created and destroyed, never updated.
    """

    queryset = Bookmark.objects.select_related(
        'verse__chapter__book__translation', 'chapter__book__translation'
    )
    serializer_class = BookmarkSerializer
    ordering = ['-created_at']


class HighlightFilter(django_filters.FilterSet):
    """`?chapter=<id>` reads as the reader thinks: the highlights on this page."""

    chapter = django_filters.UUIDFilter(field_name='verse__chapter')

    class Meta:
        model = Highlight
        fields = ['color', 'verse', 'chapter']


class HighlightViewSet(OwnedViewSetMixin, viewsets.ModelViewSet):
    queryset = Highlight.objects.select_related('verse__chapter__book__translation')
    serializer_class = HighlightSerializer
    # `chapter` is what the reader asks for: the highlights on the page it has
    # open, one small request, rather than every highlight the teen has made.
    filterset_class = HighlightFilter
    ordering = ['-created_at']


class NoteViewSet(OwnedViewSetMixin, viewsets.ModelViewSet):
    queryset = Note.objects.select_related('verse__chapter__book__translation')
    serializer_class = NoteSerializer
    filterset_fields = ['verse']
    ordering = ['-updated_at']


class ReadingProgressViewSet(OwnedViewSetMixin, viewsets.ReadOnlyModelViewSet):
    queryset = ReadingProgress.objects.select_related('chapter__book__translation')
    serializer_class = ReadingProgressSerializer
    filterset_fields = ['is_completed']
    ordering = ['-updated_at']


class ReadingHistoryViewSet(OwnedViewSetMixin, viewsets.ReadOnlyModelViewSet):
    """
    Read-only: history is an append-only stream written through `record`, never
    edited. It is the substrate a future streak engine folds over.
    """

    queryset = ReadingHistory.objects.select_related('chapter__book__translation')
    serializer_class = ReadingHistorySerializer
    ordering = ['-read_at']

    @action(detail=False, methods=['post'])
    def record(self, request):
        """Record a chapter read; updates progress and continue-reading too."""
        serializer = RecordReadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        history = services.record_chapter_read(
            user=request.user,
            chapter=serializer.validated_data['chapter'],
            furthest_verse_number=serializer.validated_data.get('furthest_verse_number'),
            completed=serializer.validated_data.get('completed', False),
        )
        return Response(
            ReadingHistorySerializer(history).data, status=status.HTTP_201_CREATED
        )


class ContinueReadingView(RetrieveAPIView):
    """The single resumable position — the Today screen's Continue Reading card."""

    serializer_class = ContinueReadingSerializer
    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        position = services.get_continue_reading(request.user)
        if position is None:
            return Response(
                {'detail': 'Nothing to continue yet.'}, status=status.HTTP_404_NOT_FOUND
            )
        return Response(ContinueReadingSerializer(position).data)
