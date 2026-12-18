"""
Email service for EventRegistration notifications.

Sends transactional emails triggered by registration lifecycle events:
- Registration created (confirmation / pending)
- Registration confirmed (approval with optional QR code)
- Registration status change
- Bulk registration summary sent to coordinator
"""
import base64
import logging
import threading

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

from utils.avatars import get_registration_avatar
from utils.email_senders import get_sender
from utils.email_text import html_to_text

logger = logging.getLogger(__name__)

_LOGO_URL = 'https://pub-b5941d04504949d5a4bd4ee53aea9a2d.r2.dev/logo.jpg'
_FAITH_LOGO_URL = 'https://pub-b5941d04504949d5a4bd4ee53aea9a2d.r2.dev/faith_logo.jpg'


def _get_frontend_url():
    return getattr(settings, 'FRONTEND_URL', None) or 'https://www.thefaithtribe.live'


def _send_in_thread(subject, html_content, recipients, sender='default', fail_silently=True,
                    wait=False):
    """
    Dispatch an email in a background daemon thread so it never blocks the
    response. `wait` sends it here and now instead, for a caller already on a
    thread of its own sending many in turn (`tribes.tell`).
    """

    def _worker():
        try:
            plain = html_to_text(html_content)
            from_email = get_sender(sender)
            msg = EmailMultiAlternatives(
                subject=subject,
                body=plain,
                from_email=from_email,
                to=recipients,
            )
            msg.attach_alternative(html_content, 'text/html')
            # `send` returns how many went out. With fail_silently it returns 0
            # instead of raising, and this used to log "Email sent" regardless.
            if not msg.send(fail_silently=fail_silently):
                logger.error(
                    'Email NOT sent to %s: the mail backend reported a failure '
                    '(%s). Check the mail settings and the host\'s outbound ports.',
                    recipients, settings.EMAIL_BACKEND)
                return
            try:
                safe_subject = subject.encode('ascii', 'replace').decode('ascii')
                logger.info('Email sent: %s -> %s', safe_subject, recipients)
            except Exception:
                logger.info('Email sent -> %s', recipients)
        except Exception as exc:
            logger.error('Email failed to %s: %s', recipients, exc)
            if not fail_silently:
                raise

    if wait:
        _worker()
        return None
    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()
    return thread


def _base_context(registration):
    """
    Build template context from an EventRegistration, aliasing field names so
    the existing email templates (which were written for the legacy Ticket model)
    continue to work without modification.
    """
    frontend_url = _get_frontend_url()
    event = registration.event
    # The event in the web app, which shows a signed-in attendee "View your
    # ticket". This used to point at /events/<slug>/registration/<id> on the
    # website, a route that has never existed there, so "View my ticket" in
    # the confirmation email opened the 404 page.
    from .share import web_app_url
    registration_url = web_app_url(event) if event else None
    from . import bedspaces
    owes = registration.payment_status == registration.PaymentStatus.PENDING
    return {
        # The registration's own details. The templates are shared with the
        # legacy Ticket sender, which passes none of these, so each is optional.
        'parish': registration.attendee_parish,
        # Their tribe at the event, in its colour, once they have one.
        'tribe': registration.tribe if registration.tribe_id else None,
        'amount_due': registration.amount_due if owes else None,
        'bed_note': bedspaces.describe(registration).strip(),
        'waitlisted': registration.status == registration.Status.WAITLISTED,
        'registration': registration,
        'event': event,
        # Aliases expected by existing templates
        'ticket_id': registration.registration_id,
        'full_name': registration.attendee_name,
        'category': registration.attendee_category,
        'registered_at': registration.created_at,
        'registration_url': registration_url,
        # Gender-aware Open Peeps avatar
        'avatar_url': get_registration_avatar(registration, size=100),
        # Shared visuals
        'frontend_url': frontend_url,
        'logo_url': _LOGO_URL,
        'faith_logo_url': _FAITH_LOGO_URL,
    }


def _recipients(registration):
    """Return attendee email plus guardian email when they differ."""
    emails = [registration.attendee_email]
    if registration.guardian_email and registration.guardian_email != registration.attendee_email:
        emails.append(registration.guardian_email)
    return emails


class EventEmailService:
    """Transactional email methods for the events app."""

    @staticmethod
    def send_registration_confirmation(registration):
        """
        Send a 'registration received / pending' email immediately after signup.
        Reuses the existing ticket_confirmation.html template.
        """
        subject = (
            f"Registration Received – {registration.event.title} "
            f"[{registration.registration_id}]"
        )
        context = _base_context(registration)
        html = render_to_string('emails/ticket_confirmation.html', context)
        return _send_in_thread(subject, html, _recipients(registration), sender='no_reply')

    @staticmethod
    def send_tribe_given(registration, wait=False):
        """Their tribe for the event, given by the registration department (`tribes.give_missing`)."""
        if not registration.tribe_id:
            return None
        subject = f'Your tribe for {registration.event.title}: {registration.tribe.name}'
        html = render_to_string('emails/tribe_given.html', _base_context(registration))
        return _send_in_thread(subject, html, _recipients(registration), sender='no_reply',
                               wait=wait)

    @staticmethod
    def send_registration_confirmed(registration):
        """
        Send an approval / confirmation email with optional QR code.
        Reuses the existing ticket_approved.html template.
        """
        subject = (
            f"\U0001f389 You're Confirmed! {registration.event.title} "
            f"[{registration.registration_id}]"
        )
        context = _base_context(registration)

        # Attach QR code as base64 if it exists
        if registration.qr_code:
            try:
                with registration.qr_code.open('rb') as f:
                    context['qr_code_base64'] = base64.b64encode(f.read()).decode('utf-8')
            except Exception as exc:
                logger.warning(
                    'Could not read QR code for %s: %s',
                    registration.registration_id, exc
                )

        html = render_to_string('emails/ticket_approved.html', context)
        return _send_in_thread(subject, html, _recipients(registration), sender='junior_church')

    @staticmethod
    def send_status_update(registration, old_status, new_status):
        """
        Send a generic status-change notification.
        Reuses the existing status_update.html template.
        """
        subject = f"Registration Update – {registration.registration_id}"
        context = {
            **_base_context(registration),
            'old_status': old_status,
            'new_status': new_status,
        }
        html = render_to_string('emails/status_update.html', context)
        return _send_in_thread(subject, html, _recipients(registration), sender='no_reply')

    @staticmethod
    def send_bulk_registration_confirmation(registrations, coordinator_name, coordinator_email):
        """
        Send a consolidated summary to a coordinator after bulk registration.
        Reuses the existing bulk_ticket_confirmation.html template.

        Args:
            registrations: list of EventRegistration objects
            coordinator_name: str – name shown in the greeting
            coordinator_email: str – sole recipient
        """
        if not registrations or not coordinator_email:
            logger.warning(
                'Cannot send bulk confirmation: missing registrations or coordinator email'
            )
            return None

        count = len(registrations)
        subject = (
            f"Bulk Registration Confirmation – "
            f"{registrations[0].event.title} ({count} registrations)"
        )

        # Group registrations by category for the template
        by_category = {}
        for reg in registrations:
            cat = reg.attendee_category or 'General'
            by_category.setdefault(cat, []).append(reg)

        context = {
            'coordinator_name': coordinator_name,
            'ticket_count': count,
            'registrations': registrations,
            'registrations_by_category': by_category,
            'registered_at': registrations[0].created_at,
            'event': registrations[0].event,
            'frontend_url': _get_frontend_url(),
            'logo_url': _LOGO_URL,
            'faith_logo_url': _FAITH_LOGO_URL,
        }
        html = render_to_string('emails/bulk_registration_confirmation.html', context)
        return _send_in_thread(subject, html, [coordinator_email], sender='no_reply')

    # ── Group registration and transfer receipts ────────────────────────────

    @staticmethod
    def _batch_url(batch):
        return f'{_get_frontend_url().rstrip("/")}/admin/groups?batch={batch.pk}'

    @staticmethod
    def send_batch_update(batch, outcome, note=''):
        """
        Tell the coordinator what became of their group's payment. `outcome`
        is 'paid' (with the ticket sheet), 'part_paid' or 'rejected'.
        """
        coordinator = batch.created_by
        recipient = batch.reply_email
        if not recipient:
            return None
        subjects = {
            'paid': f'{batch.event.title}: your group {batch.reference} is paid',
            'part_paid': f'{batch.event.title}: payment received for {batch.reference}',
            'rejected': f'{batch.event.title}: we could not accept a receipt for {batch.reference}',
        }
        seats = []
        if outcome == 'paid':
            seats = list(
                batch.seats.exclude(status='cancelled').order_by('registration_id'))
        context = {
            'batch': batch,
            'event': batch.event,
            'outcome': outcome,
            'note': note,
            'seats': seats,
            'coordinator_name': coordinator.get_full_name() if coordinator else '',
            'batch_url': EventEmailService._batch_url(batch),
            'frontend_url': _get_frontend_url(),
            'logo_url': _LOGO_URL,
            'faith_logo_url': _FAITH_LOGO_URL,
        }
        html = render_to_string('emails/group_payment_update.html', context)
        return _send_in_thread(subjects[outcome], html, [recipient], sender='no_reply')

    @staticmethod
    def send_batch_paid(batch):
        return EventEmailService.send_batch_update(batch, 'paid')

    @staticmethod
    def send_receipt_submitted(receipt, recipients):
        """Ask the people who reconcile payments to check a receipt."""
        if not recipients:
            return None
        target = receipt.batch or receipt.registration
        if receipt.batch_id:
            target_label = f'{target.reference} · {target.headcount} seats · {target.node.name}'
            amount_due = target.amount_due
        else:
            target_label = f'{target.registration_id} · {target.attendee_name}'
            amount_due = target.amount_due
        submitter = receipt.submitted_by
        context = {
            'receipt': receipt,
            'event': receipt.event,
            'target_label': target_label,
            'amount_due': amount_due or 0,
            'from_name': (submitter.get_full_name() if submitter else '') or 'Someone',
            'review_url': f'{_get_frontend_url().rstrip("/")}/admin/payments?receipt={receipt.pk}',
            'frontend_url': _get_frontend_url(),
            'logo_url': _LOGO_URL,
            'faith_logo_url': _FAITH_LOGO_URL,
        }
        html = render_to_string('emails/receipt_submitted.html', context)
        subject = f'{receipt.event.title}: a transfer receipt to check'
        return _send_in_thread(subject, html, recipients, sender='no_reply')
