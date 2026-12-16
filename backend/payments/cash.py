"""
Cash taken at the venue, and the online checkouts it must not be paid twice
with.

A coordinator, or a teen, may have opened a Squad checkout for the same money
before paying the registration desk in cash. Before cash is recorded:

1. `settle_open_checkouts`: Squad is asked about each open checkout. One that
   went through is recorded as usual, and the desk then finds nothing owed.
2. `retire_checkouts`, under the caller's lock: a checkout opened in the last
   `REUSE_FOR` may still be in someone's hands, so cash is refused until it is
   old enough. Older ones are cancelled and marked as replaced by cash.

If Squad still reports success for a replaced checkout, the money did arrive:
`services._complete` records it, marks it `late_after_cash` for a refund,
and settles nothing a second time (`late_capture_after_cash`).
"""
import logging
from decimal import Decimal

from django.utils import timezone

from .models import Payment
from . import registrations
from .registrations import PREPARING_FOR, REUSE_FOR

logger = logging.getLogger(__name__)

# `Payment.amount` holds eight digits of naira.
MAX_CASH = Decimal('100000000')


class CashRefused(Exception):
    """Cash cannot be taken now. The message is for the desk."""


def settle_open_checkouts(payments):
    """
    Ask Squad about every open checkout among `payments`. Call outside any
    lock. All of them, not the latest few: any one left unasked would be
    cancelled by `retire_checkouts` while it may already be paid.
    """
    open_ones = (payments.filter(status=Payment.Status.PENDING)
                 .exclude(authorization_url='').order_by('-initiated_at'))
    for payment in open_ones:
        registrations.check(payment)


def retire_checkouts(payments, user):
    """
    Refuse cash while a checkout among `payments` may still be paid; cancel the
    rest as replaced by cash. Call inside the transaction that records the cash,
    before locking what they pay for: payments first, then the registration or
    group, as a gateway success does.
    """
    now = timezone.now()
    pending = payments.select_for_update().filter(status=Payment.Status.PENDING)
    live = pending.filter(initiated_at__gte=now - REUSE_FOR).exclude(authorization_url='')
    starting = pending.filter(authorization_url='', initiated_at__gte=now - PREPARING_FOR)
    latest = (live | starting).order_by('-initiated_at').first()
    if latest is not None:
        local = timezone.localtime(latest.initiated_at)
        until = timezone.localtime(latest.initiated_at + REUSE_FOR)
        raise CashRefused(
            f'An online payment for this was started at {local:%H:%M} and may still go '
            f'through. If it is being paid now, wait for it; if not, take the cash after '
            f'{until:%H:%M}.')
    for payment in pending:
        payment.status = Payment.Status.CANCELLED
        payment.metadata = {**(payment.metadata or {}), 'superseded_by_cash': {
            'by': str(user.pk), 'at': now.isoformat()}}
        payment.save(update_fields=['status', 'metadata', 'updated_at'])


def refuse_new_checkouts(payments):
    """
    Call once what they pay for is locked. A checkout is made under that same
    lock (`registrations.start`, `batch_payments.start`), so one that slipped in
    after `retire_checkouts` looked is committed and visible now, and no other
    can start until the cash is recorded. A plain read, not a lock: taking
    payment locks here would reverse the order `services._complete` uses.
    """
    if payments.filter(status=Payment.Status.PENDING).exists():
        raise CashRefused(
            'An online payment for this was started just now. If it is being paid, '
            'wait for it; if not, try the cash again in a few minutes.')


def is_replaced_by_cash(payment):
    return payment.status == Payment.Status.CANCELLED and bool(
        (payment.metadata or {}).get('superseded_by_cash'))


def late_capture_after_cash(payment, charge):
    """
    Squad says a checkout replaced by cash was paid after all. The money is
    real, so it is recorded, and flagged for a refund; what it paid for was
    settled by the cash and is not settled again. Call under the payment's lock.
    """
    payment.mark_as_successful(charge)
    payment.metadata = {**(payment.metadata or {}), 'late_after_cash': True}
    payment.save(update_fields=['metadata', 'updated_at'])
    logger.error('Payment %s was paid online after cash was taken for it: refund it.',
                 payment.reference)
    return payment
