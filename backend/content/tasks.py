"""
Celery tasks for the content app.
"""
import logging
import threading
from datetime import date
from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(name='content.tasks.send_daily_devotional_email')
def send_daily_devotional_email(devotional_id):
    """
    Send today's devotional to all users who have email_notifications enabled.

    Args:
        devotional_id: UUID of the Devotional to send.
    """
    from django.conf import settings
    from django.core.mail import EmailMultiAlternatives
    from django.template.loader import render_to_string

    from content.models import Devotional
    from users.models import User
    from utils.email_senders import get_sender
    from utils.email_text import html_to_text

    try:
        devotional = Devotional.objects.get(pk=devotional_id)
    except Devotional.DoesNotExist:
        logger.error('Devotional %s not found — cannot send email.', devotional_id)
        return {'success': False, 'reason': 'devotional_not_found'}

    recipients = list(
        User.objects.filter(email_notifications=True, is_active=True)
        .values_list('email', flat=True)
    )

    if not recipients:
        logger.info('No subscribed recipients for devotional email.')
        return {'success': True, 'sent': 0}

    frontend_url = getattr(settings, 'FRONTEND_URL', None) or 'https://www.thefaithtribe.live'
    # The website routes a reading by id at /devotionals/<id>. This used to
    # build /devotional/<slug>, a path the site has never had, so the button
    # in every daily email opened the 404 page.
    devotional_url = f"{frontend_url.rstrip('/')}/devotionals/{devotional.pk}"

    context = {
        'devotional': devotional,
        'devotional_url': devotional_url,
        'frontend_url': frontend_url,
        'logo_url': 'https://pub-b5941d04504949d5a4bd4ee53aea9a2d.r2.dev/logo.jpg',
        'faith_logo_url': 'https://pub-b5941d04504949d5a4bd4ee53aea9a2d.r2.dev/faith_logo.jpg',
    }

    html = render_to_string('emails/daily_devotional.html', context)
    plain = html_to_text(html)
    from_email = get_sender('junior_church')
    subject = f"Today's Devotional – {devotional.title} ({devotional.date.strftime('%B %d, %Y')})"

    # Send in batches of 50 to avoid SMTP timeouts
    batch_size = 50
    sent = 0
    failed = 0

    for i in range(0, len(recipients), batch_size):
        batch = recipients[i:i + batch_size]
        try:
            msg = EmailMultiAlternatives(
                subject=subject,
                body=plain,
                from_email=from_email,
                bcc=batch,  # BCC so recipients don't see each other's emails
            )
            msg.attach_alternative(html, 'text/html')
            msg.send(fail_silently=False)
            sent += len(batch)
        except Exception as exc:
            logger.error('Failed to send devotional batch %d: %s', i // batch_size, exc)
            failed += len(batch)

    logger.info(
        'Devotional email "%s" sent: %d delivered, %d failed.',
        devotional.title, sent, failed
    )
    return {'success': True, 'sent': sent, 'failed': failed}


@shared_task(
    name='content.tasks.daily_devotional_scrape',
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_kwargs={'max_retries': 3},
)
def daily_devotional_scrape(self):
    """
    Celery task to scrape and save today's Teen Open Heaven devotional.
    
    Scheduled daily at 00:10 Lagos, and again at 05:00 in case the source had
    nothing up yet (backend/celery.py); the second run skips a day that has one.
    It will:
    - Check if today's devotional already exists
    - If not, scrape from openheavens.com.ng
    - Save to the Devotional model
    
    Returns:
        dict: Result information including success status.
    """
    from content.services.devotional_scraper import scrape_and_save_devotional
    from content.models import Devotional
    from common.dates import app_today

    # The Lagos day, not date.today(): this runs at 00:10 Lagos, which is still
    # 23:10 the day before in UTC, so the server's own date is yesterday's.
    today = app_today()

    logger.info(f"Starting daily devotional scrape for {today}")
    
    # Check if already exists
    if Devotional.objects.filter(date=today).exists():
        logger.info(f"Devotional for {today} already exists, skipping.")
        return {
            'success': True,
            'action': 'skipped',
            'date': str(today),
            'reason': 'already_exists',
        }
    
    # Attempt to scrape
    result = scrape_and_save_devotional(today)
    
    if result:
        logger.info(f"Successfully scraped devotional for {today}: {result['title']}")

        # Trigger subscriber email — runs as a separate Celery task so a
        # slow SMTP delivery never blocks the scrape result being recorded.
        try:
            devotional = Devotional.objects.get(date=today)
            send_daily_devotional_email.delay(str(devotional.pk))
        except Devotional.DoesNotExist:
            logger.warning('Devotional for %s not found after scrape — skipping email.', today)

        return {
            'success': True,
            'action': 'created',
            'date': str(today),
            'title': result['title'],
        }
    else:
        logger.warning(f"Failed to scrape devotional for {today}")
        return {
            'success': False,
            'action': 'failed',
            'date': str(today),
            'reason': 'scrape_failed',
        }


@shared_task(name='content.tasks.scrape_devotional_for_date')
def scrape_devotional_for_date(date_str: str):
    """
    Scrape devotional for a specific date.
    
    Args:
        date_str: Date in YYYY-MM-DD format.
        
    Returns:
        dict: Result information.
    """
    from content.services.devotional_scraper import scrape_and_save_devotional
    
    target_date = date.fromisoformat(date_str)
    
    logger.info(f"Scraping devotional for {target_date}")
    
    result = scrape_and_save_devotional(target_date)
    
    if result:
        return {
            'success': True,
            'date': date_str,
            'title': result['title'],
        }
    else:
        return {
            'success': False,
            'date': date_str,
            'reason': 'scrape_failed',
        }


@shared_task(name='content.tasks.backfill_devotionals')
def backfill_devotionals(days: int = 30):
    """
    Backfill missing devotionals for the past N days.
    
    Args:
        days: Number of days to backfill.
        
    Returns:
        dict: Summary of backfill operation.
    """
    from datetime import timedelta
    from content.services.devotional_scraper import scrape_and_save_devotional
    from content.models import Devotional
    
    today = date.today()
    scraped = 0
    skipped = 0
    failed = 0
    
    for i in range(days):
        target_date = today - timedelta(days=i)
        
        if Devotional.objects.filter(date=target_date).exists():
            skipped += 1
            continue
        
        result = scrape_and_save_devotional(target_date)
        
        if result:
            scraped += 1
        else:
            failed += 1
    
    logger.info(f"Backfill complete: scraped={scraped}, skipped={skipped}, failed={failed}")
    
    return {
        'days_requested': days,
        'scraped': scraped,
        'skipped': skipped,
        'failed': failed,
    }


@shared_task(name='content.tasks.alert_devotional_gaps', ignore_result=True)
def alert_devotional_gaps():
    """
    Page the people who can fix a hole in the devotional pipeline.

    docs/07-feature-specifications.md §5: "no-devotional-scheduled-within-48h pages
    the admin". docs/02-roadmap.md is blunter about why — "software without content
    is an empty shell". A gap is a day on which every teen who opens the app finds
    nothing and a streak they cannot continue, so it must be visible *before* it
    arrives.

    Routed through the central notification service like everything else (§10). The
    alert is a SYSTEM notification, so it respects quiet hours: a pipeline gap two
    days out does not need to wake anyone at 03:00, and it will still be there at
    07:00.
    """
    from common.dates import app_today
    from identity.authorization import users_with_permission
    from identity.permissions_registry import Perm
    from notifications.models import NotificationType
    from notifications.services import send

    from .services import calendar as calendar_service

    gaps = calendar_service.imminent_gaps()
    if not gaps:
        return 0

    listed = ', '.join(day.isoformat() for day in gaps)
    body = (
        f'No devotional is scheduled for {listed}. '
        f'Teens opening the app on those days will find nothing.'
    )

    sent = 0
    for user in users_with_permission(Perm.CONTENT_MANAGE):
        notification = send(
            user,
            NotificationType.SYSTEM,
            'Devotional pipeline gap',
            body,
            deep_link='/console/content/calendar',
            data={'gaps': [day.isoformat() for day in gaps]},
            # One alert per gap-set per day: re-running the check must not spam the
            # console team, but a *new* gap appearing tomorrow must still alert.
            dedupe_key=f'content:gap_alert:{app_today().isoformat()}:{listed}',
        )
        if notification:
            sent += 1

    logger.warning('Devotional pipeline gap on %s — alerted %s user(s).', listed, sent)
    return sent


@shared_task(name='content.tasks.excuse_day_without_devotional', ignore_result=True)
def excuse_day_without_devotional():
    """
    If nothing was published yesterday, that day breaks nobody's streak.

    Runs after midnight, when the day can no longer be saved. Judged by when
    the reading went live, not by whether there is one now: a devotional
    backfilled the morning after was no use to anybody on the day.
    """
    from datetime import timedelta

    from common.dates import app_today, day_bounds
    from content.models import Devotional
    from progress import services as progress_services

    yesterday = app_today() - timedelta(days=1)
    _, midnight = day_bounds(yesterday)
    if Devotional.objects.filter(date=yesterday, published_at__lt=midnight).exists():
        return False
    added = progress_services.excuse_day(
        yesterday, note='No devotional was published (added automatically)')
    if added:
        logger.warning('No devotional on %s: it will not count against streaks.', yesterday)
    return added
