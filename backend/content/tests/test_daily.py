"""
The daily experience: today's devotional, today's memory verse, and the Verse of
the Day.

The invariant under test throughout: **the Verse of the Day is today's
devotional's primary memory verse.** Not random, not separately stored, not
independently selectable.
"""
import datetime
from unittest import mock

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from bible.tests.base import make_passage, make_user
from content.models import Devotional, DiscussionQuestion, MemoryVerse, ScriptureReference
from content.services import daily


def make_devotional(date, title='Today', status=Devotional.Status.PUBLISHED, **kwargs):
    return Devotional.objects.create(
        date=date, title=title, content='Message body.', status=status, **kwargs
    )


def make_memory_verse(devotional, reference='John 3:16', is_primary=True, **kwargs):
    kwargs.setdefault('text_override', 'For God so loved the world...')
    return MemoryVerse.objects.create(
        devotional=devotional, reference_display=reference, is_primary=is_primary, **kwargs
    )


class MemoryVerseModelTests(TestCase):
    def setUp(self):
        self.devotional = make_devotional(datetime.date(2026, 7, 9))

    def test_only_one_primary_memory_verse_per_devotional(self):
        make_memory_verse(self.devotional)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                make_memory_verse(self.devotional, reference='Romans 8:28')

    def test_secondary_memory_verses_are_allowed(self):
        make_memory_verse(self.devotional)
        make_memory_verse(self.devotional, reference='Romans 8:28', is_primary=False)
        self.assertEqual(2, self.devotional.memory_verses.count())

    def test_two_devotionals_may_each_have_a_primary(self):
        other = make_devotional(datetime.date(2026, 7, 10), title='Tomorrow')
        make_memory_verse(self.devotional)
        make_memory_verse(other, reference='Psalm 23:1')
        self.assertEqual(2, MemoryVerse.objects.filter(is_primary=True).count())

    def test_text_prefers_the_override(self):
        verse = make_memory_verse(self.devotional, text_override='Quoted text.')
        self.assertEqual('Quoted text.', verse.text)

    def test_text_derives_from_scripture_when_no_override(self):
        _, _, _, verses = make_passage(verse_numbers=(16,))
        verse = MemoryVerse.objects.create(
            devotional=self.devotional, reference_display='John 3:16',
            start_verse=verses[0], text_override='',
        )
        self.assertEqual('Verse 16 text.', verse.text)

    def test_text_spans_a_verse_range(self):
        _, _, _, verses = make_passage(verse_numbers=(16, 17, 18))
        verse = MemoryVerse.objects.create(
            devotional=self.devotional, reference_display='John 3:16-18',
            start_verse=verses[0], end_verse=verses[2], text_override='',
        )
        self.assertEqual('Verse 16 text. Verse 17 text. Verse 18 text.', verse.text)

    def test_unlinked_verse_without_override_is_invalid(self):
        verse = MemoryVerse(
            devotional=self.devotional, reference_display='John 3:16', text_override=''
        )
        with self.assertRaises(ValidationError):
            verse.clean()

    def test_end_verse_without_start_is_invalid(self):
        _, _, _, verses = make_passage(verse_numbers=(16,))
        verse = MemoryVerse(
            devotional=self.devotional, reference_display='x',
            text_override='t', end_verse=verses[0],
        )
        with self.assertRaises(ValidationError):
            verse.clean()


class VerseOfTheDayTests(TestCase):
    """The single-source-of-truth rule."""

    def setUp(self):
        self.today = datetime.date(2026, 7, 9)
        patcher = mock.patch('content.services.daily.app_today', return_value=self.today)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_verse_of_the_day_is_todays_primary_memory_verse(self):
        devotional = make_devotional(self.today)
        primary = make_memory_verse(devotional, reference='John 3:16')
        make_memory_verse(devotional, reference='Romans 8:28', is_primary=False)

        self.assertEqual(primary, daily.verse_of_the_day())
        self.assertEqual(primary, daily.todays_memory_verse())
        self.assertEqual(devotional, daily.todays_devotional())

    def test_verse_of_the_day_is_deterministic(self):
        """Not randomly generated: repeated calls return the same verse."""
        devotional = make_devotional(self.today)
        primary = make_memory_verse(devotional)
        results = {daily.verse_of_the_day().pk for _ in range(5)}
        self.assertEqual({primary.pk}, results)

    def test_verse_of_the_day_ignores_other_days(self):
        yesterday = make_devotional(self.today - datetime.timedelta(days=1), title='Yesterday')
        make_memory_verse(yesterday, reference='Psalm 1:1')
        tomorrow = make_devotional(self.today + datetime.timedelta(days=1), title='Tomorrow')
        make_memory_verse(tomorrow, reference='Psalm 2:1')

        self.assertIsNone(daily.verse_of_the_day())

    def test_no_devotional_today_yields_no_verse(self):
        self.assertIsNone(daily.todays_devotional())
        self.assertIsNone(daily.todays_memory_verse())
        self.assertIsNone(daily.verse_of_the_day())

    def test_devotional_without_a_primary_verse_yields_no_verse(self):
        devotional = make_devotional(self.today)
        make_memory_verse(devotional, is_primary=False)
        self.assertIsNotNone(daily.todays_devotional())
        self.assertIsNone(daily.verse_of_the_day())

    def test_unpublished_devotional_is_not_todays_devotional(self):
        devotional = make_devotional(self.today, status=Devotional.Status.DRAFT)
        make_memory_verse(devotional)
        self.assertIsNone(daily.todays_devotional())
        self.assertIsNone(daily.verse_of_the_day())
        # ...but an editor previewing drafts can still fetch it.
        self.assertEqual(devotional, daily.todays_devotional(published_only=False))

    def test_primary_memory_verse_uses_prefetched_rows(self):
        devotional = make_devotional(self.today)
        make_memory_verse(devotional)
        fetched = daily.todays_devotional()
        with self.assertNumQueries(0):
            self.assertIsNotNone(daily.primary_memory_verse(fetched))

    def test_primary_memory_verse_of_none_is_none(self):
        self.assertIsNone(daily.primary_memory_verse(None))


class AppTimezoneTests(TestCase):
    """The day boundary is Lagos, not UTC."""

    def test_late_utc_evening_is_already_the_next_lagos_day(self):
        from common.dates import app_today
        # 23:30 UTC on 9 July is 00:30 on 10 July in Lagos (UTC+1).
        moment = datetime.datetime(2026, 7, 9, 23, 30, tzinfo=datetime.timezone.utc)
        with mock.patch('common.dates.timezone.now', return_value=moment):
            self.assertEqual(datetime.date(2026, 7, 10), app_today())

    def test_midday_utc_is_the_same_lagos_day(self):
        from common.dates import app_today
        moment = datetime.datetime(2026, 7, 9, 12, 0, tzinfo=datetime.timezone.utc)
        with mock.patch('common.dates.timezone.now', return_value=moment):
            self.assertEqual(datetime.date(2026, 7, 9), app_today())


class PublishGateTests(TestCase):
    def test_devotional_without_a_primary_verse_cannot_publish(self):
        devotional = make_devotional(datetime.date(2026, 7, 9), status=Devotional.Status.DRAFT)
        with self.assertRaises(ValidationError):
            daily.validate_publishable(devotional)

    def test_devotional_with_a_primary_verse_may_publish(self):
        devotional = make_devotional(datetime.date(2026, 7, 9), status=Devotional.Status.DRAFT)
        make_memory_verse(devotional)
        self.assertTrue(daily.validate_publishable(devotional))

    def test_a_secondary_verse_alone_does_not_satisfy_the_gate(self):
        devotional = make_devotional(datetime.date(2026, 7, 9), status=Devotional.Status.DRAFT)
        make_memory_verse(devotional, is_primary=False)
        with self.assertRaises(ValidationError):
            daily.validate_publishable(devotional)


class ScriptureReferenceTests(TestCase):
    def setUp(self):
        self.devotional = make_devotional(datetime.date(2026, 7, 9))

    def test_reference_resolves_against_a_translation(self):
        translation, _, _, _ = make_passage(verse_numbers=(16, 17))
        reference = ScriptureReference.objects.create(
            devotional=self.devotional, reference_display='John 3:16-17',
            book_osis='John', chapter_number=3,
            start_verse_number=16, end_verse_number=17,
        )
        self.assertEqual([16, 17], [v.number for v in reference.resolve(translation)])

    def test_reference_to_unimported_text_resolves_empty(self):
        translation, _, _, _ = make_passage()
        reference = ScriptureReference.objects.create(
            devotional=self.devotional, reference_display='Revelation 22:1',
            book_osis='Rev', chapter_number=22, start_verse_number=1,
        )
        self.assertEqual(0, reference.resolve(translation).count())

    def test_inverted_verse_range_is_invalid(self):
        reference = ScriptureReference(
            devotional=self.devotional, reference_display='x', book_osis='John',
            chapter_number=3, start_verse_number=17, end_verse_number=16,
        )
        with self.assertRaises(ValidationError):
            reference.clean()

    def test_end_verse_without_start_is_invalid(self):
        reference = ScriptureReference(
            devotional=self.devotional, reference_display='x', book_osis='John',
            chapter_number=3, end_verse_number=16,
        )
        with self.assertRaises(ValidationError):
            reference.clean()


class DailyApiTests(APITestCase):
    def setUp(self):
        self.today = datetime.date(2026, 7, 9)
        patcher = mock.patch('content.services.daily.app_today', return_value=self.today)
        patcher.start()
        self.addCleanup(patcher.stop)

        view_patcher = mock.patch('content.views.app_today', return_value=self.today)
        view_patcher.start()
        self.addCleanup(view_patcher.stop)

        self.devotional = make_devotional(self.today)
        self.primary = make_memory_verse(self.devotional, reference='John 3:16')

    def test_verse_of_the_day_is_public(self):
        response = self.client.get(reverse('verse-of-the-day'))
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual('John 3:16', response.data['reference_display'])
        self.assertTrue(response.data['is_primary'])

    def test_verse_of_the_day_matches_todays_memory_verse_endpoint(self):
        votd = self.client.get(reverse('verse-of-the-day'))
        memory = self.client.get(reverse('devotional-todays-memory-verse'))
        self.assertEqual(status.HTTP_200_OK, memory.status_code)
        self.assertEqual(votd.data['id'], memory.data['id'])

    def test_verse_of_the_day_404s_on_a_pipeline_gap(self):
        self.primary.delete()
        response = self.client.get(reverse('verse-of-the-day'))
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

    def test_todays_devotional_embeds_the_memory_verse(self):
        response = self.client.get(reverse('devotional-today'))
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual('John 3:16', response.data['memory_verse']['reference_display'])

    def test_devotional_detail_embeds_references_and_questions(self):
        ScriptureReference.objects.create(
            devotional=self.devotional, reference_display='Psalm 139:14',
            book_osis='Ps', chapter_number=139, start_verse_number=14,
        )
        DiscussionQuestion.objects.create(
            devotional=self.devotional, text='What does this mean to you?', order=1
        )
        response = self.client.get(reverse('devotional-detail', args=[self.devotional.id]))
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual(1, len(response.data['scripture_references']))
        self.assertEqual(1, len(response.data['discussion_questions']))

    def test_memory_verse_write_requires_content_manage(self):
        self.client.force_authenticate(make_user('teen'))
        response = self.client.post(
            reverse('memory-verse-list'),
            {'devotional': str(self.devotional.id), 'reference_display': 'X',
             'text_override': 'y'},
        )
        self.assertEqual(status.HTTP_403_FORBIDDEN, response.status_code)

    def test_memory_verse_read_is_public(self):
        response = self.client.get(reverse('memory-verse-list'))
        self.assertEqual(status.HTTP_200_OK, response.status_code)

    def test_memory_verse_payload_has_null_translation_fields_when_unlinked(self):
        """The keys must exist as null, not vanish, when no translation is set."""
        response = self.client.get(reverse('verse-of-the-day'))
        self.assertIn('translation_code', response.data)
        self.assertIn('attribution', response.data)
        self.assertIsNone(response.data['translation_code'])
        self.assertIsNone(response.data['attribution'])

    def test_memory_verse_payload_carries_attribution_when_linked(self):
        translation, _, _, _ = make_passage()
        self.primary.translation = translation
        self.primary.save(update_fields=['translation'])
        response = self.client.get(reverse('verse-of-the-day'))
        self.assertEqual('WEB', response.data['translation_code'])
        self.assertEqual('(WEB)', response.data['attribution'])


class MemoryVerseWriteApiTests(APITestCase):
    """Admin writes to memory verses go through `content.manage`."""

    @classmethod
    def setUpTestData(cls):
        from django.core.management import call_command
        from hierarchy import services as hierarchy_services
        from identity.authorization import assign_role
        from identity.models import Role

        call_command('seed_rbac', verbosity=0)
        national = hierarchy_services.create_root('RCCG National')
        cls.editor = make_user('editor')
        assign_role(
            cls.editor,
            Role.objects.get(code='national_coordinator'),
            national,
            enforce_escalation=False,
        )
        cls.devotional = make_devotional(datetime.date(2026, 7, 9))

    def setUp(self):
        self.client.force_authenticate(self.editor)

    def test_editor_can_create_a_primary_memory_verse(self):
        response = self.client.post(reverse('memory-verse-list'), {
            'devotional': str(self.devotional.id),
            'reference_display': 'John 3:16',
            'text_override': 'For God so loved the world...',
            'is_primary': True,
        })
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)

    def test_second_primary_memory_verse_is_a_400_not_a_500(self):
        make_memory_verse(self.devotional)
        response = self.client.post(reverse('memory-verse-list'), {
            'devotional': str(self.devotional.id),
            'reference_display': 'Romans 8:28',
            'text_override': 'And we know...',
            'is_primary': True,
        })
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

    def test_a_secondary_memory_verse_is_accepted_alongside_a_primary(self):
        make_memory_verse(self.devotional)
        response = self.client.post(reverse('memory-verse-list'), {
            'devotional': str(self.devotional.id),
            'reference_display': 'Romans 8:28',
            'text_override': 'And we know...',
            'is_primary': False,
        })
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)

    def test_updating_the_existing_primary_does_not_clash_with_itself(self):
        primary = make_memory_verse(self.devotional)
        response = self.client.patch(
            reverse('memory-verse-detail', args=[primary.id]),
            {'reference_display': 'John 3:16-17'},
        )
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual('John 3:16-17', response.data['reference_display'])


class DraftDevotionalPartsArePrivateTests(APITestCase):
    """
    A devotional's parts are reachable by their own URLs, so the published-only
    gate has to be applied to *their* querysets too. Filtering only
    `/devotionals/` would still let anyone read an unreleased devotional's
    memory verse via `/memory-verses/?devotional=<draft-id>`.
    """

    @classmethod
    def setUpTestData(cls):
        cls.draft = make_devotional(
            datetime.date(2026, 7, 8), title='Unreleased', status=Devotional.Status.DRAFT
        )
        cls.published = make_devotional(datetime.date(2026, 7, 9))
        cls.draft_verse = make_memory_verse(cls.draft, reference='Unreleased 1:1')
        cls.public_verse = make_memory_verse(cls.published)
        cls.draft_question = DiscussionQuestion.objects.create(
            devotional=cls.draft, text='Unreleased question?'
        )
        cls.draft_reference = ScriptureReference.objects.create(
            devotional=cls.draft, reference_display='Unreleased 1:1',
            book_osis='John', chapter_number=1,
        )

    def _ids(self, url, **params):
        response = self.client.get(url, params)
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        results = response.data.get('results', response.data)
        return {item['id'] for item in results}

    def test_anonymous_memory_verse_list_omits_draft_verses(self):
        ids = self._ids(reverse('memory-verse-list'))
        self.assertIn(str(self.public_verse.id), ids)
        self.assertNotIn(str(self.draft_verse.id), ids)

    def test_filtering_by_a_draft_devotional_returns_nothing(self):
        self.assertEqual(
            set(), self._ids(reverse('memory-verse-list'), devotional=str(self.draft.id))
        )

    def test_anonymous_retrieve_of_a_draft_memory_verse_is_404(self):
        response = self.client.get(reverse('memory-verse-detail', args=[self.draft_verse.id]))
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

    def test_anonymous_retrieve_of_a_draft_discussion_question_is_404(self):
        response = self.client.get(
            reverse('discussion-question-detail', args=[self.draft_question.id])
        )
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

    def test_anonymous_retrieve_of_a_draft_scripture_reference_is_404(self):
        response = self.client.get(
            reverse('scripture-reference-detail', args=[self.draft_reference.id])
        )
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

    def test_a_content_manager_still_sees_draft_parts(self):
        from django.core.management import call_command
        from hierarchy import services as hierarchy_services
        from identity.authorization import assign_role
        from identity.models import Role

        call_command('seed_rbac', verbosity=0)
        editor = make_user('draft-editor')
        assign_role(
            editor,
            Role.objects.get(code='national_coordinator'),
            hierarchy_services.create_root('RCCG National'),
            enforce_escalation=False,
        )
        self.client.force_authenticate(editor)
        self.assertIn(str(self.draft_verse.id), self._ids(reverse('memory-verse-list')))


class PublishedAtTests(TestCase):
    """
    The scraper and the admin set `status` directly. The reminder ladder reads
    `published_at` to tell a late devotional from an on-time one, so every
    path that publishes must leave it set.
    """

    def test_saving_as_published_stamps_the_moment(self):
        devotional = make_devotional(datetime.date(2026, 7, 1))

        self.assertIsNotNone(devotional.published_at)

    def test_a_draft_has_none(self):
        devotional = make_devotional(
            datetime.date(2026, 7, 2), status=Devotional.Status.DRAFT)

        self.assertIsNone(devotional.published_at)

    def test_a_status_only_save_still_stores_it(self):
        devotional = make_devotional(
            datetime.date(2026, 7, 3), status=Devotional.Status.DRAFT)
        devotional.status = Devotional.Status.PUBLISHED
        devotional.save(update_fields=['status'])

        devotional.refresh_from_db()
        self.assertIsNotNone(devotional.published_at)

    def test_an_existing_stamp_is_kept(self):
        devotional = make_devotional(datetime.date(2026, 7, 4))
        first = devotional.published_at

        devotional.title = 'Edited'
        devotional.save()

        self.assertEqual(devotional.published_at, first)


class PublishActionTests(TestCase):
    """
    The admin's bulk publish must go through the review service — not a bulk
    UPDATE (which would leave `published_at` null), and not `devotional.publish()`
    (which would make the admin a one-click hole in the two-person rule).
    """

    def _publish_via_admin(self, devotional):
        from content.admin import DevotionalAdmin

        admin_instance = DevotionalAdmin(Devotional, mock.Mock())
        with mock.patch.object(DevotionalAdmin, 'message_user'):
            admin_instance.publish_selected(
                mock.Mock(), Devotional.objects.filter(pk=devotional.pk)
            )

    def _approved_devotional(self, on=datetime.date(2026, 7, 9)):
        """A devotional that has passed the two-person gate."""
        from content.services import review

        devotional = make_devotional(on, status=Devotional.Status.DRAFT)
        make_memory_verse(devotional)

        review.submit_for_review(devotional, make_user('pub-author'))
        review.approve(devotional, make_user('pub-reviewer'))
        return devotional

    def test_publishing_an_approved_devotional_stamps_published_at(self):
        devotional = self._approved_devotional()

        self._publish_via_admin(devotional)

        devotional.refresh_from_db()
        self.assertEqual(Devotional.Status.PUBLISHED, devotional.status)
        self.assertIsNotNone(devotional.published_at)

    def test_the_admin_cannot_publish_an_unreviewed_draft(self):
        """
        docs/07-feature-specifications.md §5 — the two-person rule. An admin action
        that called `devotional.publish()` directly would let one person push
        region-wide content live alone, which is precisely what the rule forbids.
        """
        devotional = make_devotional(
            datetime.date(2026, 7, 10), status=Devotional.Status.DRAFT
        )
        make_memory_verse(devotional)

        self._publish_via_admin(devotional)

        devotional.refresh_from_db()
        self.assertEqual(Devotional.Status.DRAFT, devotional.status)
        self.assertIsNone(devotional.published_at)

    def test_the_publish_gate_reads_prefetched_verses_without_extra_queries(self):
        devotional = make_devotional(datetime.date(2026, 7, 9))
        make_memory_verse(devotional)
        prefetched = Devotional.objects.prefetch_related('memory_verses').get(pk=devotional.pk)
        with self.assertNumQueries(0):
            daily.validate_publishable(prefetched)


class DevotionalRegressionTests(APITestCase):
    """Existing devotional behaviour must survive the Scripture phase."""

    def setUp(self):
        self.today = datetime.date(2026, 7, 9)
        patcher = mock.patch('content.views.app_today', return_value=self.today)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.devotional = make_devotional(self.today)

    def test_devotional_list_still_works(self):
        response = self.client.get(reverse('devotional-list'))
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual(1, response.data['count'])

    def test_today_endpoint_still_works_without_a_memory_verse(self):
        """A legacy devotional with no MemoryVerse row still renders."""
        response = self.client.get(reverse('devotional-today'))
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertIsNone(response.data['memory_verse'])

    def test_legacy_memory_verse_string_fields_are_untouched(self):
        self.devotional.memory_verse_passage = 'John 3:16'
        self.devotional.memory_verse_content = 'For God so loved...'
        self.devotional.save()
        response = self.client.get(reverse('devotional-detail', args=[self.devotional.id]))
        self.assertEqual('John 3:16', response.data['memory_verse_passage'])

    def test_today_endpoint_404s_when_no_devotional(self):
        self.devotional.delete()
        response = self.client.get(reverse('devotional-today'))
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

    def test_unpublished_devotional_hidden_from_anonymous_list(self):
        self.devotional.status = Devotional.Status.DRAFT
        self.devotional.save(update_fields=['status'])
        response = self.client.get(reverse('devotional-list'))
        self.assertEqual(0, response.data['count'])


class ScrapedDevotionalVerseTests(TestCase):
    """
    A devotional the scraper saves is published without going through review,
    so the scraper has to write the Verse of the Day row itself.
    """

    DAY = datetime.date(2026, 10, 10)
    SCRAPED = {
        'date': DAY,
        'title': 'Women Who Show God\'s Glory',
        'slug': '2026-10-10-women-who-show-gods-glory',
        'content': 'From the beginning of time...',
        'memory_verse_passage': 'Proverbs 31:30',
        'memory_verse_content': 'Favour is deceitful, and beauty is vain...',
        'source_url': 'https://example.com',
        'status': 'published',
    }

    def scrape(self, data, **kwargs):
        from content.services.devotional_scraper import scrape_and_save_devotional
        with mock.patch(
            'content.services.devotional_scraper.RCCGOnlineScraper.scrape', return_value=None,
        ), mock.patch(
            'content.services.devotional_scraper.DevotionalScraper.scrape',
            return_value=dict(data),
        ):
            return scrape_and_save_devotional(self.DAY, **kwargs)

    def test_a_scraped_devotional_has_its_verse_of_the_day(self):
        self.scrape(self.SCRAPED)

        verse = daily.primary_memory_verse(Devotional.objects.get(date=self.DAY))
        self.assertIsNotNone(verse)
        self.assertEqual(verse.reference_display, 'Proverbs 31:30')

    def test_scraping_the_same_day_again_does_not_add_a_second_verse(self):
        self.scrape(self.SCRAPED)
        self.scrape(self.SCRAPED, force=True)

        devotional = Devotional.objects.get(date=self.DAY)
        self.assertEqual(devotional.memory_verses.filter(is_primary=True).count(), 1)

    def test_a_scrape_with_no_verse_makes_none_up(self):
        data = {**self.SCRAPED, 'memory_verse_passage': '', 'memory_verse_content': ''}
        self.scrape(data)

        self.assertIsNone(daily.primary_memory_verse(Devotional.objects.get(date=self.DAY)))


class BackfillMemoryVersesTests(TestCase):
    """`manage.py backfill_memory_verses`, for the ones saved before the fix."""

    def run_command(self, *args):
        from io import StringIO

        from django.core.management import call_command
        out = StringIO()
        call_command('backfill_memory_verses', *args, stdout=out)
        return out.getvalue()

    def test_gives_a_verse_to_a_devotional_that_only_has_the_text(self):
        devotional = make_devotional(
            datetime.date(2026, 10, 10),
            memory_verse_passage='Proverbs 31:30', memory_verse_content='Favour is deceitful...',
        )

        output = self.run_command()

        self.assertIn('1 devotional(s) given', output)
        self.assertEqual(
            daily.primary_memory_verse(Devotional.objects.get(pk=devotional.pk)).reference_display,
            'Proverbs 31:30',
        )

    def test_leaves_alone_a_devotional_that_already_has_one(self):
        devotional = make_devotional(
            datetime.date(2026, 10, 10),
            memory_verse_passage='Proverbs 31:30', memory_verse_content='Favour is deceitful...',
        )
        make_memory_verse(devotional, reference='John 3:16')

        output = self.run_command()

        self.assertIn('0 devotional(s) given', output)
        self.assertEqual(devotional.memory_verses.count(), 1)

    def test_a_dry_run_changes_nothing(self):
        devotional = make_devotional(
            datetime.date(2026, 10, 10),
            memory_verse_passage='Proverbs 31:30', memory_verse_content='Favour is deceitful...',
        )

        output = self.run_command('--dry-run')

        self.assertIn('1 devotional(s) would be given', output)
        self.assertEqual(devotional.memory_verses.count(), 0)


class ChallengeFromActionPointTests(TestCase):
    """With no challenge written for the day, the devotional's Action Point is it."""

    DAY = datetime.date(2026, 10, 11)
    ACTION = 'Tell three girls around you that they are special and loved by God.'

    def challenges(self):
        from profiles.models import DailyChallenge
        return DailyChallenge.objects.filter(challenge_date=self.DAY)

    def test_a_published_devotional_gives_its_day_a_challenge(self):
        devotional = make_devotional(self.DAY, action_point=self.ACTION)

        challenge = daily.ensure_daily_challenge(devotional)

        self.assertEqual(challenge.title, self.ACTION)
        self.assertEqual(challenge.challenge_date, self.DAY)
        self.assertEqual(self.challenges().count(), 1)

    def test_asking_twice_makes_one(self):
        devotional = make_devotional(self.DAY, action_point=self.ACTION)

        daily.ensure_daily_challenge(devotional)
        daily.ensure_daily_challenge(devotional)

        self.assertEqual(self.challenges().count(), 1)

    def test_a_challenge_someone_wrote_is_left_alone(self):
        from profiles.models import DailyChallenge
        written = DailyChallenge.objects.create(
            title='Pray for one friend by name', description='...', challenge_date=self.DAY)
        devotional = make_devotional(self.DAY, action_point=self.ACTION)

        self.assertEqual(daily.ensure_daily_challenge(devotional), written)
        self.assertEqual(self.challenges().count(), 1)

    def test_one_that_was_switched_off_is_not_made_again(self):
        from profiles.models import DailyChallenge
        DailyChallenge.objects.create(
            title=self.ACTION, description=self.ACTION, challenge_date=self.DAY, is_active=False)
        devotional = make_devotional(self.DAY, action_point=self.ACTION)

        self.assertIsNone(daily.ensure_daily_challenge(devotional))
        self.assertEqual(self.challenges().count(), 1)

    def test_a_draft_gets_none(self):
        devotional = make_devotional(
            self.DAY, action_point=self.ACTION, status=Devotional.Status.DRAFT)

        self.assertIsNone(daily.ensure_daily_challenge(devotional))
        self.assertEqual(self.challenges().count(), 0)

    def test_no_action_point_means_no_challenge(self):
        devotional = make_devotional(self.DAY, action_point='  ')

        self.assertIsNone(daily.ensure_daily_challenge(devotional))

    def test_a_long_action_point_is_cut_at_a_word_for_the_card(self):
        long_action = ' '.join(['encourage'] * 40)
        devotional = make_devotional(self.DAY, action_point=long_action)

        challenge = daily.ensure_daily_challenge(devotional)

        self.assertLessEqual(len(challenge.title), daily.CHALLENGE_TITLE_LENGTH)
        self.assertTrue(challenge.title.endswith('encourage…'))
        self.assertEqual(challenge.description, long_action)


class EditPublishedDevotionalTests(APITestCase):
    """
    Correcting a devotional that has already gone out, such as a scrape that
    brought in the wrong day's reading. The Verse of the Day and the challenge
    are rows copied from the text, so they must follow the edit.
    """

    DAY = datetime.date(2026, 12, 3)

    @classmethod
    def setUpTestData(cls):
        from django.core.management import call_command
        from hierarchy import services as hierarchy_services
        from identity.authorization import assign_role
        from identity.models import Role

        call_command('seed_rbac', verbosity=0)
        national = hierarchy_services.create_root('RCCG National')
        cls.editor = make_user('editor')
        assign_role(
            cls.editor,
            Role.objects.get(code='national_coordinator'),
            national,
            enforce_escalation=False,
        )

    def setUp(self):
        self.client.force_authenticate(self.editor)
        self.devotional = make_devotional(
            self.DAY,
            title='Fuss About Smoking',
            memory_verse_passage='1 Corinthians 6:20',
            memory_verse_content='For ye are bought with a price...',
            action_point='Say no to smoking.',
        )
        daily.ensure_primary_memory_verse(self.devotional)
        daily.ensure_daily_challenge(self.devotional)

    def edit(self, **fields):
        return self.client.patch(
            reverse('devotional-detail', args=[self.devotional.id]), fields, format='json',
        )

    def test_a_published_devotional_can_be_corrected_and_stays_published(self):
        response = self.edit(title='Be Cautious Of Online Friendships II')

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.devotional.refresh_from_db()
        self.assertEqual(self.devotional.title, 'Be Cautious Of Online Friendships II')
        self.assertEqual(self.devotional.status, Devotional.Status.PUBLISHED)

    def test_the_verse_of_the_day_follows_a_changed_memory_verse(self):
        self.edit(memory_verse_passage='Proverbs 13:20', memory_verse_content='He that walketh...')

        verse = daily.primary_memory_verse(Devotional.objects.get(pk=self.devotional.pk))
        self.assertEqual(verse.reference_display, 'Proverbs 13:20')
        self.assertEqual(verse.text, 'He that walketh...')
        self.assertEqual(self.devotional.memory_verses.count(), 1)

    def test_a_verse_set_by_hand_is_left_alone(self):
        verse = daily.primary_memory_verse(self.devotional)
        verse.reference_display = 'John 15:14'
        verse.save()

        self.edit(memory_verse_passage='Proverbs 13:20', memory_verse_content='He that walketh...')

        verse.refresh_from_db()
        self.assertEqual(verse.reference_display, 'John 15:14')

    def test_verse_text_changed_by_hand_is_left_alone(self):
        verse = daily.primary_memory_verse(self.devotional)
        verse.text_override = 'Ye are bought with a price (a hand-picked translation).'
        verse.save()

        self.edit(memory_verse_passage='Proverbs 13:20', memory_verse_content='He that walketh...')

        verse.refresh_from_db()
        self.assertEqual(verse.reference_display, '1 Corinthians 6:20')
        self.assertEqual(
            verse.text_override, 'Ye are bought with a price (a hand-picked translation).',
        )

    def test_a_verse_given_a_translation_by_hand_is_left_alone(self):
        from bible.tests.base import make_translation

        verse = daily.primary_memory_verse(self.devotional)
        verse.translation = make_translation(code='KJV', is_default=False)
        verse.save()

        self.edit(memory_verse_passage='Proverbs 13:20', memory_verse_content='He that walketh...')

        verse.refresh_from_db()
        self.assertEqual(verse.reference_display, '1 Corinthians 6:20')
        self.assertEqual(verse.text_override, 'For ye are bought with a price...')

    def test_a_published_devotional_cannot_lose_its_memory_verse(self):
        response = self.edit(memory_verse_passage='')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('memory_verse_passage', response.data)
        self.devotional.refresh_from_db()
        self.assertEqual(self.devotional.memory_verse_passage, '1 Corinthians 6:20')
        self.assertIsNotNone(daily.primary_memory_verse(self.devotional))

    def test_clearing_a_drafts_memory_verse_removes_the_copy(self):
        Devotional.objects.filter(pk=self.devotional.pk).update(status=Devotional.Status.DRAFT)

        response = self.edit(memory_verse_passage='', memory_verse_content='')

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertFalse(self.devotional.memory_verses.exists())

    def test_the_challenge_follows_a_changed_action_point(self):
        from profiles.models import DailyChallenge

        self.edit(action_point='Check who you are talking to online.')

        challenges = DailyChallenge.objects.filter(challenge_date=self.DAY)
        self.assertEqual(challenges.count(), 1)
        self.assertEqual(challenges.get().description, 'Check who you are talking to online.')

    def test_clearing_the_action_point_removes_the_copied_challenge(self):
        from profiles.models import DailyChallenge

        response = self.edit(action_point='')

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertFalse(DailyChallenge.objects.filter(challenge_date=self.DAY).exists())

    def test_a_challenge_written_by_hand_is_left_alone(self):
        from profiles.models import DailyChallenge

        DailyChallenge.objects.filter(challenge_date=self.DAY).update(
            title='Pray for a friend', description='Pray for a friend',
        )

        self.edit(action_point='Check who you are talking to online.')

        self.assertEqual(
            DailyChallenge.objects.get(challenge_date=self.DAY).description, 'Pray for a friend',
        )

    def test_a_failed_resync_rolls_the_rescrape_back_so_a_retry_applies_it(self):
        from content.services.devotional_scraper import scrape_and_save_devotional

        scraped = {
            'date': self.DAY,
            'title': 'Be Cautious Of Online Friendships II',
            'content': 'The right message.',
            'memory_verse_passage': 'Proverbs 13:20',
            'memory_verse_content': 'He that walketh...',
            'status': 'published',
        }

        def scrape(**patches):
            with mock.patch(
                'content.services.devotional_scraper.RCCGOnlineScraper.scrape', return_value=None,
            ), mock.patch(
                'content.services.devotional_scraper.DevotionalScraper.scrape',
                return_value=dict(scraped),
            ):
                if patches:
                    with mock.patch(
                        'content.services.daily.resync_derived_rows', **patches,
                    ):
                        return scrape_and_save_devotional(self.DAY, force=True)
                return scrape_and_save_devotional(self.DAY, force=True)

        self.assertIsNone(scrape(side_effect=RuntimeError('database went away')))
        self.devotional.refresh_from_db()
        self.assertEqual(self.devotional.title, 'Fuss About Smoking')

        scrape()
        verse = daily.primary_memory_verse(Devotional.objects.get(pk=self.devotional.pk))
        self.assertEqual(verse.reference_display, 'Proverbs 13:20')

    def test_a_rescrape_with_no_verse_keeps_the_published_verse_of_the_day(self):
        from content.services.devotional_scraper import scrape_and_save_devotional

        scraped = {
            'date': self.DAY,
            'title': 'Be Cautious Of Online Friendships II',
            'content': 'The right message.',
            'memory_verse_passage': '',
            'memory_verse_content': '',
        }
        with mock.patch(
            'content.services.devotional_scraper.RCCGOnlineScraper.scrape', return_value=None,
        ), mock.patch(
            'content.services.devotional_scraper.DevotionalScraper.scrape',
            return_value=dict(scraped),
        ):
            scrape_and_save_devotional(self.DAY, force=True)

        devotional = Devotional.objects.get(pk=self.devotional.pk)
        self.assertEqual(devotional.title, 'Be Cautious Of Online Friendships II')
        self.assertEqual(devotional.memory_verse_passage, '1 Corinthians 6:20')
        self.assertEqual(daily.primary_memory_verse(devotional).reference_display, '1 Corinthians 6:20')
