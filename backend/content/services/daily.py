"""
The daily experience — today's devotional, today's memory verse, the Verse of
the Day, and the publish-time rule that keeps them consistent.

**The invariant this module exists to protect:** the Verse of the Day *is* the
primary memory verse of today's devotional. There is exactly one resolution path
(`verse_of_the_day` -> `todays_memory_verse` -> `todays_devotional`), so no
feature can define a competing daily verse
(`docs/08-bible-experience.md` §7, `docs/07-feature-specifications.md` §4).

Views call these functions; they never re-derive the day's verse themselves.
"""
from django.core.exceptions import ValidationError

from common.dates import app_today

from ..models import Devotional, MemoryVerse


def _published(queryset):
    return queryset.filter(status=Devotional.Status.PUBLISHED)


def devotional_for_date(target_date, published_only=True):
    """
    The devotional for a given date, with its memory verses prefetched.

    Returns None when the pipeline has a gap — an expected state the client
    renders as the empty state in `docs/06-user-flows.md` flow 5, not an error.
    """
    queryset = Devotional.objects.all()
    if published_only:
        queryset = _published(queryset)
    return (
        queryset
        .prefetch_related(
            'memory_verses__translation',
            'memory_verses__start_verse__chapter__book__translation',
            'memory_verses__end_verse',
        )
        .filter(date=target_date)
        .first()
    )


def todays_devotional(published_only=True):
    """Today's devotional, where "today" is a Lagos calendar day, not a UTC one."""
    return devotional_for_date(app_today(), published_only=published_only)


def primary_memory_verse(devotional):
    """
    A devotional's one primary memory verse, or None.

    Reads from the prefetched `memory_verses` when available so calling this in a
    loop over devotionals costs no extra queries.
    """
    if devotional is None:
        return None
    for verse in devotional.memory_verses.all():
        if verse.is_primary:
            return verse
    return None


def todays_memory_verse(published_only=True):
    """The primary memory verse of today's devotional, or None."""
    return primary_memory_verse(todays_devotional(published_only=published_only))


def verse_of_the_day(published_only=True):
    """
    The Verse of the Day.

    A deliberate one-line delegation: the Verse of the Day has no independent
    existence, no randomness and no separate storage. It is today's memory verse.
    """
    return todays_memory_verse(published_only=published_only)


def ensure_primary_memory_verse(devotional):
    """
    Give a devotional its primary memory verse from the legacy text fields when
    it has none.

    Devotionals that arrive through the scraper or the plain authoring form carry
    their verse only in `memory_verse_passage` / `memory_verse_content`; nothing
    ever wrote a `MemoryVerse` row for them, so the publish gate refused every one
    of them even though the verse is right there. Deriving it here keeps the gate
    strict (no verse, no publish) without making editors re-enter what they
    already typed.

    Returns the primary verse, or None when the legacy fields are empty too.
    """
    existing = primary_memory_verse(devotional)
    if existing is not None:
        return existing

    reference = (devotional.memory_verse_passage or '').strip()
    text = (devotional.memory_verse_content or '').strip()
    if not reference or not text:
        return None

    verse = MemoryVerse.objects.create(
        devotional=devotional,
        is_primary=True,
        reference_display=reference[:255],
        text_override=text,
    )
    # Drop any prefetched (and now stale) `memory_verses` so the gate sees it.
    getattr(devotional, '_prefetched_objects_cache', {}).pop('memory_verses', None)
    return verse


# `DailyChallenge.title` is what the Today card prints, and the column is this wide.
CHALLENGE_TITLE_LENGTH = 200


def ensure_daily_challenge(devotional):
    """
    Give a published devotional's day its challenge, from the Action Point,
    when nobody has written one.

    The Today card shows a `DailyChallenge` row, and those were only ever made
    by hand in the admin, so the card read "None today" every day. Every
    devotional already ends in an Action Point ("Tell three girls around you
    that they are special and loved by God"), which is what
    `docs/12-gamification.md` asks a challenge to be: one small, real thing to
    do, themed with the day's message.

    A challenge someone wrote for that day always stands: this makes one only
    when the day has none at all, active or not, so switching a derived one off
    in the admin is respected too. A draft gets nothing, since its challenge
    would show on Today before its reading does.

    Returns the day's challenge, or None when there is nothing to make one from.
    """
    from profiles.models import DailyChallenge

    if devotional is None or devotional.status != Devotional.Status.PUBLISHED:
        return None

    existing = DailyChallenge.objects.filter(challenge_date=devotional.date)
    if existing.exists():
        return existing.filter(is_active=True).order_by('-created_at').first()

    action = _one_line(devotional.action_point)
    if not action:
        return None

    return DailyChallenge.objects.create(
        title=_challenge_title(action), description=action, challenge_date=devotional.date,
    )


def _one_line(text):
    return ' '.join((text or '').split())


def _challenge_title(action):
    # Cut at a word, and say that it was cut. The whole of it is in the
    # description.
    if len(action) <= CHALLENGE_TITLE_LENGTH:
        return action
    return action[:CHALLENGE_TITLE_LENGTH - 1].rsplit(' ', 1)[0].rstrip(' ,;:') + '…'


def resync_derived_rows(devotional, before):
    """
    Carry an edit to a devotional's text into the rows that were copied from it.

    The Verse of the Day and the day's challenge are their own rows, made once
    from `memory_verse_*` and `action_point` (`ensure_primary_memory_verse`,
    `ensure_daily_challenge`). Correcting a devotional after it went out, such
    as a scrape that brought in the wrong day's reading, changed the reading but
    left Today showing the old verse and the old challenge.

    `before` holds those three fields as they were before the edit. A row is
    rewritten only while it is still an untouched copy of the old text, so a
    verse or a challenge someone set or changed by hand is left alone.

    Clearing the verse removes its copy from a draft. A published devotional
    never loses its verse here: the serializer refuses that edit, and a
    re-scrape that finds no verse keeps the one it has.
    """
    from profiles.models import DailyChallenge

    old_reference = (before.get('memory_verse_passage') or '').strip()
    old_text = (before.get('memory_verse_content') or '').strip()
    reference = (devotional.memory_verse_passage or '').strip()
    text = (devotional.memory_verse_content or '').strip()
    if (reference, text) != (old_reference, old_text):
        verse = primary_memory_verse(devotional)
        # What `ensure_primary_memory_verse` writes, and nothing since: the
        # same reference and text, no link into the Bible, no translation.
        copied = (
            verse is not None
            and verse.start_verse_id is None
            and verse.translation_id is None
            and verse.reference_display.strip() == old_reference[:255]
            and verse.text_override.strip() == old_text
        )
        if not (reference and text):
            # A published day keeps its Verse of the Day whatever its fields
            # say; the API refuses that edit, and this guards every other path.
            if copied and devotional.status != Devotional.Status.PUBLISHED:
                verse.delete()
        elif verse is None:
            ensure_primary_memory_verse(devotional)
        elif copied:
            verse.reference_display = reference[:255]
            verse.text_override = text
            verse.save()

    old_action = _one_line(before.get('action_point'))
    action = _one_line(devotional.action_point)
    if action != old_action and devotional.status == Devotional.Status.PUBLISHED:
        derived = DailyChallenge.objects.filter(
            challenge_date=devotional.date, description=old_action,
        ) if old_action else DailyChallenge.objects.none()
        if derived.exists():
            if action:
                for challenge in derived:
                    challenge.title = _challenge_title(action)
                    challenge.description = action
                    challenge.save()
            else:
                derived.delete()
        else:
            ensure_daily_challenge(devotional)


def validate_publishable(devotional):
    """
    The publish gate: a devotional without exactly one primary memory verse
    cannot be published, because that verse powers the entire day
    (`docs/07-feature-specifications.md` §5).

    The database already guarantees *at most* one primary (partial unique index
    on `MemoryVerse`); this enforces *at least* one.

    Resolves through `primary_memory_verse` rather than a `.filter().count()` so
    it reads any prefetched `memory_verses` instead of forcing a fresh COUNT per
    devotional — the admin's bulk publish calls this once per selected row.
    """
    if primary_memory_verse(devotional) is None:
        raise ValidationError(
            'A devotional cannot be published without a primary memory verse — '
            'that verse is the Verse of the Day.'
        )
    return True
