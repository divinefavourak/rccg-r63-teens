"""
Post-deployment email test.

release.sh runs it on the VPS after every deploy: it sends a branded check
email (templates/emails/deploy_check.html) from each sender it tests, so a
broken mail setup shows up straight away rather than at the next OTP.
"""
import os
from django.core.management.base import BaseCommand
from django.core.mail import send_mail
from django.conf import settings
from django.template.loader import render_to_string
from django.utils import timezone

from utils.email_text import html_to_text

# Try to import sender utilities, fall back if not available
try:
    from utils.email_senders import get_sender, get_all_senders
    HAS_SENDER_UTILS = True
except ImportError:
    HAS_SENDER_UTILS = False
    
    def get_sender(key='default'):
        """Fallback: return default from email"""
        senders = getattr(settings, 'EMAIL_SENDERS', {})
        if senders and key in senders:
            return senders[key]
        return settings.DEFAULT_FROM_EMAIL
    
    def get_all_senders():
        """Fallback: return EMAIL_SENDERS from settings"""
        return getattr(settings, 'EMAIL_SENDERS', {'default': settings.DEFAULT_FROM_EMAIL})


class Command(BaseCommand):
    help = 'Test email configuration after deployment'

    def add_arguments(self, parser):
        parser.add_argument(
            '--recipient',
            type=str,
            default=None,
            help='Email address to send test to (defaults to DEFAULT_FROM_EMAIL)'
        )
        parser.add_argument(
            '--sender',
            type=str,
            default='default',
            help='Sender key to test (support, no_reply, junior_church, default)'
        )
        parser.add_argument(
            '--all-senders',
            action='store_true',
            help='Test all configured senders'
        )
        parser.add_argument(
            '--quiet',
            action='store_true',
            help='Only output errors'
        )

    def handle(self, *args, **options):
        recipient = options['recipient'] or os.environ.get(
            'TEST_EMAIL_RECIPIENT',
            settings.DEFAULT_FROM_EMAIL
        )
        quiet = options['quiet']
        environment = (
            os.environ.get('SENTRY_ENVIRONMENT')
            or ('development' if settings.DEBUG else 'production')
        ).title()
        release = (os.environ.get('SENTRY_RELEASE') or 'local build')[:12]
        
        if not quiet:
            self.stdout.write(self.style.NOTICE('=' * 50))
            self.stdout.write(self.style.NOTICE('POST-DEPLOYMENT EMAIL TEST'))
            self.stdout.write(self.style.NOTICE('=' * 50))
            self.stdout.write(f'\nBackend: {settings.EMAIL_BACKEND}')
            self.stdout.write(f'Host: {settings.EMAIL_HOST}')
            self.stdout.write(f'Port: {settings.EMAIL_PORT}')
            self.stdout.write(f'Recipient: {recipient}\n')
        
        # Determine which senders to test
        if options['all_senders']:
            senders_to_test = list(get_all_senders().keys())
        else:
            senders_to_test = [options['sender']]
        
        all_success = True
        
        for sender_key in senders_to_test:
            try:
                from_email = get_sender(sender_key)
                
                if not quiet:
                    self.stdout.write(f'\nTesting sender: {sender_key}')
                    self.stdout.write(f'  From: {from_email}')
                
                context = {
                    'sender_label': sender_key.replace('_', ' ').title(),
                    'from_email': from_email,
                    'environment': environment,
                    'release': release,
                    'mail_host': f'{settings.EMAIL_HOST}:{settings.EMAIL_PORT}',
                    'sent_at': timezone.now(),
                }
                html = render_to_string('emails/deploy_check.html', context)
                result = send_mail(
                    subject=f'🚀 Faith Tribe is live: email check ({context["sender_label"]})',
                    message=html_to_text(html),
                    from_email=from_email,
                    recipient_list=[recipient],
                    html_message=html,
                    fail_silently=False,
                )

                if result:
                    if not quiet:
                        self.stdout.write(self.style.SUCCESS(f'  ✅ SUCCESS'))
                else:
                    all_success = False
                    self.stdout.write(self.style.WARNING(f'  ⚠️ send_mail returned 0'))
                    
            except Exception as e:
                all_success = False
                self.stdout.write(self.style.ERROR(f'  ❌ FAILED: {type(e).__name__}: {e}'))
        
        if not quiet:
            self.stdout.write('\n' + '=' * 50)
        
        if all_success:
            self.stdout.write(self.style.SUCCESS('All email tests passed!'))
        else:
            self.stdout.write(self.style.ERROR('Some email tests failed!'))
            # A non-zero exit marks the check as failed in the deploy log.
            raise SystemExit(1)
