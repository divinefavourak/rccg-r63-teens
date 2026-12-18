"""
Group registration: a coordinator registers a headcount for an event and
pays for it once.

A batch is a number of seats, so many for boys and so many for girls. Each
seat is an `EventRegistration` with a ticket number and a claim code, and no
attendee yet. The coordinator hands the codes out; the teen opens the app and
claims their seat with the code (`claim`), which files it under their account
and fills in who they are. Seats made before codes grew to eight characters
are claimed with their ticket number and code together.

A seat need not be claimed at all. Children usually have no phone of their
own, so the coordinator puts the child's name and age and a parent's name
and phone on the seat (`name_seats`), and the check-in desk finds it by its
ticket number or the child's name.

* The price of a seat is the event's price, or its group price when the
  headcount reaches the event's group threshold. It is fixed on the batch
  when the batch is made or resized.
* Seats hold places like any registration, so a batch is refused when it
  would take the event past its capacity. A batch never goes on the waiting
  list.
* A batch is paid when the successful `Payment`s against it add up to what
  it owes, whether they came through the gateway or from a receipt someone
  checked (`payments/receipts.py`). Only then are its seats paid and
  confirmed. Its unpaid seats are not given up after the hold that applies to
  a teen's own registration (`payments.registrations.expire_unpaid`):
  transfers take days to be checked.
"""
import logging
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone
from django.utils.crypto import constant_time_compare, get_random_string

from identity.authorization import has_permission
from identity.permissions_registry import Perm

from . import bedspaces
from .models import Event, EventRegistration, RegistrationAuditLog, RegistrationBatch

logger = logging.getLogger(__name__)

Status = EventRegistration.Status
PaymentStatus = EventRegistration.PaymentStatus
BatchStatus = RegistrationBatch.Status

# Letters and digits that cannot be misread for one another: no 0/O, 1/l/I.
# Upper case only, since a coordinator reads them out loud.
_CODE_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
# Eight characters from 32 is about a million million codes, so a code alone
# is enough to find a seat; claims are throttled per account on top of that.
# Seats made before were given six, and are claimed with their ticket number.
CLAIM_CODE_LENGTH = 8
LEGACY_CLAIM_CODE_LENGTH = 6
_REFERENCE_LENGTH = 6

# A sanity limit on one batch, not a business rule.
MAX_SEATS = 2000

GENDERS = ('male', 'female')


class BatchError(Exception):
    """
    The request cannot be done. The message is for whoever asked; `code`, when
    set, tells an app what to do next (`ticket_needed`: ask for the ticket
    number too).
    """

    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


def normalise_code(value):
    """A claim code as typed: spaces, dashes and case do not matter."""
    return ''.join(ch for ch in str(value or '') if ch.isalnum()).upper()


def display_code(code):
    """A claim code as shown and read out: an eight-character one in two halves."""
    code = code or ''
    return f'{code[:4]}-{code[4:]}' if len(code) == CLAIM_CODE_LENGTH else code


# ── Price ────────────────────────────────────────────────────────────────────

def unit_price(event, headcount):
    """What one seat costs in a batch of `headcount`."""
    if event.is_free:
        return Decimal('0')
    price = Decimal(event.current_price or 0)
    if (event.group_discount_price is not None and event.group_discount_threshold
            and headcount >= event.group_discount_threshold):
        price = min(price, Decimal(event.group_discount_price))
    return price


def quote(event, male, female):
    headcount = male + female
    price = unit_price(event, headcount)
    discounted = (
        not event.is_free and price < Decimal(event.current_price or 0))
    return {
        'headcount': headcount,
        'unit_price': price,
        'amount_due': price * headcount,
        'group_discount_applied': discounted,
        'regular_price': Decimal(event.current_price or 0),
    }


# ── Who may ──────────────────────────────────────────────────────────────────

def can_manage(user, batch_or_node):
    """May `user` run batches for this node: `events.manage` at or above it."""
    node = getattr(batch_or_node, 'node', batch_or_node)
    return has_permission(user, Perm.EVENTS_MANAGE, node)


def refusal(event, node, user, headcount):
    """Why a batch of `headcount` cannot be made now, or None when it can."""
    if not event.group_registration_enabled:
        return 'This event does not take group registrations.'
    if event.status != 'published':
        return 'This event is not published yet.'
    if event.registration_status != Event.RegistrationStatus.OPEN:
        return 'Registration is not open for this event.'
    if event.is_past:
        return 'This event has ended.'
    if headcount < 1:
        return 'Register at least one person.'
    if headcount > MAX_SEATS:
        return f'A group can have at most {MAX_SEATS} people. Split it into two.'
    if not can_manage(user, node):
        return 'You do not manage that part of the church.'
    return None


# ── Making and changing a batch ──────────────────────────────────────────────

def _code(length):
    return get_random_string(length, _CODE_ALPHABET)


def _new_reference():
    for _ in range(10):
        reference = f'GRP-{_code(_REFERENCE_LENGTH)}'
        if not RegistrationBatch.objects.filter(reference=reference).exists():
            return reference
    raise RuntimeError('Could not find a free batch reference.')


def _check_room(event, extra):
    if event.max_attendees and event.places_taken + extra > event.max_attendees:
        left = max(event.max_attendees - event.places_taken, 0)
        raise BatchError(
            f'The event has {left} place{"" if left == 1 else "s"} left, '
            f'so it cannot take {extra} more.')


def _add_seats(batch, event, gender, count, user):
    """Make `count` seats for `gender`. Inside the caller's transaction."""
    free = event.is_free
    taken = batch.seats.count()
    for n in range(1, count + 1):
        seat = EventRegistration(
            event=event,
            batch=batch,
            node=batch.node,
            registered_by=user,
            registration_type=EventRegistration.RegistrationType.BULK,
            attendee_name=f'{batch.node.name} · seat {taken + n}',
            attendee_gender=gender,
            amount_due=None if free else batch.unit_price,
            payment_status=PaymentStatus.NOT_REQUIRED if free else PaymentStatus.PENDING,
            guardian_consent=batch.consent_attested,
            consent_timestamp=timezone.now() if batch.consent_attested else None,
        )
        for _ in range(5):
            seat.claim_code = _code(CLAIM_CODE_LENGTH)
            try:
                with transaction.atomic():
                    seat.save()
                break
            except IntegrityError:
                if EventRegistration.objects.filter(claim_code=seat.claim_code).exists():
                    seat.registration_id = ''
                    continue
                raise
        else:
            raise RuntimeError('Could not find a free claim code.')
        if free:
            seat.confirm(user)
        bedspaces.sync(seat)


def _price_seats(batch):
    """Bring the batch's total, and each seat's share, up to date."""
    held = batch.seats.exclude(status=Status.CANCELLED)
    batch.male_count = held.filter(attendee_gender='male').count()
    batch.female_count = held.filter(attendee_gender='female').count()
    batch.unit_price = unit_price(batch.event, batch.headcount)
    batch.amount_due = batch.unit_price * batch.headcount
    if not batch.event.is_free:
        held.update(amount_due=batch.unit_price)


def create(user, event, node, male, female, *, contact_email='', contact_phone='', notes='',
           consent_attested=False):
    """Make a batch and its seats. Raises `BatchError` with the reason it cannot."""
    if male < 0 or female < 0:
        raise BatchError('The counts cannot be negative.')
    with transaction.atomic():
        event = Event.objects.select_for_update().get(pk=event.pk)
        why = refusal(event, node, user, male + female)
        if why:
            raise BatchError(why)
        if event.requires_guardian_consent and not consent_attested:
            raise BatchError(
                'This event needs each parent or guardian to agree. Confirm that they have.')
        _check_room(event, male + female)

        batch = RegistrationBatch.objects.create(
            reference=_new_reference(),
            event=event,
            node=node,
            created_by=user,
            contact_email=contact_email,
            contact_phone=contact_phone,
            notes=notes,
            consent_attested=consent_attested,
            unit_price=unit_price(event, male + female),
        )
        _add_seats(batch, event, 'male', male, user)
        _add_seats(batch, event, 'female', female, user)
        _price_seats(batch)
        if event.is_free:
            batch.status = BatchStatus.PAID
            batch.paid_at = timezone.now()
        batch.save()
        return batch


def resize(user, batch, male, female):
    """
    Change the headcount. Only before any money has come in or a receipt is
    waiting: after that the coordinator makes a second batch for the extra
    people, so what was paid for never changes under the person checking it.
    Seats are taken away newest first, and never a claimed one.
    """
    if male < 0 or female < 0:
        raise BatchError('The counts cannot be negative.')
    with transaction.atomic():
        event = Event.objects.select_for_update().get(pk=batch.event_id)
        batch = RegistrationBatch.objects.select_for_update().get(pk=batch.pk)
        if batch.status != BatchStatus.AWAITING_PAYMENT or batch.amount_paid > 0:
            raise BatchError(
                'This group has a payment or a receipt against it, so its size is fixed. '
                'Register the extra people as a new group.')
        if batch.receipts.filter(status='submitted').exists():
            raise BatchError('A receipt for this group is being checked. Wait for it first.')
        if male + female < 1:
            raise BatchError('A group needs at least one person. Cancel it instead.')
        if male + female > MAX_SEATS:
            raise BatchError(f'A group can have at most {MAX_SEATS} people.')

        held = batch.seats.exclude(status=Status.CANCELLED)
        wanted = {'male': male, 'female': female}
        extra = sum(max(wanted[g] - held.filter(attendee_gender=g).count(), 0) for g in GENDERS)
        _check_room(event, extra)

        for gender in GENDERS:
            have = held.filter(attendee_gender=gender).count()
            if wanted[gender] > have:
                _add_seats(batch, event, gender, wanted[gender] - have, user)
            elif wanted[gender] < have:
                # Locked, so a teen claiming one of these at the same moment
                # either gets it first (and it is not removed) or waits.
                spare = list(
                    held.select_for_update(of=('self',))
                    .filter(attendee_gender=gender, claimed_at__isnull=True)
                    .order_by('-created_at', '-registration_id')[:have - wanted[gender]])
                if len(spare) < have - wanted[gender]:
                    raise BatchError(
                        f'Some {gender} seats have been claimed, so there cannot be fewer '
                        f'than {have - len(spare)}.')
                for seat in spare:
                    seat.cancel(user, reason='Removed from the group.')
        _price_seats(batch)
        batch.save()
        return batch


def cancel(user, batch, reason=''):
    """Cancel the batch and give up its seats. Not once money has come in."""
    with transaction.atomic():
        batch = RegistrationBatch.objects.select_for_update().get(pk=batch.pk)
        if batch.amount_paid > 0 and not batch.event.is_free:
            raise BatchError(
                'Money has been received for this group. Ask the organisers to refund it '
                'before it is cancelled.')
        if batch.receipts.filter(status='submitted').exists():
            # Verifying it afterwards would record money against a group
            # that no longer exists.
            raise BatchError('A receipt for this group is being checked. Wait for it first.')
        for seat in batch.seats.exclude(status=Status.CANCELLED):
            seat.cancel(user, reason=reason or 'The group registration was cancelled.')
        batch.status = BatchStatus.CANCELLED
        batch.save(update_fields=['status', 'updated_at'])
        return batch


def is_child_seat(seat):
    """
    A seat the coordinator gave a child: named with a parent to call, and not
    claimed. Checked in at the desk by name; its code is not handed out and a
    claim with it is refused. Clearing the parent's details makes it a
    teen's seat again.
    """
    return not seat.claimed_at and bool(
        (seat.guardian_name or '').strip() or (seat.guardian_phone or '').strip())


def name_seats(user, batch, rows):
    """
    Put names on seats before the teens claim them, for the ticket sheet and
    the check-in desk. `rows` is `[{'registration_id', 'name', 'phone'}]`,
    each optionally with `age`, `guardian_name` and `guardian_phone`: a child's
    seat, which nobody claims, carries who to call. Returns
    `(updated, errors)`, the errors one per row that was not used.
    """
    with transaction.atomic():
        # Locked as `claim` locks a seat, so a teen claiming it while it is
        # being named cannot end up with the child's details on their ticket.
        seats = {
            s.registration_id.upper(): s
            for s in batch.seats.select_for_update(of=('self',)).exclude(status=Status.CANCELLED)
        }
        return _name_locked_seats(seats, rows)


def _name_locked_seats(seats, rows):
    updated, errors = 0, []
    for index, row in enumerate(rows, start=1):
        ticket = str(row.get('registration_id') or '').strip().upper()
        seat = seats.get(ticket)
        if seat is None:
            errors.append({'row': index, 'registration_id': ticket,
                           'error': 'No seat in this group has that ticket number.'})
            continue
        if seat.claimed_at:
            errors.append({'row': index, 'registration_id': ticket,
                           'error': 'This seat has been claimed, so it has the teen\'s own name.'})
            continue
        name = str(row.get('name') or '').strip()[:255]
        phone = str(row.get('phone') or '').strip()[:20]
        if not name:
            errors.append({'row': index, 'registration_id': ticket, 'error': 'The name is empty.'})
            continue
        seat.attendee_name = name
        if phone:
            seat.attendee_phone = phone
        fields = ['attendee_name', 'attendee_phone', 'updated_at']
        # A field left out is kept; one sent empty (or an age of null) is cleared,
        # so a seat named for a child by mistake can be given back to a teen.
        if 'age' in row:
            seat.attendee_age = row.get('age')
            fields.append('attendee_age')
        for key in ('guardian_name', 'guardian_phone'):
            if key in row:
                value = str(row.get(key) or '').strip()
                setattr(seat, key, value[:255 if key == 'guardian_name' else 20])
                fields.append(key)
        seat.save(update_fields=fields)
        updated += 1
    return updated, errors


# ── Money ────────────────────────────────────────────────────────────────────

def refresh(batch):
    """
    Work out what has been paid and what the batch's state is, and mark its
    seats paid once it is paid in full. Call inside a transaction; locks the
    batch. Returns what to do once the transaction commits, or None.
    """
    from payments.models import Payment

    batch = RegistrationBatch.objects.select_for_update().get(pk=batch.pk)
    if batch.status == BatchStatus.CANCELLED:
        return None
    was = batch.status
    paid = (
        Payment.objects.filter(batch=batch, status=Payment.Status.SUCCESS)
        .aggregate(total=Sum('amount'))['total'] or Decimal('0'))
    batch.amount_paid = paid

    if batch.amount_due > 0 and paid >= batch.amount_due or batch.event.is_free:
        batch.status = BatchStatus.PAID
        batch.paid_at = batch.paid_at or timezone.now()
    elif batch.receipts.filter(status='submitted').exists():
        batch.status = BatchStatus.UNDER_REVIEW
    elif paid > 0:
        batch.status = BatchStatus.PART_PAID
    else:
        batch.status = BatchStatus.AWAITING_PAYMENT
    batch.save(update_fields=['amount_paid', 'status', 'paid_at', 'updated_at'])

    if batch.status == BatchStatus.PAID and was != BatchStatus.PAID:
        _settle_seats(batch)
        return lambda: _announce_paid(batch)
    return None


def take_cash(user, batch, amount=None):
    """
    The coordinator paid for the whole group in cash at the venue. Only the
    registration department takes money (`applications.can_take_cash`). The
    full balance, or more, is required: a group is let in when it is paid, all
    of it, so part of the money would mark nothing and hide what is owed.
    Returns the batch; its seats are paid and confirmed.
    """
    import uuid

    from payments import cash as cash_rules
    from payments.models import Payment

    from . import applications

    if not applications.can_take_cash(user, batch.event):
        raise BatchError('Only the registration department takes payment in cash at the venue.')
    # Asked of the gateway before any lock: a checkout the coordinator already
    # paid is recorded, and the cash then refused as nothing is owed.
    try:
        cash_rules.settle_open_checkouts(Payment.objects.filter(batch=batch))
    except cash_rules.CashRefused as exc:
        raise BatchError(str(exc))
    after = None
    with transaction.atomic():
        # Payments before the group: the order a gateway success takes them in
        # (`services._complete` then `refresh`), so the two cannot deadlock.
        try:
            cash_rules.retire_checkouts(Payment.objects.filter(batch=batch), user)
        except cash_rules.CashRefused as exc:
            raise BatchError(str(exc))
        batch = RegistrationBatch.objects.select_for_update().select_related('event').get(
            pk=batch.pk)
        try:
            cash_rules.refuse_new_checkouts(Payment.objects.filter(batch=batch))
        except cash_rules.CashRefused as exc:
            raise BatchError(str(exc))
        if batch.status == BatchStatus.CANCELLED:
            raise BatchError('This group was cancelled.')
        if batch.event.is_free:
            raise BatchError('There is nothing to pay for this event.')
        owed = batch.balance
        if owed <= 0 or batch.status == BatchStatus.PAID:
            raise BatchError('This group is already paid for.')
        if batch.receipts.filter(status='submitted').exists():
            # Its amount is not in the balance yet: verifying it after the cash
            # would count the money twice.
            raise BatchError(
                'A transfer receipt for this group is waiting to be checked. Verify or '
                'reject it first, then take cash for what is still owed.')
        received = owed if amount is None else amount
        if received < owed:
            raise BatchError(
                f'The group owes ₦{owed:,.0f}. Take the full amount before marking it paid.')
        if received >= cash_rules.MAX_CASH:
            raise BatchError(
                'That is more than one cash payment can record. Split it with the '
                'finance team, or take a transfer instead.')
        who = user.get_full_name() or user.username
        Payment.objects.create(
            reference=f'CASH-{batch.reference}-{uuid.uuid4().hex[:6].upper()}',
            amount=received,
            currency='NGN',
            status=Payment.Status.SUCCESS,
            channel='cash',
            batch=batch,
            description=f'{batch.event.title}: cash at the venue for group {batch.reference}',
            payer_email=batch.reply_email or '',
            payer_name=(batch.created_by.get_full_name() if batch.created_by else '') or '',
            completed_at=timezone.now(),
            metadata={'received_by': str(user.pk), 'received_by_name': who},
        )
        after = refresh(batch)
    if after:
        transaction.on_commit(after)
    batch.refresh_from_db()
    return batch


def _settle_seats(batch):
    latest = batch.payments.filter(status='success').order_by('-completed_at').first()
    reference = latest.reference if latest else ''
    for seat in batch.seats.select_for_update().exclude(status=Status.CANCELLED):
        if seat.payment_status == PaymentStatus.PAID:
            continue
        before = {'payment_status': seat.payment_status, 'status': seat.status}
        seat.payment_status = PaymentStatus.PAID
        seat.amount_paid = seat.amount_due
        seat.payment = latest
        seat.payment_reference = reference
        seat.save(update_fields=[
            'payment_status', 'amount_paid', 'payment', 'payment_reference', 'updated_at'])
        if seat.status == Status.PENDING:
            seat.confirm()
        RegistrationAuditLog.objects.create(
            registration=seat,
            action=RegistrationAuditLog.ActionType.PAYMENT_UPDATE,
            old_values=before,
            new_values={'payment_status': PaymentStatus.PAID, 'status': seat.status,
                        'batch': batch.reference, 'reference': reference},
        )


def _announce_paid(batch):
    from .email_service import EventEmailService
    try:
        EventEmailService.send_batch_paid(batch)
    except Exception:
        logger.exception('Could not email the coordinator that %s is paid', batch.reference)
    from . import notifications
    try:
        notifications.notify_group_paid(batch)
    except Exception:
        logger.exception('Could not tell the coordinator in the app that %s is paid',
                         batch.reference)


# ── A teen claiming a seat ───────────────────────────────────────────────────

def claim(user, ticket, code):
    """
    File a seat under `user`, who proved it is theirs with its claim code, and
    for a seat made with a six-character code its ticket number as well.
    `ticket` may be empty. Returns the seat. Raises `BatchError` with the
    reason it cannot.
    """
    ticket = (ticket or '').strip().upper()
    code = normalise_code(code)
    if not code:
        raise BatchError('Enter the code your coordinator gave you.')
    if not ticket and len(code) <= LEGACY_CLAIM_CODE_LENGTH:
        # Too short to stand alone: one of the older codes, which came with a
        # ticket number. Said before any lookup, so it gives nothing away.
        raise BatchError(
            'This is one of the older, shorter codes. Enter the ticket number that came '
            'with it too.', code='ticket_needed')

    with transaction.atomic():
        seats = (
            # The seat alone: locking the event too would make every claim at
            # the gate wait on every other, and can deadlock with `resize`.
            EventRegistration.objects.select_for_update(of=('self',))
            .select_related('event')
            .filter(batch__isnull=False))
        if ticket:
            seat = seats.filter(registration_id__iexact=ticket).first()
            # The same answer for a ticket that is not a seat and a wrong
            # code, so the endpoint cannot be used to find which ticket
            # numbers exist.
            if seat is None or not constant_time_compare(seat.claim_code or '', code):
                raise BatchError('That ticket number and code do not match.')
        else:
            seat = seats.filter(claim_code=code).first()
            if seat is None:
                raise BatchError(
                    'That code does not match a ticket. Check it with your coordinator.')
        if seat.claimed_at:
            if seat.user_id == user.pk:
                return seat
            raise BatchError('This seat has already been claimed. Ask your coordinator.')
        if seat.status == Status.CANCELLED:
            raise BatchError('This seat was cancelled. Ask your coordinator.')
        if is_child_seat(seat):
            # The desk knows this seat by the child's name and calls the parent
            # on it: a claim would put someone else in their place.
            raise BatchError(
                'This seat is kept for a child your coordinator registered. '
                'Ask them for your own code.')
        if user.email and EventRegistration.objects.filter(
                event=seat.event, attendee_email__iexact=user.email).exists():
            raise BatchError('You already have a ticket for this event.')

        profile = getattr(user, 'teen_profile', None)
        gender = (getattr(profile, 'gender', '') or getattr(user, 'gender', '') or '').lower()
        if gender in GENDERS and seat.attendee_gender in GENDERS and gender != seat.attendee_gender:
            raise BatchError(
                f'This seat is for a {seat.attendee_gender} attendee. Ask your coordinator '
                f'for the right ticket.')

        seat.user = user
        seat.profile = profile
        seat.attendee_name = user.get_full_name() or seat.attendee_name
        seat.attendee_email = user.email or ''
        seat.attendee_phone = getattr(user, 'phone', '') or seat.attendee_phone
        if profile is not None:
            dob = profile.date_of_birth
            if dob:
                today = timezone.localdate()
                seat.attendee_date_of_birth = dob
                seat.attendee_age = today.year - dob.year - (
                    (today.month, today.day) < (dob.month, dob.day))
            for field in ('guardian_name', 'guardian_phone', 'guardian_email',
                          'guardian_relationship', 'emergency_contact_name',
                          'emergency_contact_phone', 'emergency_contact_relationship',
                          'medical_conditions', 'allergies', 'medications',
                          'dietary_restrictions'):
                value = getattr(profile, field, '')
                if value:
                    setattr(seat, field, value)
        seat.claimed_at = timezone.now()
        try:
            with transaction.atomic():
                seat.save()
        except IntegrityError:
            raise BatchError('You already have a ticket for this event.')
        # The seat keeps the bed it was given with the group. One that got
        # none, because the hostels were full then, tries again now.
        bedspaces.sync(seat)
        RegistrationAuditLog.objects.create(
            registration=seat,
            user=user,
            action=RegistrationAuditLog.ActionType.UPDATE,
            new_values={'claimed_by': str(user.pk)},
        )
        if seat.tribe_id:
            # The seat got its tribe with the group, before it had anyone to
            # tell: tell them now it is theirs.
            from . import tribes
            transaction.on_commit(lambda: tribes.tell([seat.pk]))
        return seat
