"""
Event lifecycle notifications.

`docs/07-feature-specifications.md` §10 lists "event lifecycle (confirmation,
reminder, changes)" among the types the central service must carry, and names
"email/SMS for transactional fallback (tickets, payment)" as a *fallback* — not
the primary channel.

So this module adds push + inbox alongside the existing e-mails; it does not
replace them. A teen on a Nigerian mobile connection may miss the push and find
the e-mail, or miss the e-mail and find the inbox. Both paths stay open.

**Type choice matters here.** Confirmations and tickets are `TRANSACTIONAL` —
quiet-hours exempt, because a teen who just paid at 22:00 is staring at the screen
waiting for their ticket. Reminders and change announcements are `EVENT` — they
respect quiet hours, because nothing about them cannot wait until morning.

Registrations may have **no user** (`EventRegistration.user` is nullable — a
coordinator can register an attendee who has no account). Those get the e-mail
only. Every function here is a no-op rather than an error in that case: a
notification failure must never break a registration.
"""
import logging

from common.dates import app_timezone
from notifications.models import NotificationType
from notifications.services import send

logger = logging.getLogger(__name__)


def _event_link(event):
    return f'/events/{event.id}'


def _ticket_link(registration):
    return f'/events/{registration.event_id}/ticket/{registration.id}'


def _base_data(registration):
    return {
        'event_id': str(registration.event_id),
        'registration_id': str(registration.id),
        'event_title': registration.event.title,
    }


def _when_and_where(event):
    """'Friday 18 December at 10:00, Redemption Camp', in the app timezone."""
    # Not `timezone.localtime`: that is settings.TIME_ZONE, which is UTC, and
    # would send the teen an hour early.
    starts_at = event.start_datetime.astimezone(app_timezone())
    when = f'{starts_at:%A} {starts_at.day} {starts_at:%B} at {starts_at:%H:%M}'
    return f'{when}, {event.venue}' if event.venue else when


def notify_registration_received(registration):
    """
    Registration created, payment (if any) still outstanding.

    Worth its own message because unpaid registrations expire (after
    `UNPAID_REGISTRATION_HOLD_HOURS`, 24 unless set otherwise) and
    release their capacity (`docs/07` §9) — a teen who does not know that loses
    their place silently.
    """
    if registration.user_id is None:
        return None

    event = registration.event
    title = 'Registration received'
    if registration.status == registration.Status.WAITLISTED:
        # No place yet, so nothing is held and there is nothing to pay for.
        body = (f'{event.title} is full, so you are on the waitlist. '
                f'We will tell you if a place opens up.')
    elif registration.awaiting_approval:
        title = 'Application sent'
        who = ('The registration team' if registration.is_guest or registration.node_id is None
               else 'Your coordinator')
        body = (f'Your application for {event.title} is in, and your place is held. '
                f'{who} will confirm it.')
        if not registration.is_paid:
            body += ' You can pay once it is confirmed.'
        body += ' Make your "I\'m coming" card from your ticket and share it.'
    elif registration.is_paid:
        body = f'You are registered for {event.title}.'
    else:
        # The deadline is a setting, and 0 means the place is never given up:
        # say the real number, or no deadline at all.
        from payments.registrations import hold_hours
        hours = hold_hours()
        within = f' within {hours} hour{"" if hours == 1 else "s"}' if hours else ''
        body = (f'Your place at {event.title} is held. '
                f'Complete payment{within} to confirm it.')
    body += f' It is on {_when_and_where(event)}.'
    # Where they will sleep, or that there is no bed left: said at the moment
    # they register, not discovered on arrival.
    from . import bedspaces
    body += bedspaces.describe(registration)
    if registration.tribe_id:
        body += f' Your tribe is {registration.tribe.name}.'
    body += f' Your registration ID is {registration.registration_id}.'

    return send(
        registration.user,
        NotificationType.TRANSACTIONAL,
        title,
        body,
        deep_link=_ticket_link(registration),
        data={**_base_data(registration), 'payment_status': registration.payment_status},
        dedupe_key=f'event:registration_received:{registration.id}',
        # Called from a request: the teen, or the door, must not wait on it.
        defer_push=True,
    )


def notify_tribe_given(registration):
    """
    Their tribe, given by the registration department to someone who registered
    before the event had tribes (`tribes.give_missing`). Sent from a thread of
    its own, so the push goes out here and now.
    """
    if registration.user_id is None or not registration.tribe_id:
        return None
    return send(
        registration.user,
        NotificationType.TRANSACTIONAL,
        f'You are in {registration.tribe.name}!',
        f'Your tribe for {registration.event.title} is {registration.tribe.name}. '
        f'It is on your ticket.',
        deep_link=_ticket_link(registration),
        data={**_base_data(registration), 'tribe': registration.tribe.name,
              'tribe_colour': registration.tribe.colour},
        dedupe_key=f'event:tribe_given:{registration.id}:{registration.tribe_id}',
    )


def notify_registration_confirmed(registration):
    """Confirmed and ticketed. Quiet-hours exempt: they are waiting for this."""
    if registration.user_id is None:
        return None

    return send(
        registration.user,
        NotificationType.TRANSACTIONAL,
        'You are in!',
        f'Your place at {registration.event.title} is confirmed. '
        f'Your QR ticket is ready.',
        deep_link=_ticket_link(registration),
        data=_base_data(registration),
        dedupe_key=f'event:registration_confirmed:{registration.id}',
        # Called from a request: the teen, or the door, must not wait on it.
        defer_push=True,
    )


def notify_application_approved(registration):
    """
    An application was confirmed and the place still has to be paid for. (A
    free one is confirmed outright, and gets `notify_registration_confirmed`.)
    """
    if registration.user_id is None:
        return None

    event = registration.event
    if registration.status == registration.Status.WAITLISTED:
        # Confirmed who they are, but the event is full: no place yet, and
        # nothing to pay for until one opens.
        return send(
            registration.user,
            NotificationType.TRANSACTIONAL,
            'Your application is confirmed',
            f'{event.title} is full, so you are on the waiting list. We will tell you '
            f'if a place opens up.',
            deep_link=_ticket_link(registration),
            data={**_base_data(registration), 'approval_status': registration.approval_status},
            dedupe_key=f'event:application_approved:{registration.id}',
            defer_push=True,
        )

    from payments.registrations import pay_by
    # Only a deadline that is enforced: a bank transfer has none.
    deadline = pay_by(registration)
    within = ''
    if deadline is not None:
        from common.dates import app_timezone
        local = deadline.astimezone(app_timezone())
        within = f' by {local:%A} {local.day} {local:%B} at {local:%H:%M}'
    if event.pays_manually:
        how = 'Pay by bank transfer and upload the receipt from your ticket'
    else:
        how = 'Pay from your ticket'
    return send(
        registration.user,
        NotificationType.TRANSACTIONAL,
        'Your application is confirmed',
        f'You can come to {event.title}. {how}{within} to keep your place.',
        deep_link=_ticket_link(registration),
        data={**_base_data(registration), 'approval_status': registration.approval_status},
        dedupe_key=f'event:application_approved:{registration.id}',
        defer_push=True,
    )


def notify_application_declined(registration, reason=''):
    """An application was turned down; its place is given back."""
    if registration.user_id is None:
        return None

    body = f'Your application for {registration.event.title} was not accepted.'
    if reason:
        body += f' {reason.strip().rstrip(".")}.'
    body += ' Speak to your coordinator if you think this is a mistake.'
    return send(
        registration.user,
        NotificationType.EVENT,
        'About your application',
        body,
        deep_link=_ticket_link(registration),
        data={**_base_data(registration), 'approval_status': registration.approval_status},
        dedupe_key=f'event:application_declined:{registration.id}',
        defer_push=True,
    )


def application_deciders(registration):
    """
    Who to tell that an application is waiting: whoever holds
    `registrations.approve` closest to the person.

    For someone from a province, their province coordinators (or, if the
    province has none, whoever is next up). For a guest, whose application
    belongs to the event, those who hold it where the event is held: the
    registration department and the regional coordinator. Not everyone up the
    tree, so a regional office is not woken by every application in every
    province.
    """
    from django.db.models import Q as _Q
    from django.utils import timezone as _tz
    from identity.models import RoleAssignment
    from identity.permissions_registry import Perm

    from hierarchy.models import HierarchyNode

    node = registration.node or registration.event.scope_node
    if node is None:
        # An event no area owns: those who see it whole are the holders at the
        # national office, or failing that at a region (as sees_whole_event).
        chain = [
            HierarchyNode.objects.filter(node_type=kind)
            for kind in ('national', 'region')
        ]
    else:
        chain = [node, *reversed(list(node.get_ancestors()))]
    today = _tz.localdate()
    for level in chain:
        where = {'node__in': level} if node is None else {'node': level}
        holders = (
            RoleAssignment.objects.filter(
                **where, is_active=True, start_date__lte=today,
                role__role_permissions__permission__code=Perm.REGISTRATIONS_APPROVE,
                user__is_active=True,
            )
            .filter(_Q(end_date__isnull=True) | _Q(end_date__gte=today))
            .exclude(user_id=registration.user_id)
            .select_related('user')
        )
        users = {a.user_id: a.user for a in holders}
        if users:
            return list(users.values())
    return []


def notify_application_waiting(registration):
    """
    Tell the people who confirm it that an application has come in, with a
    link straight to the event on the registration desk.
    """
    if not registration.awaiting_approval:
        return []
    event = registration.event
    if registration.is_guest:
        where = f'a guest from {registration.guest_church}' if registration.guest_church \
            else 'a guest'
    else:
        where = registration.get_attendee_province_display() or 'your province'
    body = (f'{registration.attendee_name} ({where}) has applied to come to {event.title}. '
            f'Open the registration desk to confirm them.')
    sent = []
    try:
        deciders = application_deciders(registration)
    except Exception:
        # A notification failure must never break a registration.
        logger.exception('Could not find who confirms %s', registration.registration_id)
        return sent
    for user in deciders:
        sent.append(send(
            user,
            NotificationType.EVENT,
            'New application',
            body,
            deep_link=f'/console/desk/{event.id}',
            data={**_base_data(registration), 'kind': 'application_waiting'},
            dedupe_key=f'event:application_waiting:{registration.id}',
            defer_push=True,
        ))
    return sent


def notify_payment_received(registration, place_gone=False):
    """
    Squad confirmed the payment. Quiet-hours exempt: whoever just paid is
    looking at the ticket, waiting for it to change.

    `place_gone` is the rare case of a place that was released for not being
    paid, then paid for after someone else took it.
    """
    if registration.user_id is None:
        return None

    title = registration.event.title
    if place_gone:
        heading = 'Payment received, but the event is full'
        body = (f'We received your payment for {title}, but your place had '
                f'already been released and the event is now full. '
                f'An organiser will contact you about a refund.')
    else:
        from . import bedspaces
        heading = 'Payment received'
        body = (f'We received your payment for {title}. Your place is '
                f'confirmed and your QR ticket is ready.')
        body += bedspaces.describe(registration)

    return send(
        registration.user,
        NotificationType.TRANSACTIONAL,
        heading,
        body,
        deep_link=_ticket_link(registration),
        data={**_base_data(registration), 'payment_status': registration.payment_status},
        dedupe_key=f'event:payment_received:{registration.id}',
        # Called from the webhook: Squad must not wait on a push.
        defer_push=True,
    )


def notify_group_paid(batch):
    """
    A coordinator's group is paid for and every seat confirmed. The codes were
    theirs to see from the start; this is the moment to hand them out, so the
    message opens the group, where each code copies with a tap.
    """
    user = batch.created_by
    if user is None:
        return None
    seats = batch.seats.exclude(status='cancelled').count()
    return send(
        user,
        NotificationType.TRANSACTIONAL,
        'Your group is paid',
        f'{batch.event.title}: all {seats} tickets for {batch.reference} are confirmed. '
        f'Open the group to copy or share the codes.',
        deep_link=f'/console/groups/{batch.id}',
        data={'event_id': str(batch.event_id), 'batch_id': str(batch.id),
              'event_title': batch.event.title},
        dedupe_key=f'event:group_paid:{batch.id}',
        # Called from the webhook or a receipt review: neither waits on a push.
        defer_push=True,
    )


def notify_place_released(registration):
    """
    The place was held for payment and given up when the time ran out. Said
    plainly, with the way back: the ticket can still be paid for while the
    event has room.
    """
    if registration.user_id is None:
        return None

    return send(
        registration.user,
        NotificationType.EVENT,
        'Your place was released',
        f'Your place at {registration.event.title} was not paid for in time, '
        f'so it was released. If there is still room, you can pay from your '
        f'ticket to get it back.',
        deep_link=_ticket_link(registration),
        data=_base_data(registration),
        dedupe_key=f'event:place_released:{registration.id}',
    )


def notify_status_changed(registration, old_status, new_status):
    """
    A registration's status moved (waitlist promotion, cancellation, ...).

    Waitlist promotion is `TRANSACTIONAL`: a promoted teen usually has a deadline
    to claim the place, and holding that behind quiet hours could cost them it.
    Everything else is an ordinary `EVENT` notification.
    """
    if registration.user_id is None or old_status == new_status:
        return None

    Status = registration.Status
    promoted = old_status == Status.WAITLISTED and new_status in (
        Status.CONFIRMED, Status.PENDING,
    )

    if promoted:
        title = 'A place opened up'
        body = (f'A place at {registration.event.title} is yours. '
                f'Confirm it to keep it.')
        notification_type = NotificationType.TRANSACTIONAL
    elif new_status == Status.CANCELLED:
        title = 'Registration cancelled'
        body = f'Your registration for {registration.event.title} has been cancelled.'
        notification_type = NotificationType.EVENT
    else:
        title = 'Registration updated'
        body = (f'Your registration for {registration.event.title} is now '
                f'{registration.get_status_display().lower()}.')
        notification_type = NotificationType.EVENT

    return send(
        registration.user,
        notification_type,
        title,
        body,
        deep_link=_ticket_link(registration),
        data={**_base_data(registration),
              'old_status': old_status, 'new_status': new_status},
        # Keyed on the transition, not just the registration: a teen who is
        # waitlisted, promoted, and later cancelled must hear about each move.
        dedupe_key=f'event:status:{registration.id}:{old_status}:{new_status}',
        # Called from a request: the teen, or the door, must not wait on it.
        defer_push=True,
    )


def notify_checked_in(registration):
    """
    The ticket was scanned at the door and accepted.

    Sent so the teen's own phone answers the scan: their ticket turns to
    "Checked in" in front of them instead of a volunteer saying "you're fine, go
    in" while the screen still shows a QR code. `TRANSACTIONAL`, because it is the
    result of something that happened seconds ago and an evening event can easily
    start inside quiet hours.
    """
    if registration.user_id is None:
        return None

    first_name = (registration.attendee_name or '').strip().split(' ')[0]
    return send(
        registration.user,
        NotificationType.TRANSACTIONAL,
        'You’re checked in',
        f'Welcome to {registration.event.title}{", " + first_name if first_name else ""}.',
        deep_link=_ticket_link(registration),
        data=_base_data(registration),
        dedupe_key=f'event:checked_in:{registration.id}',
        # Called from a request: the teen, or the door, must not wait on it.
        defer_push=True,
    )


def _live_registrations(event):
    """Registrations that still care about this event."""
    Status = event.registrations.model.Status
    return (
        event.registrations
        # Checked in most of all: they are at the venue, and a change made during
        # the event is made for them.
        .filter(status__in=[Status.PENDING, Status.CONFIRMED, Status.WAITLISTED,
                            Status.CHECKED_IN])
        .exclude(user__isnull=True)
        .select_related('user', 'event')
    )


def notify_event_changed(event, summary):
    """
    Something about the event moved — time, venue, details.

    Goes to everyone still holding a place, including the waitlist: a waitlisted
    teen deciding whether to keep waiting deserves to know the venue changed.
    """
    sent = 0
    for registration in _live_registrations(event).iterator():
        notification = send(
            registration.user,
            NotificationType.EVENT,
            f'Update: {event.title}',
            summary,
            deep_link=_event_link(event),
            data=_base_data(registration),
            # `updated_at` in the key so a *second* change is a second message,
            # while a retried task is not.
            dedupe_key=f'event:changed:{event.id}:{event.updated_at.isoformat()}',
        )
        if notification:
            sent += 1
    return sent


def notify_event_update(update, users):
    """
    Something the organisers posted during the event (`programme.post_update`),
    to each of `users`. One person's failure never stops the rest.
    """
    sent = 0
    for user in users:
        try:
            notification = send(
                user,
                NotificationType.EVENT,
                update.title,
                update.body or update.event.title,
                deep_link=_event_link(update.event),
                data={'event_id': str(update.event_id), 'event_title': update.event.title,
                      'kind': 'event_update'},
                dedupe_key=f'event:update:{update.id}',
            )
        except Exception:
            logger.exception('Event update %s failed for user %s', update.id, user.pk)
            continue
        if notification:
            sent += 1
    return sent


def notify_event_cancelled(event):
    sent = 0
    for registration in _live_registrations(event).iterator():
        notification = send(
            registration.user,
            NotificationType.EVENT,
            f'{event.title} has been cancelled',
            'We are sorry. If you paid, a refund is being processed.',
            deep_link=_event_link(event),
            data=_base_data(registration),
            dedupe_key=f'event:cancelled:{event.id}',
        )
        if notification:
            sent += 1
    return sent


def notify_event_reminder(event):
    """
    The day-before reminder. Confirmed attendees only — reminding a teen to turn up
    to an event they have not paid for reads as a dunning notice, not a kindness.
    """
    Status = event.registrations.model.Status
    registrations = (
        event.registrations
        .filter(status=Status.CONFIRMED)
        .exclude(user__isnull=True)
        .select_related('user', 'event')
    )

    # Rendered in the app timezone, not UTC: "starts Saturday at 09:00" must be the
    # time the teen will actually walk in, not the stored instant.
    starts_at = event.start_datetime.astimezone(app_timezone())

    sent = 0
    for registration in registrations.iterator():
        notification = send(
            registration.user,
            NotificationType.EVENT,
            f'Coming up: {event.title}',
            f'{event.title} starts {starts_at.strftime("%A at %H:%M")}. '
            f'Have your QR ticket ready.',
            deep_link=_ticket_link(registration),
            data=_base_data(registration),
            # One reminder per registration, ever — the task's window may overlap.
            dedupe_key=f'event:reminder:{registration.id}',
        )
        if notification:
            sent += 1
    return sent
