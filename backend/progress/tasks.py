"""Celery tasks for progress."""
import logging

from celery import shared_task

from . import services

logger = logging.getLogger(__name__)


@shared_task(name='progress.tasks.grant_monthly_grace', ignore_result=True)
def grant_monthly_grace():
    """The month's Grace Days, once each. Safe to run as often as you like."""
    reached = services.grant_monthly_allocations()
    if reached:
        logger.info('Monthly Grace Days: %s people reached.', reached)
    return reached
