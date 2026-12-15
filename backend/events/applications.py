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

The registration department sees everyone who registered or applied for the
events in its part of the church, with the totals (`desk_queryset`,
`totals`). A province coordinator, who holds the same permissions at their
province, sees their own people.

An application holds its place while it waits, so a camp cannot be
over-subscribed by the time it is confirmed, and the teen can already make the
"I'm coming" card. It cannot be paid for until it is confirmed
(`payments.registrations.refusal`). Confirming a free one confirms the place;
a paid one then waits for payment like any registration, and the payment
clock starts at the confirmation, not the application.
"""
import logging

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from hierarchy.models import HierarchyNode
from identity.authorization import has_any_permission, has_permission, scope_queryset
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


def home_node(registration):
    """The node whose leaders decide this application: the person's, else the event's."""
    return registration.node or registration.event.scope_node


def can_decide(user, registration):
    """May `user` confirm or decline this application?"""
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    node = home_node(registration)
    if node is None:
        # An unscoped (legacy) event with a guest: anyone who confirms
        # applications anywhere may, as anyone who manages events may run it.
        return has_any_permission(user, Perm.REGISTRATIONS_APPROVE)
    return has_permission(user, Perm.REGISTRATIONS_APPROVE, node)


# ── What the desk sees ───────────────────────────────────────────────────────

def desk_queryset(user, queryset=None):
    """
    The registrations `user` may see at the registration desk.

    Their own people: anyone whose home node is inside a subtree where they
    hold `registrations.view`. And the registrations that belong to the event
    rather than a person (guests, people with no province): those of events
    owned inside that subtree, or of events owned by nobody.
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
    return queryset.filter(
        Q(pk__in=people.values('pk'))
        | Q(node__isnull=True, event__in=events.values('pk'))
        | Q(node__isnull=True, event__scope_node__isnull=True)
    )


def desk_events(user):
    """The events with anyone in them this user may see at the desk."""
    regs = desk_queryset(user)
    return Event.objects.filter(pk__in=regs.values('event_id'))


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
    """
    labels = dict(EventRegistration.PROVINCE_CHOICES)
    rows = (
        queryset.filter(status__in=EventRegistration.HOLDS_A_PLACE)
        .values('attendee_province')
        .annotate(count=Count('id'), awaiting=Count(
            'id', filter=Q(approval_status=Approval.AWAITING)))
        .order_by('-count')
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


def approve(user, registration, note=''):
    """
    Confirm an application. A free one, or one already paid for, is confirmed
    outright; a paid one is left for the teen to pay, from now. Returns the
    registration. Raises `ApplicationError` with the reason it cannot.
    """
    with transaction.atomic():
        registration = _locked(registration)
        if registration.approval_status == Approval.APPROVED:
            return registration
        if registration.approval_status != Approval.AWAITING:
            raise ApplicationError('This is not an application waiting to be confirmed.')
        if registration.status == Status.CANCELLED:
            raise ApplicationError('This application was withdrawn or cancelled.')

        before = {'approval_status': registration.approval_status, 'status': registration.status}
        registration.approval_status = Approval.APPROVED
        registration.approved_by = user
        registration.approved_at = timezone.now()
        registration.save(update_fields=[
            'approval_status', 'approved_by', 'approved_at', 'updated_at'])
        confirmed = False
        if registration.is_paid and registration.status in (Status.PENDING, Status.WAITLISTED):
            # Waitlisted stays waitlisted: confirming who someone is does not
            # make the hall bigger.
            if registration.status == Status.PENDING:
                registration.confirm(user)
                confirmed = True
        RegistrationAuditLog.objects.create(
            registration=registration,
            user=user,
            action=RegistrationAuditLog.ActionType.STATUS_CHANGE,
            old_values=before,
            new_values={'approval_status': Approval.APPROVED, 'status': registration.status,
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
