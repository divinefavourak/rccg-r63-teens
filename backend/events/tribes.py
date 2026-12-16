"""
Tribes. Everyone registered for an event is put in one, shown on their
"I'm attending" card under their name.

A new registration joins a tribe of that event chosen at random from those
with the fewest people in it, so the tribes stay even in size while people of
one parish or province are spread across them, not kept together. Migration
0017 put the people already registered in tribes the same way.
"""
import random

from django.db.models import Count

TRIBES = (
    'AYỌ̀',
    'ỌṄỤ',
    'MURNA',
    'IDARA',
    'OGHỌGHỌ',
    'SIMCHA',
    'CHARA',
)


def emptiest(counts, chance=random):
    """A tribe, at random, of those with the fewest people in `counts` ({tribe: n})."""
    fewest = min(counts.get(tribe, 0) for tribe in TRIBES)
    return chance.choice([tribe for tribe in TRIBES if counts.get(tribe, 0) == fewest])


def next_for(event_id, registrations):
    """The tribe a new registration for `event_id` joins. `registrations` is the model's manager."""
    rows = (registrations.filter(event_id=event_id, tribe__in=TRIBES)
            .exclude(status='cancelled')
            .values('tribe').annotate(n=Count('id')))
    return emptiest({row['tribe']: row['n'] for row in rows})
