"""
Bible domain services — all Scripture business logic lives here, not in views.

Covers reference resolution (the `ScriptureRef` resolver the docs require as
"one implementation, everywhere") and the reading layer (history, progress,
continue-reading).

Streak calculation is **not** implemented here. `record_chapter_read` captures
every field a future streak engine needs (`read_on`, a tz-safe local day) and
stops there — Phase 2 owns streaks (`docs/07-feature-specifications.md` §8).
"""
from dataclasses import dataclass
from types import SimpleNamespace

from django.db import transaction

from common.dates import app_today

from .models import (
    BibleChapter, BibleTranslation, BibleVerse, ContinueReading, ReadingHistory,
    ReadingProgress,
)


# ---------------------------------------------------------------------------
# Translations & reference resolution
# ---------------------------------------------------------------------------

def default_translation():
    """
    The translation the reader opens by default (WEB, per docs §11).

    Always a self-hosted one: a licensed translation borrows its books and
    verse rows from the default (`text_base`), so it cannot be the default.
    """
    local = BibleTranslation.objects.filter(
        is_active=True, source_type=BibleTranslation.SourceType.LOCAL)
    return (
        local.filter(is_default=True).first()
        or local.order_by('sort_order', 'code').first()
    )


def resolve_translation(code=None):
    """
    A translation by code, falling back to the default. None if none exist.

    A licensed (remote) translation counts only while this server has the key
    to read it; without one it falls back like an unknown code.
    """
    if code:
        found = BibleTranslation.objects.filter(code__iexact=code, is_active=True).first()
        if found and (not is_remote(found) or remote_ready(found)):
            return found
    return default_translation()


def remote_source(translation):
    """The module a remote translation is read through: `youversion` or `apibible`."""
    from . import apibible, youversion
    if translation.remote_provider == BibleTranslation.RemoteProvider.API_BIBLE:
        return apibible
    return youversion


def remote_ready(translation):
    """Whether this server holds the key to read a remote translation."""
    return remote_source(translation).configured()


def is_remote(translation):
    return translation is not None and translation.source_type == BibleTranslation.SourceType.REMOTE


def text_base(translation):
    """
    The self-hosted translation a licensed one borrows its books and verse rows from.

    A remote translation (NIV through YouVersion) has no rows of its own. Its
    references are parsed against, and its verses carry the ids of, the default
    self-hosted text, so a highlight, bookmark or note made while reading the
    NIV lands on the same verse in every translation.
    """
    if not is_remote(translation):
        return translation
    return default_translation()


class Passage(list):
    """A passage's verses, with the API.Bible fair-use token when there is one."""

    def __init__(self, verses=(), fums_token=None):
        super().__init__(verses)
        self.fums_token = fums_token


@dataclass
class RemoteVerse:
    """
    A verse of a licensed translation, shaped like `BibleVerse` where it is read.

    `id` and `chapter_id` are the base translation's (see `text_base`). A verse
    the base has no row for gets a made-up id and `can_mark=False`, so the
    reader does not offer to save or highlight it (the personal layer needs a
    real row). `last` is the final verse of a joined block (v="25-27").
    """
    id: object
    chapter_id: object
    chapter: object
    number: int
    text: str
    reference: str
    last: int = 0
    can_mark: bool = True


def _without_half_verse_neighbours(texts, start, end):
    """
    Drop a block that only touches the range through a split verse.

    The Message splits some verses between blocks: `27-29a` and `29b-30`. Both
    contain 29, so a request for 29-30 used to answer 27-30. A block that
    starts exactly at `start` is the one asked for, so a block before it that
    merely ends on `start` goes; likewise a block that ends exactly at `end`
    sends away one after it that merely starts on `end`. A request that lands
    inside a block (28 in `27-29a`) still gets that whole block.
    """
    if any(n == start for n, _, _ in texts):
        texts = [b for b in texts if b[0] >= start]
    if any(last == end for _, last, _ in texts):
        texts = [b for b in texts if not (start < b[0] == end < b[1])]
    return texts


def passage(translation, book_osis, chapter_number,
            start_verse_number=None, end_verse_number=None):
    """
    The verses of a passage, as a list, from wherever the translation lives.

    Self-hosted: `resolve_reference`. Licensed: YouVersion or API.Bible
    (`remote_source`), which raise `youversion.Unavailable` when the text cannot
    be read right now. Empty means not in this translation, not an error.

    The list is a `Passage`: from API.Bible it carries the chapter's
    `fums_token`, which a web page showing the text must report.
    """
    if not is_remote(translation):
        return Passage(resolve_reference(
            translation, book_osis, chapter_number, start_verse_number, end_verse_number))

    from . import apibible, canon, references

    source = remote_source(translation)
    fums_token = None
    if source is apibible:
        texts, fums_token = apibible.chapter(translation.remote_id, book_osis, chapter_number)
    else:
        texts = source.chapter(translation.remote_id, book_osis, chapter_number)
    if start_verse_number:
        end = end_verse_number or start_verse_number
        # A joined block (25-27) answers a request for any verse inside it.
        texts = [(n, last, t) for n, last, t in texts if n <= end and last >= start_verse_number]
        texts = _without_half_verse_neighbours(texts, start_verse_number, end)
    if not texts:
        return Passage()

    base = text_base(translation)
    rows = {v.number: v for v in resolve_reference(base, book_osis, chapter_number)} if base else {}
    any_row = next(iter(rows.values()), None)
    if any_row is not None:
        chapter = any_row.chapter
        book_name = chapter.book.name
    else:
        meta = canon.book_meta(book_osis)
        book_name = meta['name'] if meta else book_osis
        chapter = SimpleNamespace(
            id=None, number=chapter_number, book=SimpleNamespace(name=book_name))

    verses = []
    for number, last, text in texts:
        row = rows.get(number)
        verses.append(RemoteVerse(
            id=row.id if row else f'{translation.code}:{book_osis}.{chapter_number}.{number}',
            chapter_id=chapter.id,
            chapter=chapter,
            number=number,
            text=text,
            reference=references.format_reference(
                book_name, chapter_number, number, last if last != number else None),
            last=last,
            can_mark=row is not None,
        ))
    return Passage(verses, fums_token=fums_token)


def resolve_reference(translation, book_osis, chapter_number,
                      start_verse_number=None, end_verse_number=None):
    """
    Resolve a translation-agnostic Scripture address to verse rows.

    Returns an ordered `BibleVerse` queryset (possibly empty — Scripture text is
    not imported yet, and a reference to an unimported book is not an error).
    Whole-chapter references pass no verse numbers.
    """
    if translation is None:
        return BibleVerse.objects.none()

    verses = (
        BibleVerse.objects
        .filter(
            chapter__number=chapter_number,
            chapter__book__translation=translation,
            chapter__book__osis_code__iexact=book_osis,
        )
        .select_related('chapter', 'chapter__book', 'chapter__book__translation')
        .order_by('number')
    )
    if start_verse_number:
        verses = verses.filter(number__gte=start_verse_number)
        verses = verses.filter(number__lte=end_verse_number or start_verse_number)
    return verses


def chapter_queryset():
    """Chapters with their book+translation joined — the N+1 guard for readers."""
    return BibleChapter.objects.select_related('book', 'book__translation')


def verse_queryset():
    """Verses with the full address joined, so `verse.reference` costs no query."""
    return BibleVerse.objects.select_related(
        'chapter', 'chapter__book', 'chapter__book__translation'
    )


# ---------------------------------------------------------------------------
# Reading layer
# ---------------------------------------------------------------------------

@transaction.atomic
def record_chapter_read(user, chapter, furthest_verse_number=None, completed=False):
    """
    Record that ``user`` read ``chapter``.

    Writes three things, each with a distinct purpose:
      * a `ReadingHistory` row  — the append-only event stream (feeds streaks later)
      * a `ReadingProgress` row — the high-water mark within this chapter
      * `ContinueReading`       — the single resumable position

    Progress only ever moves forward: a user re-reading verse 3 of a chapter they
    finished does not rewind their high-water mark.
    """
    from django.utils import timezone as dj_timezone

    history = ReadingHistory.objects.create(user=user, chapter=chapter, read_on=app_today())

    # Feed the Progress spiritual-action stream (Phase 2 integration). Imported
    # locally so the dependency runs bible -> progress at call time only, never at
    # module import.
    from progress import services as progress_services
    from progress.models import ActionType
    progress_services.record_action(
        user, ActionType.CHAPTER_READ, source_reference=f'bible.chapter:{chapter.id}',
    )

    progress, _ = ReadingProgress.objects.get_or_create(user=user, chapter=chapter)
    target = furthest_verse_number or progress.furthest_verse_number
    if target > progress.furthest_verse_number:
        progress.furthest_verse_number = target
    if completed and not progress.is_completed:
        progress.is_completed = True
        progress.completed_at = dj_timezone.now()
    progress.save(update_fields=[
        'furthest_verse_number', 'is_completed', 'completed_at', 'updated_at',
    ])

    set_continue_reading(user, chapter, furthest_verse_number or 1)
    return history


def set_continue_reading(user, chapter, verse_number=1):
    """Move the user's single resumable position."""
    position, _ = ContinueReading.objects.update_or_create(
        user=user, defaults={'chapter': chapter, 'verse_number': verse_number},
    )
    return position


def get_continue_reading(user):
    """
    The user's resumable position, or None.

    Falls back to their most recent `ReadingHistory` entry when no explicit
    position exists — a user who read a chapter before this feature shipped still
    gets a Continue Reading card.
    """
    if not user or not user.is_authenticated:
        return None

    position = (
        ContinueReading.objects
        .select_related('chapter', 'chapter__book', 'chapter__book__translation')
        .filter(user=user)
        .first()
    )
    if position:
        return position

    last = (
        ReadingHistory.objects
        .select_related('chapter', 'chapter__book', 'chapter__book__translation')
        .filter(user=user)
        .first()  # ordering = ['-read_at']
    )
    if not last:
        return None
    return ContinueReading(user=user, chapter=last.chapter, verse_number=1)


def reading_history(user):
    """A user's chapter reads, newest first, fully joined."""
    return (
        ReadingHistory.objects
        .filter(user=user)
        .select_related('chapter', 'chapter__book', 'chapter__book__translation')
    )


def reading_stats(user):
    """
    Distinct chapters and books a user has read, counted by their
    translation-agnostic identity (OSIS code + chapter number) so reading the
    same chapter in two translations is not double-counted.

    This is `bible`'s public reading-metric surface: other bounded contexts (the
    Progress API) compose it rather than querying reading tables directly, so
    Bible internals stay owned by Bible.
    """
    progress = ReadingProgress.objects.filter(user=user)
    return {
        'distinct_chapters_read': progress.values(
            'chapter__book__osis_code', 'chapter__number').distinct().count(),
        'distinct_books_read': progress.values(
            'chapter__book__osis_code').distinct().count(),
    }
