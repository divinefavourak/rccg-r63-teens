"""
Applying to come to an event, and the registration desk.

Coordinators were slow to register their people in groups, so an event can
take applications (`Event.applications_enabled`): a teen fills in the form
themself, and the registration waits, holding its place, until someone
confirms it.

Who confirms it depends on where the person comes from:

* **Someone in a province.** The registration carries their home node (their
  primary membership, or the province they chose on the form). Whoever holds
  `registrations.approve` at or above that node confirms it: their province
  coordinator, or anyone above.
* **A guest**, from another region or another church, or someone the app has
  no province for. The registration has no node, so it belongs to the event's
  own node, and the registration department (`registration_officer`, held at
  the region) confirms it.

Who sees whom at the desk (`desk_queryset`):

* **The whole event**: anyone who holds `registrations.view` where the event
  is held, at its own node or above. That is the registration department and
  the regional coordinator for a regional camp: every registration, every
  province, every guest, and anyone from outside the region. They can also
  decide every application for it.
* **Their own people**: a province coordinator, who holds the same permissions
  at their province, sees and decides only the people of their province.

Confirming an application is not checking someone in. The person is checked
in at the door (`checkin.scan`, or the desk's own check-in), and an
application that was never confirmed is turned away there until somebody
confirms it. Someone who pays in cash at the venue is confirmed with the money
recorded (`approve(..., paid_cash=True)`), and still checked in separately.

An application holds its place while it waits, so a camp cannot be
over-subscribed by the time it is confirmed, and the teen can already make the
"I'm coming" card. It cannot be paid for until it is confirmed
(`payments.registrations.refusal`). Confirming a free one confirms the place;
a paid one then waits for payment like any registration, and the payment
clock starts at the confirmation, not the application.
"""
import logging
import uuid

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from hierarchy.models import HierarchyNode
from identity.authorization import (
    authority, has_any_permission, has_permission, scope_queryset,
)
from identity.permissions_registry import Perm

from .models import Event, EventRegistration, RegistrationAuditLog

logger = logging.getLogger(__name__)

Approval = EventRegistration.Approval
Status = EventRegistration.Status


class ApplicationError(Exception):
    """The decision cannot be made. The message is for whoever asked."""


# ── Where an application belongs ─────────────────────────────────────────────

def province_node(value):
    """
    The province node a form's province answer names, or None.

    The form still offers the fixed list of provinces (`common.models.Province`),
    and an application from someone the app has not placed is routed by it.
    Matched on the label, which is the node's name, never on an id or a
    hard-coded name.
    """
    if not value or value == EventRegistration.GUEST_PROVINCE:
        return None
    label = dict(EventRegistration.PROVINCE_CHOICES).get(value)
    if not label:
        return None
    return HierarchyNode.objects.filter(node_type='province', name__iexact=label).first()


def region_of(node):
    """The region `node` sits in (itself, if it is one), or None above or without one."""
    if node is None:
        return None
    if node.node_type == 'region':
        return node
    return node.get_ancestors().filter(node_type='region').first()


def home_node(registration):
    """The node whose leaders decide this application: the person's, else the event's."""
    return registration.node or registration.event.scope_node


# The levels whose holders see the whole of an event owned by nobody (one made
# before events had an owner, or one for everyone): the region and above.
_WHOLE_CHURCH = ('national', 'region')


def _held_high(user, code):
    """Does `user` hold `code` at the region, or the national office?"""
    paths = authority(user).paths_for(code)
    if not paths:
        return False
    return HierarchyNode.objects.filter(path__in=paths, node_type__in=_WHOLE_CHURCH).exists()


def sees_whole_event(user, event, code=Perm.REGISTRATIONS_VIEW):
    """
    Does `user` look after the whole of `event`, rather than some of its people?

    True for whoever holds `code` where the event is held, or above it: the
    registration department, the regional coordinator for a regional camp.
    """
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    if event.scope_node_id is None:
        return _held_high(user, code)
    return has_permission(user, code, event.scope_node)


def can_take_cash(user, event):
    """
    May `user` take money in cash for `event` at the venue? The Registration
    Department (or whoever else is given `registrations.cash`) where the event
    is held, or above it. Coordinators confirm applications but do not take money.
    """
    return sees_whole_event(user, event, Perm.REGISTRATIONS_CASH)


def can_manage_tribes(user, event):
    """
    May `user` make `event`'s tribes and give people theirs? The Registration
    Department (`registrations.tribes`) where the event is held, or above it.
    """
    return sees_whole_event(user, event, Perm.REGISTRATIONS_TRIBES)


def can_decide(user, registration):
    """May `user` confirm or decline this application?"""
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    if sees_whole_event(user, registration.event, Perm.REGISTRATIONS_APPROVE):
        return True
    node = registration.node
    if node is None:
        return False
    return has_permission(user, Perm.REGISTRATIONS_APPROVE, node)


# ── What the desk sees ───────────────────────────────────────────────────────

def desk_queryset(user, queryset=None):
    """
    The registrations `user` may see at the registration desk.

    Every registration of an event they look after whole (`sees_whole_event`):
    one held inside a subtree where they hold `registrations.view`, or, for
    the region and above, one owned by nobody. Guests, every province, and
    people from outside the region all included.

    And for everything else, their own people: anyone whose home node is
    inside such a subtree. That is a province coordinator's view of a
    regional camp.
    """
    if queryset is None:
        queryset = EventRegistration.objects.all()
    if user.is_superuser:
        return queryset
    if not has_any_permission(user, Perm.REGISTRATIONS_VIEW):
        return queryset.none()
    people = scope_queryset(queryset, user, Perm.REGISTRATIONS_VIEW, node_field='node')
    events = scope_queryset(
        Event.objects.all(), user, Perm.REGISTRATIONS_VIEW, node_field='scope_node')
    whole = Q(pk__in=people.values('pk')) | Q(event__in=events.values('pk'))
    if _held_high(user, Perm.REGISTRATIONS_VIEW):
        whole |= Q(event__scope_node__isnull=True)
    return queryset.filter(whole)


def desk_events(user):
    """
    The events with anyone in them this user may see at the desk; and, for the
    registration department, every event still to come that they make the
    tribes for, so the tribes can be set up before the first person registers.
    """
    regs = desk_queryset(user)
    shown = Q(pk__in=regs.values('event_id'))
    if user and user.is_authenticated and (
            user.is_superuser or has_any_permission(user, Perm.REGISTRATIONS_TRIBES)):
        upcoming = Event.objects.filter(end_datetime__gt=timezone.now()).exclude(
            status=Event.Status.ARCHIVED).select_related('scope_node')
        ready = [event.pk for event in upcoming if can_manage_tribes(user, event)]
        if ready:
            shown |= Q(pk__in=ready)
    return Event.objects.filter(shown)


def totals(queryset):
    """The numbers at the top of the desk, in one pass over the rows."""
    holds = Q(status__in=EventRegistration.HOLDS_A_PLACE)
    return queryset.aggregate(
        total=Count('id'),
        # Everyone coming, or applying to: what the hall and the kitchen plan for.
        holding_a_place=Count('id', filter=holds),
        applied=Count('id', filter=~Q(approval_status=Approval.NOT_NEEDED)),
        awaiting=Count('id', filter=Q(approval_status=Approval.AWAITING) & holds),
        approved=Count('id', filter=Q(approval_status=Approval.APPROVED)),
        declined=Count('id', filter=Q(approval_status=Approval.DECLINED)),
        confirmed=Count('id', filter=Q(status=Status.CONFIRMED)),
        pending=Count('id', filter=Q(status=Status.PENDING)),
        waitlisted=Count('id', filter=Q(status=Status.WAITLISTED)),
        cancelled=Count('id', filter=Q(status=Status.CANCELLED)),
        checked_in=Count('id', filter=Q(status__in=EventRegistration.ARRIVED)),
        paid=Count('id', filter=Q(payment_status=EventRegistration.PaymentStatus.PAID)),
        guests=Count('id', filter=Q(is_guest=True) & holds),
        male=Count('id', filter=Q(attendee_gender='male') & holds),
        female=Count('id', filter=Q(attendee_gender='female') & holds),
        groups=Count('id', filter=Q(batch__isnull=False) & holds),
    )


def by_province(queryset):
    """
    How many hold a place, per province, guests apart: `[{name, count}]`.

    The province is the one the attendee gave, which every registration has,
    rather than the node, which older ones lack.

    Every province with anyone in it has a row, so the desk can pick it: one
    whose people were all declined or cancelled is there with a count of 0.
    """
    labels = dict(EventRegistration.PROVINCE_CHOICES)
    holds = Q(status__in=EventRegistration.HOLDS_A_PLACE)
    rows = (
        queryset.values('attendee_province')
        .annotate(count=Count('id', filter=holds), awaiting=Count(
            'id', filter=holds & Q(approval_status=Approval.AWAITING)))
        .order_by('-count', 'attendee_province')
    )
    return [
        {
            'province': row['attendee_province'],
            'name': ('Guests' if row['attendee_province'] == EventRegistration.GUEST_PROVINCE
                     else labels.get(row['attendee_province']) or row['attendee_province']
                     or 'Not given'),
            'count': row['count'],
            'awaiting': row['awaiting'],
        }
        for row in rows
    ]


# ── Deciding ─────────────────────────────────────────────────────────────────

def _locked(registration):
    return (
        EventRegistration.objects.select_for_update(of=('self',))
        .select_related('event')
        .get(pk=registration.pk)
    )


def approve(user, registration, note='', paid_cash=False, amount=None):
    """
    Confirm an application. A free one, or one already paid for, is confirmed
    outright; a paid one is left for the teen to pay, from now.

    `paid_cash` is for the desk at the venue: the person handed over the money,
    so it is recorded as paid and the place confirmed in the same step. It works
    on any registration still owing, an application or not. It does not check
    them in: that is still done at the door.

    Returns the registration. Raises `ApplicationError` with the reason it cannot.
    """
    from payments import cash as cash_rules
    from payments.models import Payment

    if paid_cash:
        # Asked first, so someone who may not take cash cannot set off the
        # gateway work below.
        if not can_take_cash(user, registration.event):
            raise ApplicationError(
                'Only the registration department takes payment in cash at the venue.')
        # A checkout they already paid is recorded first; then nothing is owed.
        cash_rules.settle_open_checkouts(Payment.objects.filter(registration=registration))
    with transaction.atomic():
        if paid_cash:
            # Payments before the registration: the order a gateway success
            # takes them in (`services._complete`), so the two cannot deadlock.
            try:
                cash_rules.retire_checkouts(
                    Payment.objects.filter(registration=registration), user)
            except cash_rules.CashRefused as exc:
                raise ApplicationError(str(exc))
        registration = _locked(registration)
        if paid_cash:
            try:
                cash_rules.refuse_new_checkouts(
                    Payment.objects.filter(registration=registration))
            except cash_rules.CashRefused as exc:
                raise ApplicationError(str(exc))
        if registration.status == Status.CANCELLED:
            raise ApplicationError('This application was withdrawn or cancelled.')
        awaiting = registration.approval_status == Approval.AWAITING
        owes = (not registration.event.is_free
                and registration.payment_status != EventRegistration.PaymentStatus.PAID)
        if paid_cash and not owes:
            paid_cash = False
            if not awaiting:
                raise ApplicationError('There is nothing left to pay on this ticket.')
        if not awaiting and not paid_cash:
            if registration.approval_status == Approval.APPROVED:
                return registration
            raise ApplicationError('This is not an application waiting to be confirmed.')
        if paid_cash and not can_take_cash(user, registration.event):
            raise ApplicationError(
                'Only the registration department takes payment in cash at the venue.')
        if paid_cash and registration.receipts.filter(status='submitted').exists():
            # Verifying that receipt later would record the money a second time.
            raise ApplicationError(
                'A transfer receipt for this ticket is waiting to be checked. Verify or '
                'reject it first, then take cash for what is still owed.')
        if paid_cash and registration.batch_id:
            raise ApplicationError(
                'This place is part of a coordinator’s group. Take the money against the '
                'group, not the seat.')
        if paid_cash and registration.status == Status.WAITLISTED:
            raise ApplicationError(
                'This person is on the waitlist. Give them a place before taking their money.')

        before = {'approval_status': registration.approval_status, 'status': registration.status,
                  'payment_status': registration.payment_status}
        fields = ['updated_at']
        if awaiting:
            registration.approval_status = Approval.APPROVED
            registration.approved_by = user
            registration.approved_at = timezone.now()
            fields += ['approval_status', 'approved_by', 'approved_at']
        if paid_cash:
            charge = registration.amount_due or registration.event.price or 0
            already = registration.amount_paid or 0
            outstanding = max(charge - already, 0)
            received = amount if amount is not None else outstanding
            if received >= cash_rules.MAX_CASH:
                raise ApplicationError('That is more than one cash payment can record.')
            if received < outstanding:
                # Part of the money is not the ticket: marking it paid would
                # let them in and hide what is still owed.
                raise ApplicationError(
                    f'They owe ₦{outstanding:,.0f}. Take the full amount before marking it paid.')
            who = user.get_full_name() or user.username
            # A payment like any other, so reconciliation and the ledger count
            # the cash (`payments.receipts.summary`, channel `cash`).
            from payments.models import Payment
            payment = Payment.objects.create(
                reference=f'CASH-{registration.registration_id}-{uuid.uuid4().hex[:6].upper()}',
                amount=received,
                currency='NGN',
                status=Payment.Status.SUCCESS,
                channel='cash',
                registration=registration,
                description=f'{registration.event.title}: cash at the venue for '
                            f'{registration.registration_id}',
                payer_email=registration.attendee_email or '',
                payer_name=registration.attendee_name or '',
                completed_at=timezone.now(),
                metadata={'received_by': str(user.pk), 'received_by_name': who},
            )
            registration.payment_status = EventRegistration.PaymentStatus.PAID
            # Added to what came in earlier (a part-paid transfer), not instead of it.
            registration.amount_paid = already + received
            registration.payment = payment
            registration.payment_reference = payment.reference
            line = (f'Paid ₦{received:,.0f} in cash at the venue, '
                    f'received by {who} on {timezone.localdate():%d %b %Y}.')
            registration.internal_notes = '\n'.join(
                filter(None, [registration.internal_notes, line]))
            fields += ['payment_status', 'amount_paid', 'payment', 'payment_reference',
                       'internal_notes']
        registration.save(update_fields=fields)

        confirmed = False
        # Waitlisted stays waitlisted: confirming who someone is does not make
        # the hall bigger.
        if registration.is_paid and registration.status == Status.PENDING:
            registration.confirm(user)
            confirmed = True
        RegistrationAuditLog.objects.create(
            registration=registration,
            user=user,
            action=RegistrationAuditLog.ActionType.STATUS_CHANGE,
            old_values=before,
            new_values={'approval_status': registration.approval_status,
                        'status': registration.status,
                        'payment_status': registration.payment_status,
                        **({'paid_cash': str(registration.amount_paid)} if paid_cash else {}),
                        **({'note': note} if note else {})},
        )
        transaction.on_commit(lambda: _announce_approved(registration, confirmed))
        return registration


def decline(user, registration, reason=''):
    """Turn an application down and give its place back."""
    with transaction.atomic():
        registration = _locked(registration)
        if registration.approval_status == Approval.DECLINED:
            return registration
        if registration.approval_status != Approval.AWAITING:
            raise ApplicationError('This is not an application waiting to be confirmed.')
        if registration.payment_status == EventRegistration.PaymentStatus.PAID:
            raise ApplicationError(
                'This person has paid. Ask the organisers to refund them before declining.')
        before = {'approval_status': registration.approval_status, 'status': registration.status}
        registration.approval_status = Approval.DECLINED
        registration.save(update_fields=['approval_status', 'updated_at'])
        registration.cancel(user, reason=reason or 'The application was not accepted.')
        RegistrationAuditLog.objects.create(
            registration=registration,
            user=user,
            action=RegistrationAuditLog.ActionType.CANCEL,
            old_values=before,
            new_values={'approval_status': Approval.DECLINED, 'status': registration.status,
                        'reason': reason},
        )
        transaction.on_commit(lambda: _announce_declined(registration, reason))
        return registration


def _announce_approved(registration, confirmed):
    from . import notifications
    from .email_service import EventEmailService
    try:
        if confirmed:
            EventEmailService.send_registration_confirmed(registration)
            notifications.notify_registration_confirmed(registration)
        else:
            notifications.notify_application_approved(registration)
    except Exception:
        logger.exception('Could not tell %s their application was confirmed',
                         registration.registration_id)


def _announce_declined(registration, reason):
    from . import notifications
    try:
        notifications.notify_application_declined(registration, reason)
    except Exception:
        logger.exception('Could not tell %s their application was declined',
                         registration.registration_id)
