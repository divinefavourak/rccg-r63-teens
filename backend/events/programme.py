"""
What goes on during an event: its timetable, the Bible study outlines and the
updates the organisers post.

Who gets what:

* **The timetable** is for anyone who can see the event.
* **Updates** and **outlines** are for those registered for it, the teachers,
  and whoever runs it. A child gets the children's outline and a teen the
  teens'; someone whose age is not known, or an adult, gets both.
* **The teacher's edition** is for people who hold `content.view`, the rule the
  weekly manual already uses, and for whoever runs the event. It is left out of
  everyone else's answer altogether, never sent and hidden.

An outline opens to everyone it is for the moment it is published.
"""
import logging
import threading
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.db.models import Q
from django.db.models.functions import Lower

from common.dates import app_timezone
from identity.authorization import has_any_permission
from identity.permissions_registry import Perm

from . import scoping
from .models import Event, EventRegistration, EventSession, EventUpdate

logger = logging.getLogger(__name__)

Section = EventSession.Section
ALL_SECTIONS = [Section.CHILDREN.value, Section.TEENS.value]
# The last age in the children's section. `TeenProfile.AgeGroup` draws the same
# line, between pre-teen and teen.
LAST_CHILD_AGE = 12
ADULT_AGE = 26

_CHILD_GROUPS = ('toddler', 'children', 'pre_teen')
_TEEN_GROUPS = ('teen', 'superteen')


def zone_of(event):
    """The event's own time zone, which every time here is given in."""
    try:
        return ZoneInfo(event.timezone_name)
    except Exception:  # A name typed wrong, or blank.
        return app_timezone()


def registration_for(user, event):
    """The place `user` holds at `event`, or None. The waiting list is not a place."""
    from .views import own_registrations
    if not user or not user.is_authenticated:
        return None
    return own_registrations(user).filter(
        event=event, status__in=EventRegistration.HOLDS_A_PLACE,
    ).order_by('created_at').first()


def find_event(user, pk):
    """
    The published event, if this person may open it. Someone who holds a place
    always may, wherever in the church they belong.
    """
    event = Event.objects.filter(pk=pk, status=Event.Status.PUBLISHED).first()
    if event is None:
        return None
    if scoping.visible_to(Event.objects.filter(pk=pk), user).exists():
        return event
    if registration_for(user, event) or can_manage(user, event):
        return event
    return None


def can_manage(user, event):
    from .views import can_manage_event
    return bool(user and user.is_authenticated) and can_manage_event(user, event)


def can_teach(user, event):
    return has_any_permission(user, Perm.CONTENT_VIEW) or can_manage(user, event)


def sections_for(user, registration):
    """
    The sections whose outlines a registered person gets. The age given for this
    event first: a parent's phone may hold a child's ticket.
    """
    age = registration.attendee_age
    if age is not None:
        if age <= LAST_CHILD_AGE:
            return [Section.CHILDREN.value]
        if age < ADULT_AGE:
            return [Section.TEENS.value]
        return list(ALL_SECTIONS)
    profile = getattr(user, 'teen_profile', None)
    group = getattr(profile, 'age_group', None)
    if group in _CHILD_GROUPS:
        return [Section.CHILDREN.value]
    if group in _TEEN_GROUPS:
        return [Section.TEENS.value]
    return list(ALL_SECTIONS)


def outline_payload(outline, teacher):
    """One outline. The teacher's half is only in it for a teacher."""
    payload = {
        'id': str(outline.id),
        'section': outline.section,
        'title': outline.title,
        'passages': outline.passages,
        'memory_verse': outline.memory_verse,
        'body': outline.body,
        'questions': outline.questions,
        'updated_at': outline.updated_at,
    }
    if teacher:
        payload['teacher_notes'] = outline.teacher_notes
    return payload


def session_payload(session, outlines, zone):
    return {
        'id': str(session.id),
        'title': session.title,
        'starts_at': session.starts_at.astimezone(zone).isoformat(),
        'ends_at': session.ends_at.astimezone(zone).isoformat() if session.ends_at else None,
        'venue': session.venue,
        'note': session.note,
        'section': session.section,
        'outlines': outlines,
    }


def update_payload(update, zone):
    return {
        'id': str(update.id),
        'title': update.title,
        'body': update.body,
        'created_at': update.created_at.astimezone(zone).isoformat(),
    }


def live(user, event):
    """
    Everything the app shows during the event, in one answer, so that opening
    it once is enough to have the outlines when the camp's network is down.
    """
    registration = registration_for(user, event)
    teacher = can_teach(user, event)
    if teacher:
        sections = list(ALL_SECTIONS)
    elif registration:
        sections = sections_for(user, registration)
    else:
        sections = []

    zone = zone_of(event)
    sessions = [
        session_payload(session, [
            outline_payload(outline, teacher)
            for outline in session.outlines.all()
            if outline.is_published and outline.section in sections
        ], zone)
        for session in event.sessions.prefetch_related('outlines')
    ]
    inside = teacher or registration is not None
    return {
        'event': str(event.id),
        'is_registered': registration is not None,
        'can_teach': teacher,
        'sessions': sessions,
        'updates': [update_payload(u, zone) for u in event.updates.all()[:50]] if inside else [],
    }


def people_to_tell(event):
    """
    The accounts of everyone holding a place, each once: by the account on the
    registration, or by its email where a leader registered them.
    """
    places = EventRegistration.objects.filter(
        event=event, status__in=EventRegistration.HOLDS_A_PLACE)
    emails = places.exclude(attendee_email='').annotate(
        address=Lower('attendee_email')).values('address')
    return get_user_model().objects.annotate(address=Lower('email')).filter(
        Q(pk__in=places.filter(user__isnull=False).values('user')) | Q(address__in=emails),
        is_active=True,
    )


def post_update(event, user, title, body):
    """Save an update, then tell everyone holding a place once it is saved."""
    with transaction.atomic():
        update = EventUpdate.objects.create(
            event=event, title=title, body=body, posted_by=user)
        transaction.on_commit(lambda: tell(update.pk))
    return update


def tell(update_id, wait=False):
    """
    Notify everyone on a thread of its own: a push is a call to another
    company's server per phone, and whoever posted should not wait on those.
    """
    def work():
        from .notifications import notify_event_update
        try:
            update = EventUpdate.objects.select_related('event').filter(pk=update_id).first()
            if update is not None:
                notify_event_update(update, list(people_to_tell(update.event)))
        except Exception:
            logger.exception('Telling people about event update %s failed', update_id)
        finally:
            if not wait:
                connection.close()  # The thread's own; nothing else closes it.

    if wait:
        work()
        return None
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return thread
