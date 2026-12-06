"""
Licensed translations through API.Bible (`bible/apibible.py`): NLT, NKJV, MSG.

The network is never touched: `requests.get` is replaced, and the chapter HTML
is made up in the shape API.Bible sends (no real licensed text in the repo).
"""
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from bible import apibible, services, youversion
from bible.models import BibleTranslation

from .base import make_passage

LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}

CHAPTER_HTML = (
    '<p class="p"><span data-number="16" data-sid="JHN 3:16" class="v">16</span>'
    'For <span class="wj">God</span> so loved &amp; gave.'
    '<span class="f"><span class="ft">A note that must not show.</span></span></p>'
    '<p class="p"><span data-number="17-18" data-sid="JHN 3:17-18" class="v">17-18</span>'
    'Two joined, to the <span class="nd">Lord</span>. <span class="wj">Blessed</span>'
    '<span class="wj"><span class="it">are</span> they.</span></p>'
    '<p class="p"><span data-number="27-29a" data-pubnumber="27-29" data-sid="JHN 3:27-29a" '
    'class="v">27-29a</span> Up to half of 29.</p>'
    '<p class="p"><span data-number="29b-30" data-pubnumber="29-30" data-sid="JHN 3:29b-30" '
    'class="v">29b-30</span> The rest of 29, and 30.</p>'
)


def answer(status_code, content='', fums='token-1'):
    response = mock.Mock(status_code=status_code)
    response.json.return_value = {
        'data': {'id': 'JHN.3', 'content': content},
        'meta': {'fumsToken': fums},
    }
    return response


class SplitVersesTests(TestCase):
    def test_verses_joined_blocks_and_half_verses(self):
        self.assertEqual(
            apibible.split_verses(CHAPTER_HTML),
            [
                (16, 16, 'For God so loved & gave.'),
                (17, 18, 'Two joined, to the Lord. Blessed are they.'),
                (27, 29, 'Up to half of 29.'),
                (29, 30, 'The rest of 29, and 30.'),
            ],
        )


@override_settings(API_BIBLE_KEY='test-key', CACHES=LOCMEM)
class ChapterFetchTests(TestCase):
    def setUp(self):
        cache.clear()

    @mock.patch('bible.apibible.requests.get')
    def test_fetched_with_the_key_and_fums_and_cached_with_its_token(self, get):
        get.return_value = answer(200, CHAPTER_HTML, fums='abc')
        first = apibible.chapter('nlt-id', 'John', 3)
        again = apibible.chapter('nlt-id', 'John', 3)
        self.assertEqual(first, again)
        self.assertEqual('abc', first[1])
        self.assertEqual(1, get.call_count)
        self.assertTrue(get.call_args.args[0].endswith('/bibles/nlt-id/chapters/JHN.3'))
        self.assertEqual('test-key', get.call_args.kwargs['headers']['api-key'])
        self.assertEqual('3', get.call_args.kwargs['params']['fums-version'])

    @mock.patch('bible.apibible.requests.get')
    def test_a_chapter_the_bible_lacks_is_empty(self, get):
        get.return_value = answer(404)
        self.assertEqual(([], None), apibible.chapter('nlt-id', 'John', 99))

    @mock.patch('bible.apibible.requests.get')
    def test_a_refusal_or_outage_is_unavailable(self, get):
        for code in (401, 403, 429, 500):
            cache.clear()
            get.return_value = answer(code)
            with self.assertRaises(youversion.Unavailable):
                apibible.chapter('nlt-id', 'John', 3)

    @override_settings(API_BIBLE_KEY='')
    def test_no_key_is_unavailable(self):
        with self.assertRaises(youversion.Unavailable):
            apibible.chapter('nlt-id', 'John', 3)


@override_settings(API_BIBLE_KEY='test-key', YVP_APP_KEY='', CACHES=LOCMEM)
class ApiBibleReadingTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.web, cls.book, cls.chapter, cls.verses = make_passage(verse_numbers=(16, 17))

    def setUp(self):
        cache.clear()

    def test_the_three_are_added_by_migration(self):
        self.assertEqual(
            {'NLT', 'NKJV', 'MSG'},
            set(BibleTranslation.objects.filter(remote_provider='api_bible')
                .values_list('code', flat=True)),
        )
        msg = BibleTranslation.objects.get(code='MSG')
        self.assertFalse(msg.is_offline_capable)
        self.assertIn('NavPress', msg.copyright_notice)

    @mock.patch('bible.apibible.chapter',
                return_value=([(16, 16, 'Licensed sixteen.')], 'fums-123'))
    def test_lookup_reads_the_text_and_hands_over_the_fums_token(self, _):
        response = self.client.get(
            '/api/v1/bible/lookup/', {'book': 'John', 'chapter': 3, 'translation': 'NLT'})
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual('NLT', response.data['translation']['code'])
        self.assertEqual(['Licensed sixteen.'], [v['text'] for v in response.data['verses']])
        self.assertEqual(str(self.verses[0].id), response.data['verses'][0]['id'])
        self.assertEqual('fums-123', response.data['fums_token'])

    @mock.patch('bible.apibible.chapter', side_effect=youversion.Unavailable('down'))
    def test_lookup_says_unavailable_when_api_bible_fails(self, _):
        response = self.client.get(
            '/api/v1/bible/lookup/', {'book': 'John', 'chapter': 3, 'translation': 'MSG'})
        self.assertEqual(status.HTTP_503_SERVICE_UNAVAILABLE, response.status_code)
        self.assertTrue(response.data['licensed_unavailable'])

    def test_a_self_hosted_lookup_has_no_fums_token(self):
        response = self.client.get(
            '/api/v1/bible/lookup/', {'book': 'John', 'chapter': 3, 'translation': 'WEB'})
        self.assertIsNone(response.data['fums_token'])

    def test_offered_with_the_key_and_youversion_hidden_without_its_own(self):
        response = self.client.get('/api/v1/bible/translations/')
        codes = {row['code'] for row in response.data['results']}
        self.assertTrue({'NLT', 'NKJV', 'MSG'} <= codes)
        self.assertFalse({'NIV', 'AMP'} & codes)

    @override_settings(API_BIBLE_KEY='')
    def test_without_the_key_they_are_not_offered_and_fall_back(self):
        response = self.client.get('/api/v1/bible/translations/')
        codes = {row['code'] for row in response.data['results']}
        self.assertFalse({'NLT', 'NKJV', 'MSG'} & codes)
        self.assertEqual(self.web, services.resolve_translation('NLT'))


class JoinedBlockTests(TestCase):
    """The Message joins verses into blocks and splits some verses between two."""

    BLOCKS = [
        (1, 3, 'One to three.'),
        (4, 6, 'Four to six.'),
        (27, 29, 'Up to half of 29.'),
        (29, 30, 'The rest of 29, and 30.'),
    ]

    @classmethod
    def setUpTestData(cls):
        cls.msg = BibleTranslation.objects.get(code='MSG')

    def read(self, start=None, end=None):
        with mock.patch('bible.apibible.chapter', return_value=(self.BLOCKS, None)):
            return [(v.number, v.last) for v in services.passage(self.msg, 'John', 3, start, end)]

    def test_a_block_that_starts_at_the_verse_leaves_out_the_one_ending_on_it(self):
        self.assertEqual([(29, 30)], self.read(29))
        self.assertEqual([(29, 30)], self.read(29, 30))

    def test_a_block_that_ends_at_the_end_leaves_out_the_one_starting_on_it(self):
        self.assertEqual([(27, 29)], self.read(27, 29))

    def test_a_verse_inside_a_block_answers_the_whole_block(self):
        self.assertEqual([(27, 29)], self.read(28))
        self.assertEqual([(1, 3)], self.read(2))

    def test_a_range_across_blocks_keeps_them_all(self):
        self.assertEqual([(1, 3), (4, 6)], self.read(2, 5))
        self.assertEqual([(27, 29), (29, 30)], self.read(28, 30))

    def test_the_whole_chapter_is_every_block(self):
        self.assertEqual(4, len(self.read()))

    @override_settings(API_BIBLE_KEY='test-key')
    def test_the_reader_is_told_where_each_block_ends(self):
        from rest_framework.test import APIClient

        with mock.patch('bible.apibible.chapter', return_value=(self.BLOCKS, None)):
            response = APIClient().get(
                '/api/v1/bible/lookup/', {'book': 'John', 'chapter': 3, 'translation': 'MSG'})

        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual([(1, 3), (4, 6), (27, 29), (29, 30)],
                         [(v['number'], v['last']) for v in response.data['verses']])
