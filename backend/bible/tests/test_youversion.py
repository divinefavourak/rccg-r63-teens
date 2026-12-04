"""
Licensed translations through YouVersion (`bible/youversion.py`).

The network is never touched: `requests.get` is replaced, and the chapter HTML
is made up in the shape YouVersion sends (no real licensed text in the repo).
"""
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from bible import services, youversion
from bible.models import BibleTranslation

from .base import make_passage

LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}

CHAPTER_HTML = (
    '<div><div class="s1 yv-h">A heading</div>'
    '<div class="p"><span class="yv-v" v="16"></span><span class="yv-vlbl">16</span>'
    'First <span class="wj">words</span> here.</div>'
    '<div class="q1">and a line that goes on,</div>'
    '<div class="p"><span class="yv-v" v="17"></span><span class="yv-vlbl">17</span>'
    'Second &amp; last.</div>'
    '<div class="p"><span class="yv-v" v="18-19"></span><span class="yv-vlbl">18-19</span>'
    'Two joined.</div>'
    '<div class="p"><span class="yv-v" ev="22" v="20"></span><span class="yv-vlbl">20-22</span>'
    'Three joined, end first.</div></div>'
)


def answer(status_code, content=None):
    response = mock.Mock(status_code=status_code)
    response.json.return_value = {'id': 'JHN.3', 'content': content or '', 'reference': 'John 3'}
    return response


def niv():
    return BibleTranslation.objects.get(code='NIV')


class SplitVersesTests(TestCase):
    def test_verses_are_split_on_markers_and_cleaned(self):
        self.assertEqual(
            youversion.split_verses(CHAPTER_HTML),
            [
                (16, 16, 'First words here. and a line that goes on,'),
                (17, 17, 'Second & last.'),
                (18, 19, 'Two joined.'),
                (20, 22, 'Three joined, end first.'),
            ],
        )

    def test_nothing_before_the_first_verse_is_kept(self):
        self.assertEqual(youversion.split_verses('<div class="s1">Only a heading</div>'), [])

    def test_every_canon_book_has_a_usfm_code(self):
        from bible.canon import CANON
        self.assertEqual(66, len({youversion.usfm_book(row[0]) for row in CANON} - {None}))


@override_settings(YVP_APP_KEY='test-key', CACHES=LOCMEM)
class ChapterFetchTests(TestCase):
    def setUp(self):
        cache.clear()

    @mock.patch('bible.youversion.requests.get')
    def test_a_chapter_is_fetched_with_the_key_and_cached(self, get):
        get.return_value = answer(200, CHAPTER_HTML)
        first = youversion.chapter('111', 'John', 3)
        again = youversion.chapter('111', 'John', 3)
        self.assertEqual(first, again)
        self.assertEqual(1, get.call_count)
        url = get.call_args.args[0]
        self.assertTrue(url.endswith('/bibles/111/passages/JHN.3'))
        self.assertEqual('test-key', get.call_args.kwargs['headers']['X-YVP-App-Key'])

    @mock.patch('bible.youversion.requests.get')
    def test_a_book_the_translation_lacks_is_empty_not_an_error(self, get):
        get.return_value = answer(404)
        self.assertEqual([], youversion.chapter('1849', 'Lev', 1))

    @mock.patch('bible.youversion.requests.get')
    def test_a_refusal_or_outage_is_unavailable(self, get):
        for code in (401, 403, 429, 500):
            cache.clear()
            get.return_value = answer(code)
            with self.assertRaises(youversion.Unavailable):
                youversion.chapter('111', 'John', 3)

    @override_settings(YVP_APP_KEY='')
    def test_no_key_is_unavailable(self):
        with self.assertRaises(youversion.Unavailable):
            youversion.chapter('111', 'John', 3)


# API.Bible's key is pinned off, so these see only the YouVersion translations
# whatever the local environment holds (bible/tests/test_apibible.py has those).
@override_settings(YVP_APP_KEY='test-key', API_BIBLE_KEY='', CACHES=LOCMEM)
class LicensedReadingApiTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        # WEB John 3:16 only: 17 has no row to borrow an id from.
        cls.web, cls.book, cls.chapter, cls.verses = make_passage(verse_numbers=(16,))

    def setUp(self):
        cache.clear()

    def test_the_licensed_translations_are_added_by_migration(self):
        self.assertEqual(
            {'NIV': '111', 'NIrV': '110', 'AMP': '1588', 'NASB': '2692', 'TPT': '1849'},
            dict(BibleTranslation.objects.filter(source_type='remote', remote_provider='')
                 .values_list('code', 'remote_id')),
        )
        self.assertFalse(niv().is_offline_capable)
        self.assertTrue(niv().attribution_required)
        self.assertIn('Biblica', niv().copyright_notice)

    def test_the_default_is_never_a_licensed_translation(self):
        self.assertEqual(self.web, services.default_translation())

    @mock.patch('bible.youversion.chapter')
    def test_lookup_reads_the_licensed_text_with_the_base_verse_ids(self, chapter):
        chapter.return_value = [(16, 16, 'Licensed sixteen.'), (17, 17, 'Licensed seventeen.')]
        response = self.client.get(
            '/api/v1/bible/lookup/', {'book': 'John', 'chapter': 3, 'translation': 'NIV'})
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual('NIV', response.data['translation']['code'])
        verses = response.data['verses']
        self.assertEqual(['Licensed sixteen.', 'Licensed seventeen.'], [v['text'] for v in verses])
        # 16 carries WEB's id, so highlights and bookmarks attach to the shared verse.
        self.assertEqual(str(self.verses[0].id), verses[0]['id'])
        self.assertEqual(str(self.chapter.id), verses[0]['chapter'])
        self.assertEqual('John 3:16', verses[0]['reference'])
        self.assertTrue(verses[0]['can_mark'])
        # 17 has no WEB row: shown, but not offered for saving or highlighting.
        self.assertEqual('NIV:John.3.17', verses[1]['id'])
        self.assertFalse(verses[1]['can_mark'])

    @mock.patch('bible.youversion.chapter',
                return_value=[(16, 16, 'Sixteen.'), (17, 19, 'Seventeen to nineteen.')])
    def test_a_verse_inside_a_joined_block_is_found(self, _):
        response = self.client.get(
            '/api/v1/bible/lookup/',
            {'book': 'John', 'chapter': 3, 'start_verse': 18, 'translation': 'NIV'})
        verses = response.data['verses']
        self.assertEqual(['Seventeen to nineteen.'], [v['text'] for v in verses])
        self.assertEqual('John 3:17-19', verses[0]['reference'])

    @mock.patch('bible.youversion.chapter', side_effect=youversion.Unavailable('down'))
    def test_lookup_says_unavailable_when_youversion_fails(self, _):
        response = self.client.get(
            '/api/v1/bible/lookup/', {'book': 'John', 'chapter': 3, 'translation': 'NIV'})
        self.assertEqual(status.HTTP_503_SERVICE_UNAVAILABLE, response.status_code)
        self.assertTrue(response.data['licensed_unavailable'])

    @mock.patch('bible.youversion.chapter', return_value=[(16, 16, 'Licensed sixteen.')])
    def test_a_free_text_reference_is_parsed_against_the_base(self, _):
        response = self.client.get('/api/v1/bible/lookup/', {'q': 'John 3:16', 'translation': 'NIV'})
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual(['Licensed sixteen.'], [v['text'] for v in response.data['verses']])

    @mock.patch('bible.youversion.chapter', return_value=[(16, 16, 'Licensed sixteen.')])
    def test_share_and_copy_carry_the_licensed_copyright(self, _):
        response = self.client.get(
            '/api/v1/bible/share/',
            {'book': 'John', 'chapter': 3, 'start_verse': 16, 'translation': 'NIV'})
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertIn('Licensed sixteen.', response.data['share_text'])
        self.assertIn('Biblica', response.data['share_text'])
        self.assertIn('Biblica', response.data['copy_text'])

    @mock.patch('bible.youversion.chapter',
                return_value=[(16, 16, 'Sixteen.'), (17, 19, 'Seventeen to nineteen.')])
    def test_sharing_a_verse_in_a_joined_block_cites_the_whole_block(self, _):
        response = self.client.get(
            '/api/v1/bible/share/',
            {'book': 'John', 'chapter': 3, 'start_verse': 18, 'translation': 'NIV'})
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertIn('John 3:17-19', response.data['share_text'])

    def test_licensed_translations_are_offered_with_a_key(self):
        response = self.client.get('/api/v1/bible/translations/')
        codes = {row['code'] for row in response.data['results']}
        self.assertTrue({'WEB', 'NIV', 'AMP', 'NASB', 'TPT'} <= codes)

    @override_settings(YVP_APP_KEY='')
    def test_without_a_key_they_are_not_offered_and_fall_back(self):
        response = self.client.get('/api/v1/bible/translations/')
        codes = {row['code'] for row in response.data['results']}
        self.assertEqual({'WEB'}, codes)
        self.assertEqual(self.web, services.resolve_translation('NIV'))

    def test_a_licensed_translation_cannot_be_packed_for_offline(self):
        response = self.client.get('/api/v1/bible/pack/', {'translation': 'NIV'})
        self.assertEqual(status.HTTP_403_FORBIDDEN, response.status_code)
