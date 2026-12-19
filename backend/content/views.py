"""
Views for the content app (devotionals, manuals, articles).
"""
from django.db import models, transaction
from rest_framework import viewsets, generics, status, permissions
from rest_framework.decorators import action
from rest_framework.response import Response
from django.utils import timezone
from django.db.models import Count, Q
from django.db.models.functions import Greatest
from datetime import date, timedelta
import time

from common.dates import app_today

from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from identity.authorization import HasPermission, HasPermissionOrReadOnly, has_any_permission
from identity.permissions_registry import Perm
from common.view_counts import count_view
from .models import (
    Article, Devotional, DiscussionQuestion, Manual, ManualSeries, MemoryVerse,
    ScriptureReference, UserLikeLog, UserReadLog,
)
from .review_views import ReviewWorkflowMixin
from .services import calendar as calendar_service
from .services import daily, review
from .serializers import (
    DevotionalListSerializer,
    DevotionalDetailSerializer,
    DevotionalCreateUpdateSerializer,
    DiscussionQuestionSerializer,
    MemoryVerseSerializer,
    ScriptureReferenceSerializer,
    ManualSeriesListSerializer,
    ManualSeriesDetailSerializer,
    ManualListSerializer,
    ManualDetailSerializer,
    ManualCreateUpdateSerializer,
    ManualTeacherDetailSerializer,
    ArticleListSerializer,
    ArticleDetailSerializer,
)


def can_manage_content(user):
    """Whoever may edit devotionals may also see them before they are published."""
    return has_any_permission(user, Perm.CONTENT_MANAGE)


def get_age_group_filter(user):
    """
    Returns a Q filter for age-group-targeted content.
    Empty target_age_groups means show to all.
    Admins and coordinators always see everything.
    Teachers see content for their assigned age groups.
    """
    from django.db.models import Q
    if not user or not user.is_authenticated:
        return Q(target_age_groups=[]) | Q(target_age_groups__isnull=True)
    # Leaders who can view all content (admins/coordinators via content.view).
    if has_any_permission(user, Perm.CONTENT_VIEW):
        return Q()  # no filter — see all
    if hasattr(user, 'teacher_profile'):
        try:
            age_groups = user.teacher_profile.assigned_age_groups or []
        except Exception:
            age_groups = []
        q = Q(target_age_groups=[])
        for ag in age_groups:
            q |= Q(target_age_groups__contains=ag)
        return q
    # Regular users — filter by their age group
    try:
        age_group = user.teen_profile.age_group
    except Exception:
        return Q(target_age_groups=[])
    return Q(target_age_groups=[]) | Q(target_age_groups__contains=age_group)



def _total_read(user):
    """Devotionals read: the profile's counter, or the read log without a profile."""
    try:
        return user.teen_profile.devotionals_read_count
    except Exception:
        return UserReadLog.objects.filter(user=user).count()

class DevotionalViewSet(ReviewWorkflowMixin, viewsets.ModelViewSet):
    """ViewSet for devotionals."""
    
    queryset = Devotional.objects.all()
    permission_classes = [HasPermissionOrReadOnly(Perm.CONTENT_MANAGE)]
    lookup_field = 'pk'
    filterset_fields = ['status', 'date']
    search_fields = ['title', 'content', 'anchor_scripture']
    ordering_fields = ['date', 'created_at', 'view_count']
    ordering = ['-date']
    
    def get_serializer_class(self):
        if self.action in ['create', 'update', 'partial_update']:
            return DevotionalCreateUpdateSerializer
        elif self.action == 'list':
            return DevotionalListSerializer
        return DevotionalDetailSerializer

    # Fields other rows are copied from: see `daily.resync_derived_rows`.
    DERIVED_FROM = ('memory_verse_passage', 'memory_verse_content', 'action_point')

    @transaction.atomic
    def perform_update(self, serializer):
        before = {field: getattr(serializer.instance, field) for field in self.DERIVED_FROM}
        devotional = serializer.save()
        daily.resync_derived_rows(devotional, before)

    def get_queryset(self):
        # DevotionalDetailSerializer.get_memory_verse walks obj.memory_verses,
        # and the detail payload also reads scripture_references and
        # discussion_questions — three extra queries per devotional against a
        # bare Devotional.objects.all(). The `calendar` action serialises up to
        # 31 of them in one response, so it compounds there.
        #
        # content/services/daily.py already prefetches this chain correctly for
        # the single-devotional path; this mirrors it for the viewset.
        #
        # Not for the list, nor for the actions that only need the row to act
        # on: neither reads any of it, and each prefetch is a round trip.
        queryset = self.queryset
        if self.action not in ('list', 'mark_read', 'toggle_like', 'record_share'):
            queryset = queryset.prefetch_related(
                'memory_verses__translation',
                'memory_verses__start_verse__chapter__book__translation',
                'memory_verses__end_verse',
                'scripture_references',
                'discussion_questions',
            )

        # Non-admins only see published content
        if not can_manage_content(self.request.user):
            queryset = queryset.filter(status=Devotional.Status.PUBLISHED)

        # Age group filtering for non-admin/non-coordinator users
        if not has_any_permission(self.request.user, Perm.CONTENT_VIEW):
            queryset = queryset.filter(get_age_group_filter(self.request.user))

        # Date range filtering
        date_from = self.request.query_params.get('date_from')
        date_to = self.request.query_params.get('date_to')
        
        if date_from:
            queryset = queryset.filter(date__gte=date_from)
        if date_to:
            queryset = queryset.filter(date__lte=date_to)
        
        return queryset
    
    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        # The Console's preview and editor send ?count=0: an editor checking a
        # devotional is not a reader, and on a few views a day each look would
        # show. Anyone could send it, which only means not being counted.
        if request.query_params.get('count') != '0':
            count_view(request, instance)
        serializer = self.get_serializer(instance)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def today(self, request):
        """
        Get today's devotional.

        "Today" is a calendar day in the app timezone (Africa/Lagos), not a UTC
        day — otherwise the devotional would roll over at 1am Lagos time
        (docs/07-feature-specifications.md §8). The queryset (not the service) is
        used here so admins keep seeing drafts and age-group filtering still
        applies.
        """
        devotional = self.get_queryset().filter(date=app_today()).first()

        if not devotional:
            return Response(
                {'detail': 'No devotional found for today.'},
                status=status.HTTP_404_NOT_FOUND
            )

        count_view(request, devotional)
        serializer = DevotionalDetailSerializer(devotional)
        return Response(serializer.data)

    @action(detail=False, methods=['get'], url_path='today/memory-verse')
    def todays_memory_verse(self, request):
        """
        Today's memory verse — the same object the Verse of the Day resolves to.

        Delegates to the one service so this endpoint can never disagree with
        `/verse-of-the-day/`.
        """
        verse = daily.todays_memory_verse()
        if not verse:
            return Response(
                {'detail': 'No memory verse for today.'},
                status=status.HTTP_404_NOT_FOUND
            )
        return Response(MemoryVerseSerializer(verse).data)
    
    @action(detail=False, methods=['get'],
            permission_classes=[HasPermission(Perm.CONTENT_VIEW)])
    def calendar(self, request):
        """
        The devotional calendar with gap detection
        (`docs/07-feature-specifications.md` §5).

        `GET /content/devotionals/calendar/?start=2026-07-01&end=2026-07-31`

        Returns one entry per day *including the empty ones* — the empty ones are
        the entire point of the view. `gaps` lists the uncovered dates and
        `buffer_days` reports the consecutive covered run from today, which is the
        number `docs/02-roadmap.md` asks the editorial team to hold at 60 before
        launch.

        Leader-only: this is a console surface, not a teen one.
        """
        today = app_today()
        try:
            start = date.fromisoformat(request.query_params['start']) \
                if 'start' in request.query_params else today
            end = date.fromisoformat(request.query_params['end']) \
                if 'end' in request.query_params else today + timedelta(days=30)
        except ValueError:
            return Response(
                {'detail': 'start and end must be ISO dates (YYYY-MM-DD).'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if end < start:
            return Response(
                {'detail': 'end must not precede start.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        entries = calendar_service.calendar(start, end)
        return Response({
            'start': start,
            'end': end,
            'days': [
                {
                    'date': entry['date'],
                    'status': entry['status'],
                    'is_covered': entry['is_covered'],
                    'devotional': (
                        DevotionalListSerializer(entry['devotional']).data
                        if entry['devotional'] else None
                    ),
                }
                for entry in entries
            ],
            'gaps': [e['date'] for e in entries if not e['is_covered']],
            'imminent_gaps': calendar_service.imminent_gaps(today=today),
            'buffer_days': calendar_service.buffer_days(today=today),
        })

    @action(detail=False, methods=['get'])
    def by_date(self, request):
        """Get devotional by specific date."""
        date_str = request.query_params.get('date')
        if not date_str:
            return Response(
                {'detail': 'date parameter is required.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        devotional = self.get_queryset().filter(date=date_str).first()
        if not devotional:
            return Response(
                {'detail': 'No devotional found for this date.'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        serializer = DevotionalDetailSerializer(devotional)
        return Response(serializer.data)
    
    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def mark_read(self, request, pk=None):
        """
        Mark a devotional as read for any authenticated user.
        Uses UserReadLog for deduplication (works without a TeenProfile).

        The streak returned is the Progress streak, the one the app shows
        (with Grace Days and pauses), as it stands today. `streak_before` is
        the same streak just before this read, so a client can tell what the
        read achieved (a new fire, a milestone) rather than guess it from the
        count.
        """
        from progress import services as progress_services
        from progress.models import ActionType

        devotional = self.get_object()
        user = request.user

        # The dedup log, the read counter and the Progress action must commit
        # together: UserReadLog is what makes this idempotent, so if record_action
        # failed after the log committed, the retry would find created=False and
        # the action would be lost forever. One transaction keeps them consistent.
        with transaction.atomic():
            # Taken first, so two reads at once are serialized: the second sees
            # the streak the first left, and both report what they achieved
            # (9→10, then 10→10) rather than the same 9→10 twice.
            progress_services.lock_progress(user)
            log, created = UserReadLog.objects.get_or_create(user=user, devotional=devotional)
            streak_before = progress_services.live_streak_for(user).current_length

            if created:
                devotional.increment_read_count()
                progress_services.record_action(
                    user, ActionType.DEVOTIONAL_COMPLETED,
                    source_reference=f'content.devotional:{devotional.id}',
                )

                # Legacy TeenProfile streak, still written for anything that
                # reads the profile directly. Nothing here reports it any more.
                try:
                    user.teen_profile.update_streak(app_today())
                except Exception:
                    # No TeenProfile: legacy streak not tracked, that's fine.
                    pass

            state = progress_services.live_streak_for(user)
        return Response({
            'success': True,
            'streak_days': state.current_length,
            'longest_streak': state.longest_length,
            'total_read': _total_read(user),
            'already_read': not created,
            'streak_before': streak_before,
        })

    @action(detail=False, methods=['get'], permission_classes=[permissions.IsAuthenticated])
    def my_reads(self, request):
        """Return IDs of devotionals the current user has read/liked + streak info."""
        read_ids = list(
            UserReadLog.objects.filter(user=request.user)
            .values_list('devotional_id', flat=True)
        )
        like_ids = list(
            UserLikeLog.objects.filter(user=request.user)
            .values_list('devotional_id', flat=True)
        )
        # The Progress streak, the one the app shows, as it stands today.
        from progress import services as progress_services
        state = progress_services.live_streak_for(request.user)
        streak_days = state.current_length
        longest_streak = state.longest_length
        total_read = _total_read(request.user)

        return Response({
            'read_ids': [str(i) for i in read_ids],
            'like_ids': [str(i) for i in like_ids],
            'streak_days': streak_days,
            'total_read': total_read,
            'longest_streak': longest_streak,
        })

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def toggle_like(self, request, pk=None):
        """Like or unlike a devotional. Returns current liked state and total count."""
        devotional = self.get_object()
        # One step, holding the devotional's row. The counter moves only by
        # what the database says actually happened, and two taps arriving
        # together take turns: without the lock one could add its like between
        # the other's delete and decrement, leaving the count off by one.
        with transaction.atomic():
            Devotional.objects.select_for_update().only('pk').get(pk=devotional.pk)
            removed, _ = UserLikeLog.objects.filter(
                user=request.user, devotional=devotional).delete()
            if removed:
                liked, step = False, -1
            else:
                _, created = UserLikeLog.objects.get_or_create(
                    user=request.user, devotional=devotional)
                liked, step = True, 1 if created else 0

            if step:
                Devotional.objects.filter(pk=devotional.pk).update(
                    likes_count=Greatest(models.F('likes_count') + step, 0)
                )
        devotional.refresh_from_db(fields=['likes_count'])
        return Response({'liked': liked, 'likes_count': devotional.likes_count})

    @action(detail=True, methods=['post'])
    def record_share(self, request, pk=None):
        """Increment share count when a user shares this devotional."""
        devotional = self.get_object()
        Devotional.objects.filter(pk=devotional.pk).update(
            share_count=models.F('share_count') + 1
        )
        return Response({'success': True})

    FETCH_LIMIT_DAYS = 31
    # All the scraping one call may do. Gunicorn kills a worker 30 seconds into
    # a request, so this has to end, and answer, comfortably before that.
    FETCH_BUDGET_SECONDS = 20

    @action(detail=False, methods=['post'], permission_classes=[HasPermission(Perm.CONTENT_MANAGE)])
    def fetch_from_web(self, request):
        """
        Trigger scraping of devotionals from the web.

        Body params:
          - date  (str, optional) : specific date in YYYY-MM-DD format
          - days  (int, default 7): number of past days to backfill
          - days_before / days_after (int): a window around `date` (or today)
            instead: that many days back and forward, inclusive
          - force (bool, default false): re-scrape even if record exists

        At most FETCH_LIMIT_DAYS days per call: each day is a request to
        someone else's website, made while the caller waits. The days that
        FETCH_BUDGET_SECONDS ran out before reaching come back in
        `not_attempted`, to be asked for again.
        """
        from .services.devotional_scraper import OutOfTime, scrape_and_save_devotional

        def _whole(name, default):
            try:
                return max(0, int(request.data.get(name, default)))
            except (TypeError, ValueError):
                return default

        target_date_str = request.data.get('date')
        force = bool(request.data.get('force', False))
        ranged = 'days_before' in request.data or 'days_after' in request.data

        # app_today(), not date.today(): the latter is a UTC day, so between
        # midnight and 01:00 Lagos it names yesterday and the import lands a
        # day out. Same distinction common/dates.py exists to enforce.
        centre = app_today()
        if target_date_str:
            try:
                centre = date.fromisoformat(target_date_str)
            except ValueError:
                return Response({'error': 'Invalid date format. Use YYYY-MM-DD.'}, status=status.HTTP_400_BAD_REQUEST)

        if ranged:
            # A window around `date` (today when none is given):
            # `days_before` days back and `days_after` days forward, inclusive.
            before = _whole('days_before', 0)
            after = _whole('days_after', 0)
        elif target_date_str:
            # A single specific date.
            before = after = 0
        else:
            # The original call: today and the previous (days - 1) days.
            before, after = max(0, _whole('days', 7) - 1), 0

        if before + after + 1 > self.FETCH_LIMIT_DAYS:
            return Response(
                {'error': f'Import at most {self.FETCH_LIMIT_DAYS} days at a time.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        results = []
        errors = []
        not_attempted = []
        deadline = time.monotonic() + self.FETCH_BUDGET_SECONDS
        # Oldest first.
        days = [centre + timedelta(days=offset) for offset in range(-before, after + 1)]
        for index, target_date in enumerate(days):
            try:
                result = scrape_and_save_devotional(target_date, force=force, deadline=deadline)
            except OutOfTime:
                not_attempted = [str(day) for day in days[index:]]
                break
            if result:
                results.append(result)
            else:
                # Already there, or the source has not published that day yet.
                errors.append(str(target_date))

        return Response({
            'success': True,
            'fetched_count': len(results),
            'skipped_count': len(errors),
            'results': results,
            'errors': errors,
            'not_attempted': not_attempted,
        })


class ManualSeriesViewSet(ReviewWorkflowMixin, viewsets.ModelViewSet):
    """ViewSet for manual series."""
    
    queryset = ManualSeries.objects.all()
    permission_classes = [HasPermissionOrReadOnly(Perm.CONTENT_MANAGE)]
    lookup_field = 'pk'
    filterset_fields = ['status']
    search_fields = ['title', 'description']
    ordering = ['-start_date']
    
    def get_serializer_class(self):
        if self.action == 'list':
            return ManualSeriesListSerializer
        return ManualSeriesDetailSerializer
    
    def get_queryset(self):
        # ManualSeries{List,Detail}Serializer declare
        # `manual_count = IntegerField(read_only=True)` with no annotation behind
        # it, so DRF fell through to the ManualSeries.manual_count property and
        # ran `self.manuals.count()` once per row. Same bug as
        # media.MediaSeriesViewSet; same fix.
        queryset = self.queryset.annotate(manual_count=Count('manuals', distinct=True))

        if not self.request.user.is_authenticated or not has_any_permission(self.request.user, Perm.CONTENT_MANAGE):
            queryset = queryset.filter(status='published')

        return queryset


class ManualViewSet(ReviewWorkflowMixin, viewsets.ModelViewSet):
    """ViewSet for manuals."""
    
    queryset = Manual.objects.select_related('series').all()
    permission_classes = [HasPermissionOrReadOnly(Perm.CONTENT_MANAGE)]
    lookup_field = 'pk'
    filterset_fields = ['status', 'series', 'target_age_group']
    search_fields = ['title', 'theme', 'memory_verse']
    ordering_fields = ['week_start_date', 'created_at']
    ordering = ['-week_start_date']
    
    def get_serializer_class(self):
        if self.action in ['create', 'update', 'partial_update']:
            return ManualCreateUpdateSerializer
        elif self.action == 'list':
            return ManualListSerializer
        # Teachers get teacher edition serializer on detail view
        if self.action == 'retrieve' and has_any_permission(self.request.user, Perm.CONTENT_VIEW):
            return ManualTeacherDetailSerializer
        return ManualDetailSerializer

    def get_queryset(self):
        queryset = self.queryset

        if not self.request.user.is_authenticated or not has_any_permission(self.request.user, Perm.CONTENT_MANAGE):
            queryset = queryset.filter(status='published')

        # Age group filtering — Manual uses target_age_group (singular CharField),
        # not the JSONField target_age_groups used by Devotional/Article.
        if not has_any_permission(self.request.user, Perm.CONTENT_VIEW):
            from django.db.models import Q as _Q
            if hasattr(self.request.user, 'teacher_profile'):
                try:
                    age_groups = self.request.user.teacher_profile.assigned_age_groups or []
                except Exception:
                    age_groups = []
                q = _Q(target_age_group='all')
                for ag in age_groups:
                    q |= _Q(target_age_group=ag)
                queryset = queryset.filter(q)
            else:
                try:
                    age_group = self.request.user.teen_profile.age_group
                except Exception:
                    age_group = None
                if age_group:
                    queryset = queryset.filter(
                        _Q(target_age_group='all') | _Q(target_age_group=age_group)
                    )
                else:
                    queryset = queryset.filter(target_age_group='all')

        return queryset

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        count_view(request, instance)
        serializer = self.get_serializer(instance)
        return Response(serializer.data)
    
    @action(detail=False, methods=['get'])
    def current(self, request):
        """Get the current week's manual (Sunday to Saturday)."""
        today = app_today()
        
        # Find Sunday of current week
        days_since_sunday = (today.weekday() + 1) % 7
        week_start = today - timedelta(days=days_since_sunday)
        
        manual = self.get_queryset().filter(
            week_start_date=week_start
        ).first()
        
        if not manual:
            # Try to find any manual that covers today
            manual = self.get_queryset().filter(
                week_start_date__lte=today,
                week_end_date__gte=today
            ).first()
        
        if not manual:
            return Response(
                {'detail': 'No manual found for this week.'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        count_view(request, manual)
        # The same choice `retrieve` makes: someone who may see the teacher's
        # edition gets it here too. It used to be the teen edition for everyone,
        # which made the app ask twice for every lesson it opened.
        if has_any_permission(request.user, Perm.CONTENT_VIEW):
            serializer = ManualTeacherDetailSerializer(manual)
        else:
            serializer = ManualDetailSerializer(manual)
        return Response(serializer.data)
    
    @action(detail=True, methods=['post'])
    def download(self, request, pk=None):
        """Track manual download."""
        manual = self.get_object()
        manual.increment_download_count()

        return Response({
            'success': True,
            'pdf_url': manual.pdf_url or (manual.pdf_file.url if manual.pdf_file else None),
        })

    @action(detail=False, methods=['post'], permission_classes=[HasPermission(Perm.CONTENT_MANAGE)])
    def auto_import(self, request):
        """
        Create a manual stub and auto-fetch a topic-relevant cover image.

        Body params:
          - title            (str, required)
          - week_start_date  (str, YYYY-MM-DD)
          - target_age_group (str, default 'teen')
          - theme            (str, optional - bible passage reference)
          - memory_verse     (str, optional)
        """
        import requests as http_requests
        from django.core.files.base import ContentFile

        title = request.data.get('title', '').strip()
        if not title:
            return Response({'error': 'Title is required.'}, status=status.HTTP_400_BAD_REQUEST)

        week_start_date = request.data.get('week_start_date') or None
        target_age_group = request.data.get('target_age_group', 'teen')
        theme = request.data.get('theme', '')
        memory_verse = request.data.get('memory_verse', '')

        # Compute week_end (Saturday) from week_start (Sunday)
        week_end_date = None
        if week_start_date:
            try:
                start = date.fromisoformat(week_start_date)
                week_end_date = (start + timedelta(days=6)).isoformat()
            except ValueError:
                pass

        # Fetch topic-relevant cover image from loremflickr (no API key needed)
        image_file = None
        keywords = ','.join(title.split()[:4] + ['bible', 'youth'])
        try:
            img_url = f'https://loremflickr.com/800/450/{keywords}'
            resp = http_requests.get(img_url, timeout=12, allow_redirects=True)
            if resp.status_code == 200 and resp.headers.get('content-type', '').startswith('image'):
                safe_name = title[:30].replace(' ', '_').lower().replace('/', '_') + '.jpg'
                image_file = ContentFile(resp.content, name=safe_name)
        except Exception:
            pass  # Image fetch is best-effort — proceed without it

        manual = Manual(
            title=title,
            week_start_date=week_start_date,
            week_end_date=week_end_date,
            target_age_group=target_age_group,
            theme=theme,
            memory_verse=memory_verse,
            status='draft',
        )
        if image_file:
            manual.cover_image.save(image_file.name, image_file, save=False)
        manual.save()

        return Response(ManualListSerializer(manual).data, status=status.HTTP_201_CREATED)


class ArticleViewSet(ReviewWorkflowMixin, viewsets.ModelViewSet):
    """ViewSet for articles."""
    
    queryset = Article.objects.all()
    permission_classes = [HasPermissionOrReadOnly(Perm.CONTENT_MANAGE)]
    lookup_field = 'pk'
    filterset_fields = ['status', 'category', 'is_featured']
    search_fields = ['title', 'content', 'excerpt']
    ordering_fields = ['published_at', 'created_at', 'view_count']
    ordering = ['-published_at']
    
    def get_serializer_class(self):
        if self.action == 'list':
            return ArticleListSerializer
        return ArticleDetailSerializer
    
    def get_queryset(self):
        queryset = self.queryset
        
        if not self.request.user.is_authenticated or not has_any_permission(self.request.user, Perm.CONTENT_MANAGE):
            queryset = queryset.filter(status='published')
        
        return queryset
    
    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        count_view(request, instance)
        serializer = self.get_serializer(instance)
        return Response(serializer.data)
    
    @action(detail=False, methods=['get'])
    def featured(self, request):
        """Get featured articles."""
        articles = self.get_queryset().filter(is_featured=True)[:10]
        serializer = ArticleListSerializer(articles, many=True)
        return Response(serializer.data)


# =====================
# SCRIPTURE / VERSE OF THE DAY
# =====================

class VerseOfTheDayView(APIView):
    """
    The Verse of the Day — public, and never randomly generated.

    It resolves, through `content.services.daily`, to the primary memory verse of
    today's devotional. This view holds no verse-selection logic of its own; that
    is the entire point ("One Day. One Verse. One Message.",
    `docs/08-bible-experience.md` §7).
    """

    permission_classes = [AllowAny]

    def get(self, request):
        verse = daily.verse_of_the_day()
        if not verse:
            return Response(
                {'detail': 'No verse of the day is available.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(MemoryVerseSerializer(verse).data)


class DevotionalChildViewSetMixin:
    """
    Read access to a devotional's parts follows the devotional itself.

    These models hang off `Devotional` but are reachable by their own URLs, so
    they need the published-only gate applied at their own queryset. Without it
    `?devotional=<draft-id>` would serve unreleased content to anyone, even
    though `/devotionals/<draft-id>/` correctly 404s.
    """

    def get_queryset(self):
        queryset = super().get_queryset()
        if not can_manage_content(self.request.user):
            queryset = queryset.filter(devotional__status=Devotional.Status.PUBLISHED)
        return queryset


class MemoryVerseViewSet(DevotionalChildViewSetMixin, viewsets.ModelViewSet):
    """Admin-managed devotional memory verses. Public read of published ones."""

    queryset = MemoryVerse.objects.select_related(
        'devotional', 'translation', 'start_verse__chapter__book__translation', 'end_verse'
    )
    serializer_class = MemoryVerseSerializer
    permission_classes = [HasPermissionOrReadOnly(Perm.CONTENT_MANAGE)]
    filterset_fields = ['devotional', 'is_primary', 'translation']
    ordering = ['-devotional__date']


class ScriptureReferenceViewSet(DevotionalChildViewSetMixin, viewsets.ModelViewSet):
    """Admin-managed Scripture references on devotionals. Public read of published ones."""

    queryset = ScriptureReference.objects.select_related('devotional')
    serializer_class = ScriptureReferenceSerializer
    permission_classes = [HasPermissionOrReadOnly(Perm.CONTENT_MANAGE)]
    filterset_fields = ['devotional', 'kind', 'book_osis']
    ordering = ['order']


class DiscussionQuestionViewSet(DevotionalChildViewSetMixin, viewsets.ModelViewSet):
    """Admin-managed discussion questions on devotionals. Public read of published ones."""

    queryset = DiscussionQuestion.objects.select_related('devotional')
    serializer_class = DiscussionQuestionSerializer
    permission_classes = [HasPermissionOrReadOnly(Perm.CONTENT_MANAGE)]
    filterset_fields = ['devotional']
    ordering = ['order']
