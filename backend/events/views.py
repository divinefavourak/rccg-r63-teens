"""
Views for the events app (events, registrations, check-ins).
"""
import uuid

from rest_framework import viewsets, generics, status, permissions
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from django.utils import timezone
from decimal import Decimal

from django.db.models import Count, Sum, Q
from django.db.models.functions import Coalesce

from identity.authorization import (
    HasPermission, HasPermissionOrReadOnly, has_any_permission, scope_queryset,
)
from identity.permissions_registry import Perm
from content.views import get_age_group_filter
from common.view_counts import count_view
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import ProtectedError, RestrictedError

from . import batches
from . import bedspaces
from . import checkin
from . import coming_card
from . import notifications as event_notifications
from . import scoping
from . import share
from .email_service import EventEmailService
from .models import (
    Event, EventRegistration, BulkUpload, Hostel, RegistrationAuditLog, RegistrationBatch,
)
from .serializers import (
    EventListSerializer,
    EventDetailSerializer,
    EventCreateUpdateSerializer,
    EventRegistrationListSerializer,
    EventRegistrationDetailSerializer,
    EventRegistrationCreateSerializer,
    EventRegistrationStatusUpdateSerializer,
    EventRegistrationCheckInSerializer,
    ComingCardOptionsSerializer,
    EventBulkUploadSerializer,
    EventBulkUploadCreateSerializer,
    RegistrationAuditLogSerializer,
    EventDashboardStatsSerializer,
    HostelSerializer,
    BatchQuoteSerializer,
    ClaimSeatSerializer,
    RegistrationBatchCreateSerializer,
    RegistrationBatchDetailSerializer,
    RegistrationBatchSerializer,
    RegistrationBatchUpdateSerializer,
    SeatNameSerializer,
)


def can_manage_event(user, event):
    """
    May this person change `event`? The row-level half of `events.manage`.

    Holding the permission somewhere is not holding it over this event: a
    manager is sent published events from outside their own subtree, and must
    not be able to move people's beds there. An unscoped (legacy) event belongs
    to nobody's subtree, so anyone who manages events may run it, as they may
    edit it.
    """
    if user.is_superuser:
        return True
    if not has_any_permission(user, Perm.EVENTS_MANAGE):
        return False
    if event.scope_node_id is None:
        return True
    return scoping.manageable_by(Event.objects.filter(pk=event.pk), user).exists()



def _not_your_event():
    return Response(
        {'detail': 'You do not manage this event, so you cannot change its bedspaces.'},
        status=status.HTTP_403_FORBIDDEN,
    )


class EventViewSet(viewsets.ModelViewSet):
    """ViewSet for events."""

    queryset = Event.objects.all()
    permission_classes = [HasPermissionOrReadOnly(Perm.EVENTS_MANAGE)]
    lookup_field = 'pk'
    filterset_fields = ['status', 'event_type', 'registration_status', 'is_featured']
    search_fields = ['title', 'description', 'venue']
    ordering_fields = ['start_datetime', 'created_at', 'registration_count']
    ordering = ['-start_datetime']

    def get_serializer_class(self):
        if self.action in ['create', 'update', 'partial_update']:
            return EventCreateUpdateSerializer
        elif self.action == 'list':
            return EventListSerializer
        return EventDetailSerializer

    def get_queryset(self):
        queryset = self.queryset

        # Annotate with live registration counts so the stored counter is never stale
        # ...and with the places taken, which is what capacity is decided on
        # (`Event.places_taken`): without it `is_full` and `spots_remaining`
        # would each count per event.
        # EventListSerializer names the owning node on every row.
        queryset = queryset.select_related('scope_node').annotate(
            live_registration_count=Count(
                'registrations',
                filter=Q(registrations__status__in=EventRegistration.COUNTED),
                distinct=True
            ),
            live_places_taken=Count(
                'registrations',
                filter=Q(registrations__status__in=EventRegistration.HOLDS_A_PLACE),
                distinct=True
            ),
        )

        is_manager = has_any_permission(self.request.user, Perm.EVENTS_MANAGE)

        if is_manager:
            # A manager sees published events like anyone else, plus the
            # unpublished ones *inside their own subtree* — not every draft in the
            # region. This is the row-level scoping the backend audit (C2) said was
            # blocked until events carried a hierarchy node.
            queryset = queryset.filter(
                Q(status='published')
                | Q(pk__in=scoping.manageable_by(
                    Event.objects.exclude(status='published'), self.request.user,
                ).values('pk'))
            )
        else:
            queryset = queryset.filter(status='published')

        # Published events are scoped to the tree: a teen sees events at or above
        # their position (docs/07 §3). Applied to everyone, managers included —
        # a manager browsing the events list is browsing as a member of their own
        # part of the church.
        #
        # A manager also oversees: they see the events owned inside the subtree
        # they manage, wherever they personally belong. Without this a Regional
        # Coordinator who worships in one province could not open another
        # province's events, which is the job.
        if is_manager:
            user = self.request.user
            queryset = queryset.filter(
                Q(pk__in=scoping.visible_to(Event.objects.all(), user).values('pk'))
                | Q(pk__in=scoping.manageable_by(Event.objects.all(), user).values('pk'))
            )
        else:
            queryset = scoping.visible_to(queryset, self.request.user)

        # Non-leaders are additionally filtered to their age group.
        if not has_any_permission(self.request.user, Perm.EVENTS_VIEW):
            queryset = queryset.filter(get_age_group_filter(self.request.user))

        # Filter upcoming
        # `upcoming=true` is everything that has not finished; `upcoming=false`
        # is everything that has, which is the Console's "Past" tab.
        upcoming = self.request.query_params.get('upcoming')
        if upcoming == 'true':
            queryset = queryset.filter(end_datetime__gt=timezone.now())
        elif upcoming == 'false':
            queryset = queryset.filter(end_datetime__lte=timezone.now())

        # Narrow to one node's subtree. Note what this *cannot* do: widen access.
        # It filters within what `visible_to` already allowed, so asking for another
        # province's node returns nothing rather than that province's events — which
        # is precisely what the old `?province=` filter got wrong (the client chose
        # whose data to read).
        node_id = self.request.query_params.get('node')
        if node_id:
            from hierarchy.models import HierarchyNode
            try:
                node = HierarchyNode.objects.filter(pk=node_id).first()
            except (ValueError, DjangoValidationError):
                node = None
            if node is None:
                return queryset.none()
            # The node and everything beneath it, as the comment above says.
            # It used to match the one node only.
            queryset = queryset.filter(scope_node__path__startswith=node.path)

        return queryset

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        count_view(request, instance)
        serializer = self.get_serializer(instance)
        return Response(serializer.data)

    def destroy(self, request, *args, **kwargs):
        """
        Delete an event for good, with its registrations, hostels and beds.
        For test events and mistakes; an event that is over or called off is
        archived instead, which keeps who came.

        Refused for an event you do not manage. Once anyone has paid for it
        only a superuser may delete it: the payments themselves are kept
        (`Payment.registration` is set null), but the registration that says
        who each one was for goes with the event.
        """
        event = self.get_object()
        if not can_manage_event(request.user, event):
            return Response(
                {'detail': 'You do not manage this event, so you cannot delete it.'},
                status=status.HTTP_403_FORBIDDEN)

        paid = event.registrations.filter(
            payment_status=EventRegistration.PaymentStatus.PAID).count()
        if paid and not request.user.is_superuser:
            return Response(
                {'detail': f'{paid} {"person has" if paid == 1 else "people have"} paid '
                           'for this event, so only a superuser can delete it. '
                           'Archive it instead.'},
                status=status.HTTP_409_CONFLICT)

        self.perform_destroy(event)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=['get'])
    def upcoming(self, request):
        """Get upcoming events."""
        events = self.get_queryset().filter(
            end_datetime__gt=timezone.now()
        ).order_by('start_datetime')[:10]

        serializer = EventListSerializer(events, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def featured(self, request):
        """Get featured events."""
        events = self.get_queryset().filter(
            is_featured=True,
            end_datetime__gt=timezone.now()
        )[:5]

        serializer = EventListSerializer(events, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def register(self, request, pk=None):
        """Register for an event."""
        event = self.get_object()

        serializer = EventRegistrationCreateSerializer(
            data={**request.data, 'event': event.id},
            context={'request': request}
        )
        serializer.is_valid(raise_exception=True)
        registration = serializer.save()

        # E-mail is the transactional fallback (docs/07 §10); push + inbox are the
        # primary channel. Both, not either.
        EventEmailService.send_registration_confirmation(registration)
        event_notifications.notify_registration_received(registration)
        event_notifications.notify_application_waiting(registration)

        return Response(
            EventRegistrationDetailSerializer(registration).data,
            status=status.HTTP_201_CREATED
        )

    @action(
        detail=True,
        methods=['get'],
        permission_classes=[permissions.IsAuthenticated, HasPermission(Perm.EVENTS_MANAGE)]
    )
    def registrations(self, request, pk=None):
        """Get registrations for an event (coordinators/admins only)."""
        event = self.get_object()
        registrations = event.registrations.select_related('event', 'bed', 'bed__hostel', 'tribe').all()

        # Apply filters
        status_filter = request.query_params.get('status')
        if status_filter:
            registrations = registrations.filter(status=status_filter)

        payment_status = request.query_params.get('payment_status')
        if payment_status:
            registrations = registrations.filter(payment_status=payment_status)

        search = request.query_params.get('search')
        if search:
            registrations = registrations.filter(
                Q(attendee_name__icontains=search) |
                Q(attendee_email__icontains=search) |
                Q(registration_id__icontains=search)
            )

        # Five COUNTs collapsed into one conditional aggregate. This runs
        # alongside the paginator's own COUNT and the page query, so it was six
        # round trips on a screen that shows one table.
        stats = registrations.aggregate(
            total=Count('id'),
            confirmed=Count('id', filter=Q(status='confirmed')),
            pending=Count('id', filter=Q(status='pending')),
            cancelled=Count('id', filter=Q(status='cancelled')),
            checked_in=Count('id', filter=Q(status='checked_in')),
        )

        page = self.paginate_queryset(registrations)
        if page is not None:
            serializer = EventRegistrationListSerializer(page, many=True)
            response = self.get_paginated_response(serializer.data)
            response.data['stats'] = stats
            return response

        serializer = EventRegistrationListSerializer(registrations, many=True)
        return Response({
            'stats': stats,
            'results': serializer.data
        })

    @action(
        detail=True,
        methods=['get'],
        permission_classes=[permissions.IsAuthenticated, HasPermission(Perm.EVENTS_MANAGE)]
    )
    def bedspaces(self, request, pk=None):
        """Hostels, how full each is, and how many people have no bed."""
        event = self.get_object()
        if not can_manage_event(request.user, event):
            return _not_your_event()
        return Response(bedspaces.summary(event))

    @action(
        detail=True,
        methods=['post'],
        permission_classes=[permissions.IsAuthenticated, HasPermission(Perm.EVENTS_MANAGE)]
    )
    def place_waiting(self, request, pk=None):
        """
        Try again for everyone without a bed, oldest registration first: what
        the organiser runs after adding a hostel or releasing reserved beds.
        """
        event = self.get_object()
        if not can_manage_event(request.user, event):
            return _not_your_event()
        placed = bedspaces.place_waiting(event)
        return Response({'placed': placed, **bedspaces.summary(event)})

    @action(
        detail=True,
        methods=['get'],
        permission_classes=[permissions.IsAuthenticated, HasPermission(Perm.EVENTS_MANAGE)]
    )
    def dashboard(self, request, pk=None):
        """Get dashboard stats for an event."""
        event = self.get_object()

        # One pass over the registrations instead of nine.
        #
        # Each of these was a separate .count() or .aggregate() on the same
        # queryset — nine round trips to compute nine numbers from one table.
        # Conditional aggregation gets them all in a single GROUP-BY-less scan,
        # which matters most on exactly the connection this product runs over.
        stats = event.registrations.aggregate(
            total_registrations=Count('id'),
            confirmed_count=Count('id', filter=Q(status='confirmed')),
            pending_count=Count('id', filter=Q(status='pending')),
            cancelled_count=Count('id', filter=Q(status='cancelled')),
            waitlisted_count=Count('id', filter=Q(status='waitlisted')),
            checked_in_count=Count('id', filter=Q(status='checked_in')),
            paid_count=Count('id', filter=Q(payment_status='paid')),
            unpaid_count=Count('id', filter=Q(payment_status='pending')),
            total_revenue=Coalesce(
                Sum('amount_paid', filter=Q(payment_status='paid')),
                Decimal('0'),
            ),
        )

        serializer = EventDashboardStatsSerializer(stats)
        return Response(serializer.data)


class _ComingCardThrottle(UserRateThrottle):
    """Per teen, at the `coming_card` rate: drawing a card costs a moment of CPU."""
    scope = 'coming_card'


def _is_uuid(value):
    try:
        uuid.UUID(str(value))
    except ValueError:
        return False
    return True


def own_registrations(user):
    """
    The registrations that belong to ``user``: filed under their account, or
    made for their email address.

    Email counts because it is how this app identifies a person. A leader may
    register a teen before the teen has an account, or (before this was fixed)
    the place was filed under the leader's account; either way the teen should
    still find their ticket.
    """
    match = Q(user=user)
    if user.email:
        match |= Q(attendee_email__iexact=user.email)
    return EventRegistration.objects.filter(match)


# What the older check-in route says when `checkin.scan` refuses a ticket.
_CHECK_IN_REFUSALS = {
    checkin.ALREADY_CHECKED_IN: 'This ticket has already been checked in.',
    checkin.CANCELLED: 'This registration was cancelled.',
    checkin.WAITLISTED: 'This registration is on the waitlist.',
    checkin.NOT_PAID: 'This ticket has not been paid for.',
    checkin.NOT_APPROVED: 'This application has not been confirmed yet.',
}


class EventRegistrationViewSet(viewsets.ModelViewSet):
    """ViewSet for event registrations."""

    queryset = EventRegistration.objects.select_related(
        'event', 'event__scope_node', 'user', 'profile', 'bed', 'bed__hostel', 'tribe').all()
    permission_classes = [permissions.IsAuthenticated]
    lookup_field = 'pk'
    filterset_fields = ['status', 'payment_status', 'event']
    search_fields = ['registration_id', 'attendee_name', 'attendee_email']
    ordering = ['-created_at']

    def get_serializer_class(self):
        if self.action == 'create':
            return EventRegistrationCreateSerializer
        elif self.action == 'list':
            return EventRegistrationListSerializer
        return EventRegistrationDetailSerializer

    def get_permissions(self):
        if self.action in ['update', 'partial_update', 'destroy']:
            return [permissions.IsAuthenticated(), HasPermission(Perm.EVENTS_MANAGE)()]
        # Everything else uses the action's own `permission_classes` (the
        # class default, IsAuthenticated, when it declares none). Returning
        # IsAuthenticated here used to let an owner call manager-only actions
        # such as update_status or check_in on their own registration.
        return super().get_permissions()

    def perform_create(self, serializer):
        registration = serializer.save()
        EventEmailService.send_registration_confirmation(registration)
        event_notifications.notify_registration_received(registration)
        event_notifications.notify_application_waiting(registration)

    def get_queryset(self):
        user = self.request.user
        # Event managers see all registrations; everyone else only their own.
        # (Finer node-scoped visibility follows when EventRegistration carries an
        # organization_node — see phase1-completion notes.)
        if has_any_permission(user, Perm.EVENTS_MANAGE):
            queryset = self.queryset
            # `?person=<user id>`: everything one person registered for, or was
            # registered for under their email. For the Console's member panel.
            person = self.request.query_params.get('person')
            if person:
                from django.contrib.auth import get_user_model
                try:
                    owner = get_user_model().objects.filter(pk=person).first()
                except (ValueError, DjangoValidationError):
                    owner = None
                if owner is None:
                    return queryset.none()
                queryset = queryset.filter(pk__in=own_registrations(owner).values('pk'))
            return queryset
        return self.queryset.filter(pk__in=own_registrations(user).values('pk'))

    @action(
        detail=True,
        methods=['post'],
        url_path='coming-card',
        throttle_classes=[_ComingCardThrottle],
    )
    def coming_card(self, request, pk=None):
        """
        The "I'm coming" card for one of the caller's own registrations: a
        picture to post to a status or a story (`coming_card.py`).

        Takes `design` (badge, the photo on an ID badge on a lanyard | poster,
        like a programme flier | classic), `phrase` (attending | coming |
        there), `theme` (red | green | amber | violet | pink | sky), `shape` (story, full screen 9:16 | post, 4:5), and `photo_source`: `profile` for the teen's own photo,
        `upload` with a `photo` file for another, or `none` for their initial.
        The uploaded photo is not kept. Answers with the card as a data URL,
        the words to share with it and the event's link.
        """
        # Only the teen's own: an event manager can open anyone's registration
        # here, but a card in someone else's name is not theirs to make.
        registration = (
            own_registrations(request.user)
            .select_related('event', 'event__scope_node', 'user')
            .filter(pk=pk)
            .first()
            if _is_uuid(pk) else None
        )
        if registration is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        if registration.status not in EventRegistration.HOLDS_A_PLACE:
            return Response(
                {'detail': 'Only a registration that holds a place can make a card.'},
                status=status.HTTP_400_BAD_REQUEST)

        # Through a serializer, so a body that is not an object, or a list
        # where a word belongs, is a 400 rather than a crash.
        options = ComingCardOptionsSerializer(data=request.data)
        options.is_valid(raise_exception=True)
        phrase = options.validated_data['phrase']
        theme = options.validated_data['theme']
        shape = options.validated_data['shape']
        source = options.validated_data['photo_source']
        design = options.validated_data['design']

        photo = None
        if source == 'upload':
            upload = request.FILES.get('photo')
            if upload is None:
                return Response({'photo': ['Choose a photo to use.']},
                                status=status.HTTP_400_BAD_REQUEST)
            try:
                photo = coming_card.open_upload(upload)
            except coming_card.PhotoError as exc:
                return Response({'photo': [str(exc)]}, status=status.HTTP_400_BAD_REQUEST)
        elif source == 'profile':
            photo = coming_card.profile_photo(request.user)

        event = registration.event
        link = share.link(event, request)
        jpeg = coming_card.render(
            registration, phrase=phrase, theme=theme, shape=shape, photo=photo, link=link,
            design=design)
        return Response({
            'image': coming_card.data_url(jpeg),
            'filename': coming_card.filename(event, shape),
            'share_text': coming_card.share_text(event, phrase, link),
            'share_url': link,
            # The profile was asked for and there was none: the card shows the
            # teen's initial, and the client can offer to add a photo.
            'used_photo': photo is not None,
        })

    @action(detail=False, methods=['get'])
    def mine(self, request):
        """Get current user's registrations."""
        registrations = own_registrations(request.user).select_related(
            'event', 'event__scope_node', 'tribe'
        ).order_by('-created_at')
        serializer = EventRegistrationDetailSerializer(registrations, many=True)
        return Response(serializer.data)

    @action(
        detail=True,
        methods=['post'],
        permission_classes=[permissions.IsAuthenticated, HasPermission(Perm.EVENTS_MANAGE)]
    )
    def update_status(self, request, pk=None):
        """Update registration status."""
        registration = self.get_object()

        serializer = EventRegistrationStatusUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        new_status = serializer.validated_data['status']
        notes = serializer.validated_data.get('notes', '')

        # Confirming a waiting application decides it: only someone who may
        # decide it (`applications.can_decide`) may do that from here.
        from . import applications
        if (new_status == 'confirmed' and registration.awaiting_approval
                and not applications.can_decide(request.user, registration)):
            return Response(
                {'detail': 'Only a coordinator for this person\'s province, or the '
                           'registration department, can confirm this application.'},
                status=status.HTTP_403_FORBIDDEN)

        if new_status == 'confirmed':
            old_status = registration.confirm(request.user)
        elif new_status == 'cancelled':
            old_status = registration.cancel(request.user, notes)
        else:
            old_status = registration.set_status(new_status)

        if old_status is None:
            # Already there: a double tap, or two leaders at once. Nothing
            # changed, so there is nothing to log and nobody to tell again.
            return Response(EventRegistrationDetailSerializer(registration).data)

        # Create audit log
        RegistrationAuditLog.objects.create(
            registration=registration,
            user=request.user,
            action='status_change',
            old_values={'status': old_status},
            new_values={'status': new_status},
        )

        # Send email notification
        if new_status == 'confirmed':
            EventEmailService.send_registration_confirmed(registration)
            event_notifications.notify_registration_confirmed(registration)
        else:
            EventEmailService.send_status_update(registration, old_status, new_status)
            event_notifications.notify_status_changed(
                registration, old_status, new_status)

        return Response(EventRegistrationDetailSerializer(registration).data)

    @action(
        detail=True,
        methods=['post'],
        permission_classes=[permissions.IsAuthenticated, HasPermission(Perm.EVENTS_CHECKIN)]
    )
    def check_in(self, request, pk=None):
        """Check in an attendee."""
        registration = self.get_object()

        serializer = EventRegistrationCheckInSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # Through the same door as the scanner, so both apply one set of rules
        # under one row lock: a ticket cannot be checked in twice, and a
        # cancelled, waitlisted or unpaid one is refused. `scan` also writes the
        # audit row and tells the teen.
        result = checkin.scan(
            registration.event,
            registration.registration_id,
            request.user,
            method=serializer.validated_data.get('method', 'manual'),
            notes=serializer.validated_data.get('notes', ''),
        )

        if result['outcome'] != checkin.CHECKED_IN:
            return Response(
                {
                    'detail': _CHECK_IN_REFUSALS.get(
                        result['outcome'], 'This ticket cannot be checked in.'),
                    'outcome': result['outcome'],
                },
                status=status.HTTP_409_CONFLICT,
            )

        registration.refresh_from_db()
        return Response(EventRegistrationDetailSerializer(registration).data)

    @action(
        detail=True,
        methods=['post'],
        permission_classes=[permissions.IsAuthenticated, HasPermission(Perm.EVENTS_MANAGE)]
    )
    def assign_bed(self, request, pk=None):
        """Place this person in a named hostel, giving up any bed they had."""
        registration = self.get_object()
        if not can_manage_event(request.user, registration.event):
            return _not_your_event()
        try:
            hostel = Hostel.objects.filter(
                pk=request.data.get('hostel'), event_id=registration.event_id).first()
        except (ValueError, DjangoValidationError):
            # Not an id at all.
            hostel = None
        if hostel is None:
            return Response({'hostel': ['Choose one of this event\'s hostels.']},
                            status=status.HTTP_400_BAD_REQUEST)
        if registration.status not in EventRegistration.HOLDS_A_PLACE:
            return Response(
                {'detail': 'Only someone who holds a place at the event can be given a bed.'},
                status=status.HTTP_400_BAD_REQUEST)
        try:
            bedspaces.move(registration, hostel, assigned_by=request.user)
        except DjangoValidationError as exc:
            return Response({'detail': exc.messages[0]}, status=status.HTTP_400_BAD_REQUEST)
        registration = self.get_queryset().get(pk=registration.pk)
        return Response(EventRegistrationDetailSerializer(registration).data)

    @action(
        detail=True,
        methods=['post'],
        permission_classes=[permissions.IsAuthenticated, HasPermission(Perm.EVENTS_MANAGE)]
    )
    def release_bed(self, request, pk=None):
        """Take this person's bed back. They keep their place at the event."""
        registration = self.get_object()
        if not can_manage_event(request.user, registration.event):
            return _not_your_event()
        bedspaces.release(registration)
        registration = self.get_queryset().get(pk=registration.pk)
        return Response(EventRegistrationDetailSerializer(registration).data)

    @action(detail=True, methods=['get'])
    def qr_code(self, request, pk=None):
        """Get QR code for registration."""
        registration = self.get_object()

        # TODO: Generate QR code if not exists

        if registration.qr_code:
            return Response({
                'qr_code': request.build_absolute_uri(registration.qr_code.url)
            })

        return Response(
            {'detail': 'QR code not generated yet.'},
            status=status.HTTP_404_NOT_FOUND
        )


class EventBulkUploadViewSet(viewsets.ModelViewSet):
    """ViewSet for event bulk uploads."""

    queryset = BulkUpload.objects.select_related('event', 'uploaded_by').all()
    permission_classes = [permissions.IsAuthenticated, HasPermission(Perm.EVENTS_MANAGE)]
    lookup_field = 'pk'
    filterset_fields = ['status', 'event']
    ordering = ['-created_at']

    def get_serializer_class(self):
        if self.action == 'create':
            return EventBulkUploadCreateSerializer
        return EventBulkUploadSerializer

    def get_queryset(self):
        user = self.request.user

        if has_any_permission(user, Perm.EVENTS_MANAGE):
            return self.queryset
        # Non-managers see only their own uploads.
        return self.queryset.filter(uploaded_by=user)

    def perform_create(self, serializer):
        upload = serializer.save()
        # TODO: Trigger async processing via Celery
        # process_bulk_upload.delay(upload.id)


class RegistrationAuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    """ViewSet for viewing registration audit logs."""

    queryset = RegistrationAuditLog.objects.select_related('registration', 'user').all()
    serializer_class = RegistrationAuditLogSerializer
    permission_classes = [permissions.IsAuthenticated, HasPermission(Perm.EVENTS_MANAGE)]
    filterset_fields = ['registration', 'action']
    ordering = ['-timestamp']

    def get_queryset(self):
        user = self.request.user

        if has_any_permission(user, Perm.EVENTS_MANAGE):
            return self.queryset
        # Audit logs are leader-only.
        return self.queryset.none()


class HostelViewSet(viewsets.ModelViewSet):
    """
    The hostels of an event, for the people who manage it.

    `GET /events/hostels/?event=<id>`. Only hostels of events the caller may
    manage are visible, and a new one can only be added to such an event.
    """

    serializer_class = HostelSerializer
    permission_classes = [permissions.IsAuthenticated, HasPermission(Perm.EVENTS_MANAGE)]
    filterset_fields = ['event', 'gender']
    pagination_class = None

    def _manageable_events(self):
        user = self.request.user
        if user.is_superuser:
            return Event.objects.all()
        # Unscoped (legacy) events belong to nobody's subtree; whoever manages
        # events anywhere may set them up, as they may edit them.
        return Event.objects.filter(
            Q(pk__in=scoping.manageable_by(Event.objects.all(), user).values('pk'))
            | Q(scope_node__isnull=True)
        )

    def get_queryset(self):
        return (
            Hostel.objects.filter(event__in=self._manageable_events())
            .select_related('event').order_by('code')
        )

    def perform_create(self, serializer):
        event = serializer.validated_data['event']
        if not self._manageable_events().filter(pk=event.pk).exists():
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied('You cannot set up hostels for this event.')
        serializer.save()

    def destroy(self, request, *args, **kwargs):
        try:
            return super().destroy(request, *args, **kwargs)
        except (ProtectedError, RestrictedError):
            return Response(
                {'detail': 'People are placed in this hostel. Move them out before removing it.'},
                status=status.HTTP_409_CONFLICT,
            )


# =====================
# GROUP REGISTRATION
# =====================

class RegistrationBatchViewSet(viewsets.GenericViewSet):
    """
    A coordinator's group registrations: `events/batches.py`.

    Coordinators see and run the groups of the part of the church where they
    hold `events.manage`. Whoever reconciles payments there sees them too, to
    check what a receipt is for.
    """

    permission_classes = [permissions.IsAuthenticated]
    # A malformed id is a 404 from the router, not a 500 from the database.
    lookup_value_regex = '[0-9a-fA-F-]{32,36}'
    filterset_fields = ['event', 'status', 'node']
    search_fields = ['reference', 'node__name', 'created_by__first_name', 'created_by__last_name']
    ordering = ['-created_at']

    def get_queryset(self):
        from payments import receipts
        user = self.request.user
        base = RegistrationBatch.objects.select_related('event', 'node', 'created_by')
        managed = scope_queryset(base, user, Perm.EVENTS_MANAGE)
        reconciled = receipts.scope_batches(base, user, receipts._code_for(user))
        return base.filter(
            Q(pk__in=managed.values('pk')) | Q(pk__in=reconciled.values('pk'))
        ).annotate(receipts_waiting=Count('receipts', filter=Q(receipts__status='submitted')))

    def get_serializer_class(self):
        if self.action == 'list':
            return RegistrationBatchSerializer
        return RegistrationBatchDetailSerializer

    def _managed(self, request, pk):
        batch = self.get_queryset().filter(pk=pk).first()
        if batch is None:
            return None, Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        if not batches.can_manage(request.user, batch):
            return None, Response(
                {'detail': 'Only a coordinator for this part of the church can change this group.'},
                status=status.HTTP_403_FORBIDDEN)
        return batch, None

    def _detail(self, batch):
        batch = self.get_queryset().get(pk=batch.pk)
        return RegistrationBatchDetailSerializer(batch, context={'request': self.request}).data

    def list(self, request):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        if page is not None:
            return self.get_paginated_response(
                RegistrationBatchSerializer(page, many=True, context={'request': request}).data)
        return Response(RegistrationBatchSerializer(
            queryset, many=True, context={'request': request}).data)

    def retrieve(self, request, pk=None):
        batch = self.get_queryset().filter(pk=pk).first()
        if batch is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(self._detail(batch))

    def create(self, request):
        if not has_any_permission(request.user, Perm.EVENTS_MANAGE):
            return Response(
                {'detail': 'Only coordinators can register groups.'},
                status=status.HTTP_403_FORBIDDEN)
        serializer = RegistrationBatchCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            batch = batches.create(
                request.user, data['event'], data['node'],
                data['male_count'], data['female_count'],
                contact_email=data['contact_email'],
                contact_phone=data['contact_phone'],
                notes=data.get('notes', ''),
                consent_attested=data.get('consent_attested', False),
            )
        except batches.BatchError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(self._detail(batch), status=status.HTTP_201_CREATED)

    def partial_update(self, request, pk=None):
        batch, refused = self._managed(request, pk)
        if refused:
            return refused
        serializer = RegistrationBatchUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            if 'male_count' in data or 'female_count' in data:
                batch = batches.resize(
                    request.user, batch,
                    data.get('male_count', batch.male_count),
                    data.get('female_count', batch.female_count))
        except batches.BatchError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        changes = {k: data[k] for k in ('contact_email', 'contact_phone', 'notes') if k in data}
        if changes:
            RegistrationBatch.objects.filter(pk=batch.pk).update(**changes)
        return Response(self._detail(batch))

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        batch, refused = self._managed(request, pk)
        if refused:
            return refused
        try:
            batch = batches.cancel(request.user, batch, request.data.get('reason', ''))
        except batches.BatchError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(self._detail(batch))

    @action(detail=False, methods=['post'])
    def quote(self, request):
        serializer = BatchQuoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        result = batches.quote(data['event'], data['male_count'], data['female_count'])
        return Response({
            key: str(value) if isinstance(value, Decimal) else value
            for key, value in result.items()
        })

    @action(detail=True, methods=['patch'])
    def seats(self, request, pk=None):
        """Put names on seats: `{"seats": [{"registration_id", "name", "phone"}]}`."""
        batch, refused = self._managed(request, pk)
        if refused:
            return refused
        rows = SeatNameSerializer(data=request.data.get('seats', []), many=True)
        rows.is_valid(raise_exception=True)
        updated, errors = batches.name_seats(request.user, batch, rows.validated_data)
        return Response({'updated': updated, 'errors': errors, 'batch': self._detail(batch)})


class ClaimSeatView(generics.GenericAPIView):
    """
    `POST /events/registrations/claim/` with `claim_code`: a teen takes the
    seat their coordinator bought for them. A seat with an older,
    six-character code also needs its `registration_id`; without it the
    answer carries `code: "ticket_needed"`.
    """

    permission_classes = [permissions.IsAuthenticated]
    serializer_class = ClaimSeatSerializer
    throttle_scope = 'ticket_claim'

    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            seat = batches.claim(
                request.user,
                serializer.validated_data.get('registration_id', ''),
                serializer.validated_data['claim_code'],
            )
        except batches.BatchError as exc:
            body = {'detail': str(exc)}
            if exc.code:
                body['code'] = exc.code
            return Response(body, status=status.HTTP_400_BAD_REQUEST)
        seat = EventRegistration.objects.select_related('event', 'event__scope_node').get(pk=seat.pk)
        return Response(EventRegistrationDetailSerializer(seat, context={'request': request}).data)
