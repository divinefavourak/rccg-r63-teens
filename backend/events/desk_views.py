"""
The registration desk: `/events/desk/`.

For the registration department and the coordinators: everyone who registered
or applied for an event in their part of the church, the totals, and the
applications waiting to be confirmed. The rules are in `applications.py`;
these views only ask them.

    GET  desk/events/                       the events, each with its totals
    GET  desk/events/<id>/                  one event: totals, and by province
    GET  desk/registrations/?event=<id>     the people, filtered and paged
    GET  desk/registrations/export/?event=  the same people, as a spreadsheet
    POST desk/registrations/<id>/approve/   `paid_cash` to record money taken
    POST desk/registrations/<id>/group-cash/ a coordinator's group paid in cash
    POST desk/registrations/<id>/decline/   with an optional `reason`
    POST desk/registrations/<id>/checkin/   let them in: a separate step
    GET  desk/events/<id>/tribes/           the event's tribes, and who has none
    POST desk/events/<id>/tribes/           make a tribe: `name`, `colour` (else one at random)
    POST desk/events/<id>/tribes/give/      a tribe for everyone who has none
    PATCH/DELETE desk/tribes/<id>/          rename it or change its colour; remove an empty one
"""
import csv
import uuid

from django.db.models import Count, Q
from django.http import HttpResponse
from django.utils import timezone
from django.utils.text import slugify
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from identity.authorization import HasPermission, has_any_permission
from identity.permissions_registry import Perm

from . import applications, batches, checkin, tribes
from .models import Event, EventRegistration, RegistrationBatch, Tribe
from .serializers import EventRegistrationListSerializer

Approval = EventRegistration.Approval

_DESK = [permissions.IsAuthenticated, HasPermission(Perm.REGISTRATIONS_VIEW)]


def _event_payload(event, totals):
    return {
        'id': str(event.id),
        'title': event.title,
        'event_type': event.event_type,
        'start_datetime': event.start_datetime,
        'end_datetime': event.end_datetime,
        'venue': event.venue,
        'max_attendees': event.max_attendees,
        'registration_status': event.registration_status,
        'applications_enabled': event.applications_enabled,
        'is_free': event.is_free,
        'totals': totals,
    }


def _desk_event(request, pk):
    """The event, if the caller has anyone in it to see; else None."""
    try:
        pk = uuid.UUID(str(pk))
    except ValueError:
        return None
    return applications.desk_events(request.user).filter(pk=pk).first()


class DeskEventsView(APIView):
    """The events this person has anyone to see in, soonest first, with totals."""

    permission_classes = _DESK

    def get(self, request):
        events = applications.desk_events(request.user)
        if request.query_params.get('past') == 'true':
            events = events.filter(end_datetime__lte=timezone.now()).order_by('-start_datetime')
        else:
            events = events.filter(end_datetime__gt=timezone.now()).order_by('start_datetime')
        mine = applications.desk_queryset(request.user)
        # A handful of events at most: one aggregate each is fine.
        return Response([
            _event_payload(event, applications.totals(mine.filter(event=event)))
            for event in events[:50]
        ])


class DeskEventView(APIView):
    """One event's numbers: the totals, and how many from each province."""

    permission_classes = _DESK

    def get(self, request, pk):
        event = _desk_event(request, pk)
        if event is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        mine = applications.desk_queryset(request.user).filter(event=event)
        return Response({
            **_event_payload(event, applications.totals(mine)),
            'by_province': applications.by_province(mine),
            'can_approve': has_any_permission(request.user, Perm.REGISTRATIONS_APPROVE),
            'can_check_in': has_any_permission(request.user, Perm.EVENTS_CHECKIN),
            'can_manage_tribes': applications.can_manage_tribes(request.user, event),
            # The registration department and the regional coordinator see
            # everyone; a province coordinator, their own people.
            'whole_event': applications.sees_whole_event(request.user, event),
        })


def filtered(request):
    """The desk's registrations, narrowed by the query string."""
    params = request.query_params
    queryset = applications.desk_queryset(
        request.user,
        EventRegistration.objects.select_related('event', 'node', 'batch', 'bed', 'bed__hostel', 'tribe'),
    )
    event = params.get('event')
    if event:
        try:
            queryset = queryset.filter(event_id=uuid.UUID(str(event)))
        except ValueError:
            return queryset.none()

    show = params.get('show', '')
    if show == 'awaiting':
        queryset = queryset.filter(
            approval_status=Approval.AWAITING, status__in=EventRegistration.HOLDS_A_PLACE)
    elif show == 'applied':
        queryset = queryset.exclude(approval_status=Approval.NOT_NEEDED)
    elif show == 'coming':
        queryset = queryset.filter(status__in=EventRegistration.HOLDS_A_PLACE)
    elif show == 'confirmed':
        queryset = queryset.filter(status__in=(
            EventRegistration.Status.CONFIRMED, *EventRegistration.ARRIVED))
    elif show == 'guests':
        queryset = queryset.filter(is_guest=True)
    elif show == 'declined':
        queryset = queryset.filter(approval_status=Approval.DECLINED)
    elif show == 'cancelled':
        queryset = queryset.filter(status=EventRegistration.Status.CANCELLED)
    elif show == 'owing':
        queryset = queryset.filter(
            status__in=EventRegistration.HOLDS_A_PLACE, event__is_free=False,
        ).exclude(payment_status=EventRegistration.PaymentStatus.PAID)
    elif show == 'checked_in':
        queryset = queryset.filter(status__in=EventRegistration.ARRIVED)

    # One province at a time, by the code `by_province` gives (`guest` for
    # guests). `none` is the "Not given" row: older registrations without one.
    # Applied after `desk_queryset`, so a coordinator still sees only their own.
    province = params.get('province')
    if province == 'none':
        queryset = queryset.filter(Q(attendee_province='') | Q(attendee_province__isnull=True))
    elif province:
        queryset = queryset.filter(attendee_province=province)
    gender = params.get('gender')
    if gender in ('male', 'female'):
        queryset = queryset.filter(attendee_gender=gender)

    search = (params.get('search') or '').strip()
    if search:
        queryset = queryset.filter(
            Q(attendee_name__icontains=search)
            | Q(attendee_email__icontains=search)
            | Q(attendee_phone__icontains=search)
            | Q(registration_id__icontains=search)
            | Q(attendee_parish__icontains=search)
            | Q(guest_church__icontains=search)
        )
    # Waiting first, so the work is at the top; then oldest first, fairly.
    if show == 'awaiting':
        return queryset.order_by('created_at')
    return queryset.order_by('-created_at')


class DeskRegistrationsView(generics.ListAPIView):
    """Everyone the caller may see for an event, with whether they may decide each."""

    permission_classes = _DESK
    serializer_class = EventRegistrationListSerializer
    # The filtering is ours (`filtered`), not the global filter backends'.
    filter_backends = []

    def get_queryset(self):
        return filtered(self.request)

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        rows = response.data['results'] if isinstance(response.data, dict) else response.data
        if rows:
            by_id = {
                str(r.pk): r for r in EventRegistration.objects.select_related(
                    'event', 'event__scope_node', 'node', 'batch',
                ).filter(pk__in=[row['id'] for row in rows])
            }
            waiting = _waiting_receipts(list(by_id.values()))
            for row in rows:
                _actions(request.user, by_id.get(str(row['id'])), row, waiting)
        return response


def _may_check_in(user, event):
    """The scanner's own rule: an event this user may check people in to."""
    if not has_any_permission(user, Perm.EVENTS_CHECKIN):
        return False
    return checkin.checkable_events(user).filter(pk=event.pk).exists()


def _waiting_receipts(registrations):
    """The registrations and groups among these with a transfer receipt waiting to be checked."""
    from payments.models import PaymentReceipt
    regs = [r.pk for r in registrations]
    groups = {r.batch_id for r in registrations if r.batch_id}
    waiting = PaymentReceipt.objects.filter(status='submitted').filter(
        Q(registration_id__in=regs) | Q(batch_id__in=groups)).values_list('registration_id', 'batch_id')
    return ({r for r, _ in waiting if r}, {b for _, b in waiting if b})


def _actions(user, registration, row, waiting=None):
    """What the desk may do with this person: `can_decide`, `can_take_cash`, `can_check_in`."""
    if registration is None:
        row.update(can_decide=False, can_take_cash=False, can_check_in=False,
                   group_balance=None, can_take_group_cash=False)
        return row
    decides = applications.can_decide(user, registration)
    # Cash is not taken while a transfer receipt waits: it would be counted twice.
    if waiting is None:
        waiting = _waiting_receipts([registration])
    waiting_regs, waiting_batches = waiting
    live = registration.status in (EventRegistration.Status.PENDING,
                                   EventRegistration.Status.CONFIRMED)
    owes = (not registration.event.is_free
            and registration.payment_status != EventRegistration.PaymentStatus.PAID)
    row['can_decide'] = bool(decides and registration.awaiting_approval)
    row['can_take_cash'] = bool(
        decides and live and owes and not registration.batch_id
        and registration.pk not in waiting_regs
        and applications.can_take_cash(user, registration.event)
        and registration.status != EventRegistration.Status.WAITLISTED)
    # A group's seats are paid for together: the group's balance, and whether
    # this user may take it in cash (the registration department).
    batch = registration.batch if registration.batch_id else None
    owes_group = bool(batch and not registration.event.is_free
                      and batch.status not in (RegistrationBatch.Status.PAID,
                                             RegistrationBatch.Status.CANCELLED) and batch.balance > 0)
    row['group_balance'] = str(batch.balance) if owes_group else None
    row['can_take_group_cash'] = bool(
        owes_group and batch.pk not in waiting_batches
        and applications.can_take_cash(user, registration.event))
    row['can_check_in'] = bool(
        registration.status == EventRegistration.Status.CONFIRMED
        and not registration.awaiting_approval
        and registration.is_paid
        and _may_check_in(user, registration.event))
    return row


class _Decision(APIView):
    permission_classes = [permissions.IsAuthenticated, HasPermission(Perm.REGISTRATIONS_APPROVE)]

    def decide(self, request, registration):
        raise NotImplementedError

    def post(self, request, pk):
        registration = (
            applications.desk_queryset(request.user)
            .select_related('event', 'event__scope_node', 'node')
            .filter(pk=pk).first()
        )
        if registration is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        if not applications.can_decide(request.user, registration):
            return Response(
                {'detail': 'Only a coordinator for this person\'s province, or the '
                           'registration department, can decide this application.'},
                status=status.HTTP_403_FORBIDDEN)
        try:
            registration = self.decide(request, registration)
        except applications.ApplicationError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(_row(request.user, registration))


def _row(user, registration):
    registration = EventRegistration.objects.select_related(
        'event', 'event__scope_node', 'node', 'batch', 'bed', 'bed__hostel',
    ).get(pk=registration.pk)
    return _actions(user, registration, dict(EventRegistrationListSerializer(registration).data))


def _amount(value):
    """A cash amount from the request: None when not given, else a positive naira sum."""
    if value in ('', None):
        return None
    from decimal import Decimal, InvalidOperation
    try:
        amount = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        raise applications.ApplicationError('Enter the amount they paid, in naira.')
    # Not a number, infinite, negative or more than the field can hold.
    # Kobo at most: no rounding, so what is saved is what was typed.
    if (not amount.is_finite() or amount <= 0 or amount >= Decimal('100000000')
            or amount != amount.quantize(Decimal('0.01'))):
        raise applications.ApplicationError('Enter the amount they paid, in naira.')
    return amount.quantize(Decimal('0.01'))


def _flag(value):
    return value is True or str(value).lower() in ('true', '1', 'yes')


class ApproveApplicationView(_Decision):
    """Confirm an application; with `paid_cash`, also record the money handed over."""

    def decide(self, request, registration):
        amount = _amount(request.data.get('amount'))
        return applications.approve(
            request.user, registration,
            note=str(request.data.get('note') or '')[:500],
            paid_cash=_flag(request.data.get('paid_cash')),
            amount=amount,
        )


class GroupCashView(APIView):
    """
    A coordinator's group paid in cash at the venue: the registration
    department records the money and the group's seats are paid and confirmed.
    `registration` is any seat of the group, as the desk list shows it.
    """

    permission_classes = [permissions.IsAuthenticated, HasPermission(Perm.REGISTRATIONS_CASH)]

    def post(self, request, pk):
        seat = (
            applications.desk_queryset(request.user)
            .select_related('event', 'event__scope_node', 'batch')
            .filter(pk=pk, batch__isnull=False).first()
        )
        if seat is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        try:
            amount = _amount(request.data.get('amount'))
            batch = batches.take_cash(request.user, seat.batch, amount=amount)
        except (applications.ApplicationError, batches.BatchError) as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({
            'reference': batch.reference,
            'status': batch.status,
            'amount_paid': str(batch.amount_paid),
            'seats': batch.seats.exclude(status=EventRegistration.Status.CANCELLED).count(),
            'registration': _row(request.user, seat),
        })


class DeclineApplicationView(_Decision):
    def decide(self, request, registration):
        return applications.decline(
            request.user, registration, reason=str(request.data.get('reason') or '')[:500])


class DeskCheckInView(APIView):
    """
    Let someone in from the desk list: the same rules as the scanner. An
    application nobody has confirmed is refused; confirm it first.
    """

    permission_classes = [permissions.IsAuthenticated, HasPermission(Perm.EVENTS_CHECKIN)]

    def post(self, request, pk):
        registration = (
            applications.desk_queryset(request.user)
            .select_related('event').filter(pk=pk).first()
        )
        if registration is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        if not _may_check_in(request.user, registration.event):
            return Response(
                {'detail': 'You cannot check people in to this event.'},
                status=status.HTTP_403_FORBIDDEN)
        result = checkin.scan(registration.event, registration.registration_id, request.user,
                              method='manual', notes='From the registration desk')
        if result['outcome'] not in (checkin.CHECKED_IN, checkin.ALREADY_CHECKED_IN):
            return Response(
                {'detail': _DESK_REFUSALS.get(result['outcome'], 'They cannot be checked in.'),
                 'outcome': result['outcome']},
                status=status.HTTP_409_CONFLICT)
        return Response(_row(request.user, registration))


_DESK_REFUSALS = {
    checkin.CANCELLED: 'This registration was cancelled.',
    checkin.WAITLISTED: 'This person is on the waitlist.',
    checkin.NOT_PAID: 'They have not paid yet. Take their payment first.',
    checkin.NOT_APPROVED: 'Confirm their application first.',
}


# What the spreadsheet holds, in order: (heading, how to get it).
_COLUMNS = [
    ('Ticket', lambda r: r.registration_id),
    ('Name', lambda r: r.attendee_name),
    ('Tribe', lambda r: r.tribe.name if r.tribe_id else ''),
    ('Gender', lambda r: r.attendee_gender),
    ('Age', lambda r: r.attendee_age or ''),
    ('Phone', lambda r: r.attendee_phone),
    ('Email', lambda r: r.attendee_email),
    ('Province', lambda r: r.get_attendee_province_display()),
    ('Parish', lambda r: r.attendee_parish),
    ('Guest', lambda r: 'Yes' if r.is_guest else ''),
    ('Guest church', lambda r: r.guest_church),
    ('Status', lambda r: r.get_status_display()),
    ('Application', lambda r: '' if r.approval_status == Approval.NOT_NEEDED
        else r.get_approval_status_display()),
    ('Payment', lambda r: r.get_payment_status_display()),
    ('Group', lambda r: r.batch.reference if r.batch_id else ''),
    ('Guardian', lambda r: r.guardian_name),
    ('Guardian phone', lambda r: r.guardian_phone),
    ('Medical', lambda r: '; '.join(filter(None, [
        r.medical_conditions, r.allergies, r.medications, r.dietary_restrictions]))),
    ('Registered', lambda r: timezone.localtime(r.created_at).strftime('%Y-%m-%d %H:%M')),
]


def _cell(value):
    """Spreadsheets run a cell that starts with = + - or @ as a formula."""
    value = '' if value is None else str(value)
    return f"'{value}" if value[:1] in ('=', '+', '-', '@') else value


class DeskExportView(APIView):
    """The same people as the list, as a CSV for a spreadsheet or a printer."""

    permission_classes = _DESK

    def get(self, request):
        event = _desk_event(request, request.query_params.get('event'))
        if event is None:
            return Response({'detail': 'Choose an event.'}, status=status.HTTP_400_BAD_REQUEST)
        rows = filtered(request).order_by('attendee_name')
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        name = slugify(event.title) or 'registrations'
        response['Content-Disposition'] = f'attachment; filename="{name}-registrations.csv"'
        # A byte-order mark, so Excel reads the names as UTF-8.
        response.write('﻿')
        writer = csv.writer(response)
        writer.writerow([heading for heading, _ in _COLUMNS])
        for registration in rows.iterator(chunk_size=500):
            writer.writerow([_cell(get(registration)) for _, get in _COLUMNS])
        return response


# ── Tribes ───────────────────────────────────────────────────────────────────

def _tribe(tribe, count=None):
    return {
        'id': str(tribe.id),
        'name': tribe.name,
        'colour': tribe.colour,
        'ink': tribe.ink,
        'member_count': tribe.member_count if count is None else count,
    }


def _tribes_payload(user, event):
    can_manage = applications.can_manage_tribes(user, event)
    if can_manage or applications.sees_whole_event(user, event):
        listed = [_tribe(tribe) for tribe in tribes.with_counts(event)]
        without = tribes.without_tribe(event).count()
    else:
        # Someone who sees only their own part of the event (a province's
        # coordinator) counts only the people they can see.
        mine = applications.desk_queryset(
            user, EventRegistration.objects.filter(event=event)).exclude(status='cancelled')
        counts = dict(mine.filter(tribe__isnull=False).order_by().values('tribe_id').annotate(
            n=Count('pk')).values_list('tribe_id', 'n'))
        listed = [_tribe(tribe, counts.get(tribe.pk, 0))
                  for tribe in Tribe.objects.filter(event=event).order_by('created_at')]
        without = mine.filter(tribe__isnull=True).count()
    return {
        'tribes': listed,
        'without_tribe': without,
        'can_manage': can_manage,
        'suggested': list(tribes.SUGGESTED),
    }


def _refused(exc):
    return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class DeskTribesView(APIView):
    """An event's tribes, with how many are in each; the registration department makes them."""

    permission_classes = _DESK

    def get(self, request, pk):
        event = _desk_event(request, pk)
        if event is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(_tribes_payload(request.user, event))

    def post(self, request, pk):
        event = _desk_event(request, pk)
        if event is None or not applications.can_manage_tribes(request.user, event):
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        try:
            tribe = tribes.create(event, request.data.get('name'), request.data.get('colour'))
        except tribes.TribeError as exc:
            return _refused(exc)
        return Response(_tribe(tribe, 0), status=status.HTTP_201_CREATED)


class DeskGiveTribesView(APIView):
    """Everyone registered with no tribe gets one at random, and is told by email and in the app."""

    permission_classes = _DESK

    def post(self, request, pk):
        event = _desk_event(request, pk)
        if event is None or not applications.can_manage_tribes(request.user, event):
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        try:
            given = tribes.give_missing(event)
        except tribes.TribeError as exc:
            return _refused(exc)
        return Response({'given': given, **_tribes_payload(request.user, event)})


class DeskTribeView(APIView):
    """One tribe: rename it, change its colour, or remove it while nobody is in it."""

    permission_classes = _DESK

    def _tribe(self, request, pk):
        tribe = Tribe.objects.select_related('event', 'event__scope_node').filter(pk=pk).first()
        if tribe is None or _desk_event(request, tribe.event_id) is None:
            return None
        if not applications.can_manage_tribes(request.user, tribe.event):
            return None
        return tribe

    def patch(self, request, pk):
        tribe = self._tribe(request, pk)
        if tribe is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        try:
            tribe = tribes.update(tribe, request.data.get('name'), request.data.get('colour'))
        except tribes.TribeError as exc:
            return _refused(exc)
        return Response(_tribe(tribe, tribe.members.exclude(status='cancelled').count()))

    def delete(self, request, pk):
        tribe = self._tribe(request, pk)
        if tribe is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        try:
            tribes.remove(tribe)
        except tribes.TribeError as exc:
            return _refused(exc)
        return Response(status=status.HTTP_204_NO_CONTENT)
