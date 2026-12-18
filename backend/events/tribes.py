"""
Tribes: the groups everyone registered for an event is put in, each with its
own colour.

The registration department makes an event's tribes, names them and gives
each a colour (`create`, `update`). From then on, everyone who registers is
put in one at random (`pick`, called as the registration is saved). Those who
registered before the tribes existed get one when the department presses
"Give everyone a tribe" (`give_missing`), and are told by email and in the app.

The draw is at random from the tribes with the fewest people, so the tribes
stay even in size while a parish or province is spread across them rather than
kept together. A cancelled place does not count.
"""
import colorsys
import logging
import random
import re
import threading

from django.db import connection, transaction
from django.db.models import Count, Q
from django.utils import timezone

logger = logging.getLogger(__name__)

# Offered for an event with no tribes yet: Faith Tribe's own (December 2026).
SUGGESTED = ('AYỌ̀', 'ỌṄỤ', 'MURNA', 'IDARA', 'OGHỌGHỌ', 'SIMCHA', 'CHARA')

# Strong colours that read on white and under white text; a new tribe takes
# one no other tribe of the event has, then any random strong colour.
PALETTE = (
    '#C62828', '#1565C0', '#2E7D32', '#6A1B9A', '#EF6C00',
    '#00838F', '#AD1457', '#4E342E', '#283593', '#9E9D24',
)

_HEX = re.compile(r'^#[0-9A-Fa-f]{6}$')
_COUNTED = ~Q(members__status='cancelled')


class TribeError(Exception):
    """Why a tribe cannot be made, changed or removed, in words for the desk."""


def random_colour(taken=(), chance=random):
    """A strong colour not in `taken`: from `PALETTE` while one is free."""
    taken = {colour.upper() for colour in taken}
    free = [colour for colour in PALETTE if colour.upper() not in taken]
    if free:
        return chance.choice(free)
    red, green, blue = colorsys.hls_to_rgb(chance.random(), 0.4, 0.7)
    return '#{:02X}{:02X}{:02X}'.format(int(red * 255), int(green * 255), int(blue * 255))


def clean_colour(value):
    if value is not None and not isinstance(value, str):
        raise TribeError('Choose a colour, like #C62828.')
    value = (value or '').strip()
    if not _HEX.match(value):
        raise TribeError('Choose a colour, like #C62828.')
    return value.upper()


def clean_name(value):
    if value is not None and not isinstance(value, str):
        raise TribeError('Give the tribe a name.')
    name = ' '.join((value or '').split())
    if not name:
        raise TribeError('Give the tribe a name.')
    if len(name) > 40:
        raise TribeError('Keep the tribe’s name to 40 letters.')
    return name


def _luminance(rgb):
    def channel(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a, b):
    light, dark = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def _rgb(colour):
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


_WHITE, _INK = (255, 255, 255), (0x1C, 0x19, 0x16)


def ink(colour):
    """The text colour that reads on `colour`: white on a strong one, near-black on a light one."""
    rgb = _rgb(colour)
    return '#FFFFFF' if _contrast(rgb, _WHITE) >= _contrast(rgb, _INK) else '#1C1916'


def on_light(colour, background='#F2EAE0'):
    """`colour`, darkened until its words read on the light `background` the emails use."""
    rgb, back = _rgb(colour), _rgb(background)
    while _contrast(rgb, back) < 4.5 and any(rgb):
        rgb = tuple(int(v * 0.85) for v in rgb)
    return '#{:02X}{:02X}{:02X}'.format(*rgb)


def with_counts(event):
    """The event's tribes, each with `member_count`: the people in it, not counting cancelled places."""
    from .models import Tribe
    return Tribe.objects.filter(event=event).annotate(
        member_count=Count('members', filter=_COUNTED)).order_by('created_at')


def pick(event_id, chance=random):
    """
    The tribe a new registration for the event joins: at random from those with
    the fewest people. None when the event has no tribes.
    """
    from .models import Tribe
    tribes = list(Tribe.objects.filter(event_id=event_id).annotate(
        member_count=Count('members', filter=_COUNTED)))
    if not tribes:
        return None
    fewest = min(tribe.member_count for tribe in tribes)
    return chance.choice([tribe for tribe in tribes if tribe.member_count == fewest])


def without_tribe(event):
    """Those registered for `event` who still have no tribe (not counting cancelled places)."""
    return event.registrations.filter(tribe__isnull=True).exclude(status='cancelled')


def create(event, name, colour=None):
    from .models import Tribe
    name = clean_name(name)
    with transaction.atomic():
        _lock(event)
        existing = Tribe.objects.filter(event=event)
        if existing.filter(name__iexact=name).exists():
            raise TribeError(f'There is already a tribe called {name}.')
        colour = clean_colour(colour) if colour else random_colour(
            existing.values_list('colour', flat=True))
        return Tribe.objects.create(event=event, name=name, colour=colour)


def update(tribe, name=None, colour=None):
    from .models import Tribe
    with transaction.atomic():
        _lock(tribe.event)
        tribe = _fresh(tribe)
        changed = []
        if name is not None:
            name = clean_name(name)
            if Tribe.objects.filter(event_id=tribe.event_id, name__iexact=name).exclude(
                    pk=tribe.pk).exists():
                raise TribeError(f'There is already a tribe called {name}.')
            tribe.name = name
            changed.append('name')
        if colour is not None:
            tribe.colour = clean_colour(colour)
            changed.append('colour')
        if changed:
            tribe.save(update_fields=[*changed, 'updated_at'])
    return tribe


def remove(tribe):
    """A tribe nobody is in yet. One with people in it stays: they were told their tribe."""
    with transaction.atomic():
        _lock(tribe.event)
        tribe = _fresh(tribe)
        if tribe.members.exists():
            raise TribeError(
                'People are already in this tribe, and were told so. Rename it or change its '
                'colour instead.')
        tribe.delete()


def give_missing(event, chance=random):
    """
    Put everyone registered for `event` who has no tribe in one: in a random
    order, each at random from the tribes with the fewest people. They are told
    by email and in the app once it is saved. Returns how many were given one.
    """
    from .models import EventRegistration, Tribe
    with transaction.atomic():
        _lock(event)
        tribes = list(Tribe.objects.filter(event=event).annotate(
            member_count=Count('members', filter=_COUNTED)))
        if not tribes:
            raise TribeError('Make the tribes first.')
        # Skip anyone another request has locked (a payment confirming a
        # group's seats, a status change): those hold their registration and
        # then want the event, which this holds, so waiting could deadlock.
        # They stay without a tribe and are counted for the next press.
        people = list(without_tribe(event).select_for_update(skip_locked=True).only('pk'))
        chance.shuffle(people)
        counts = {tribe.pk: tribe.member_count for tribe in tribes}
        now = timezone.now()
        given = []
        for registration in people:
            fewest = min(counts.values())
            tribe = chance.choice([t for t in tribes if counts[t.pk] == fewest])
            counts[tribe.pk] += 1
            given.append(registration.pk)
            EventRegistration.objects.filter(pk=registration.pk, tribe__isnull=True).update(
                tribe=tribe, tribe_given_at=now)
        if given:
            transaction.on_commit(lambda: tell(given))
    return len(given)


def tell(registration_ids, wait=False):
    """
    Email each of these registrations their tribe and put it in their app inbox,
    one after another on a thread of its own, so the desk does not wait on it.
    """
    def work():
        from .email_service import EventEmailService
        from .models import EventRegistration
        from .notifications import notify_tribe_given
        try:
            for registration in EventRegistration.objects.select_related(
                    'event', 'tribe', 'user').filter(pk__in=registration_ids):
                try:
                    EventEmailService.send_tribe_given(registration, wait=True)
                except Exception:
                    logger.exception('Tribe email failed for %s', registration.pk)
                try:
                    notify_tribe_given(registration)
                except Exception:
                    logger.exception('Tribe notification failed for %s', registration.pk)
        finally:
            if not wait:
                connection.close()  # The thread's own; nothing else closes it.

    if wait:
        work()
        return None
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return thread


def _fresh(tribe):
    """The tribe as it is now, read under the event's lock: another desk may have changed or removed it."""
    from .models import Tribe
    current = Tribe.objects.filter(pk=tribe.pk).first()
    if current is None:
        raise TribeError('That tribe was removed. Refresh to see the tribes as they are now.')
    return current


def _lock(event):
    """One change to an event's tribes at a time, so the counts each one reads are true."""
    from .models import Event
    Event.objects.select_for_update().filter(pk=event.pk).first()
