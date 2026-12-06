"""The page and preview card behind a shared verse link (`bible/share_views.py`)."""
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from bible.tests.test_sharing import import_web


@override_settings(
    FRONTEND_URL='https://www.thefaithtribe.live',
    PUBLIC_API_URL='https://api.thefaithtribe.live',
    WEB_APP_URL='https://app.thefaithtribe.live',
    MOBILE_APP_SCHEME='faithtribe',
    ANDROID_APP_PACKAGE='org.example.faithtribe',
)
class VerseSharePageTests(TestCase):

    def setUp(self):
        cache.clear()
        import_web()

    def page(self, book='John', chapter=1, **query):
        return self.client.get(reverse('bible-share-page', args=[book, chapter]), query)

    def test_the_preview_is_the_verse(self):
        response = self.page(verse=2, t='WEB')

        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('<meta property="og:title" content="John 1:2 (WEB)">', html)
        self.assertIn('<meta property="og:description" content="He came to Jesus by night.">', html)
        self.assertIn(
            'content="https://api.thefaithtribe.live/api/v1/bible/share/John/1/card.jpg?verse=2&amp;t=WEB"',
            html)
        self.assertIn('summary_large_image', html)
        self.assertNotIn('og-image.jpg', html)

    def test_a_person_is_sent_to_the_reader_at_the_verse(self):
        html = self.page(verse=2, t='WEB').content.decode()

        self.assertIn(
            'https://app.thefaithtribe.live/bible?book=John&amp;chapter=1&amp;verse=2&amp;translation=WEB',
            html)
        self.assertIn('intent://bible?book=John&amp;chapter=1&amp;verse=2&amp;translation=WEB#Intent;'
                      'scheme=faithtribe;package=org.example.faithtribe;', html)

    def test_book_codes_are_read_in_any_case(self):
        self.assertEqual(self.page(book='john', verse=1).status_code, 200)

    def test_a_link_without_a_translation_uses_the_default(self):
        html = self.page(verse=1).content.decode()
        self.assertIn('John 1:1 (WEB)', html)

    def test_an_unknown_translation_falls_back_to_the_default(self):
        html = self.page(verse=1, t='XYZ').content.decode()
        self.assertIn('John 1:1 (WEB)', html)

    def test_a_link_to_a_chapter_previews_its_opening_verses(self):
        response = self.page()
        self.assertEqual(response.status_code, 200)
        self.assertIn('<meta property="og:title" content="John 1 (WEB)">', response.content.decode())

    def test_a_range_is_quoted_whole(self):
        html = self.page(verse=1, end=2).content.decode()
        self.assertIn('John 1:1-2 (WEB)', html)
        self.assertIn('verse=1&amp;to=2', html)

    def test_a_book_that_does_not_exist_is_a_404_with_a_way_on(self):
        response = self.page(book='Nope', verse=1)
        self.assertEqual(response.status_code, 404)
        self.assertIn('https://app.thefaithtribe.live/bible', response.content.decode())

    def test_a_verse_with_no_text_is_a_404(self):
        response = self.page(chapter=40, verse=1)
        self.assertEqual(response.status_code, 404)

    def test_the_text_is_escaped(self):
        html = self.page(chapter=1, verse=3).content.decode()
        self.assertIn('&quot;Most certainly I tell you.&quot;', html)


@override_settings(PUBLIC_API_URL='https://api.thefaithtribe.live')
class VerseShareCardTests(TestCase):

    def setUp(self):
        cache.clear()
        import_web()

    def test_the_card_is_a_preview_sized_jpeg(self):
        from io import BytesIO

        from PIL import Image

        response = self.client.get(
            reverse('bible-share-card', args=['John', 1]), {'verse': 1, 't': 'WEB'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/jpeg')
        self.assertLess(len(response.content), 300 * 1024)
        self.assertEqual(Image.open(BytesIO(response.content)).size, (1200, 630))

    def test_no_card_for_a_verse_with_no_text(self):
        response = self.client.get(reverse('bible-share-card', args=['John', 40]), {'verse': 1})
        self.assertEqual(response.status_code, 404)


class VerseCardCopyrightTests(TestCase):
    """A licence requires its whole copyright line: the card never cuts it."""

    def test_a_long_notice_is_kept_whole(self):
        from PIL import Image, ImageDraw

        from bible import share_card

        notice = ' '.join(['Used by permission of the publisher, all rights reserved.'] * 8)
        draw = ImageDraw.Draw(Image.new('RGB', (share_card.WIDTH, share_card.HEIGHT)))

        _, _, lines = share_card.fit_note(draw, notice)

        self.assertGreater(len(lines), 2)
        self.assertEqual(' '.join(lines), notice)

    def test_a_word_wider_than_the_card_is_broken_not_run_off_the_edge(self):
        from PIL import Image, ImageDraw

        from bible import share_card

        notice = 'Text used by permission. See https://example.org/' + 'licences/' * 30 + ' for terms.'
        draw = ImageDraw.Draw(Image.new('RGB', (share_card.WIDTH, share_card.HEIGHT)))

        font, _, lines = share_card.fit_note(draw, notice)

        width = share_card.WIDTH - 2 * share_card.PAD - 120
        for line in lines:
            self.assertLessEqual(draw.textlength(line, font=font), width)
        self.assertEqual(''.join(lines).replace(' ', ''), notice.replace(' ', ''))
        share_card.render('Jesus wept.', 'John 11:35', 'XYZ', notice)

    def test_the_card_draws_with_a_long_notice(self):
        from bible import share_card

        notice = ' '.join(['Used by permission of the publisher, all rights reserved.'] * 8)
        data = share_card.render('Jesus wept.', 'John 11:35', 'XYZ', notice)

        self.assertTrue(data.startswith(b'\xff\xd8'))


@override_settings(PUBLIC_API_URL='https://api.thefaithtribe.live')
class VerseShareLimitTests(TestCase):

    def setUp(self):
        cache.clear()
        self.web = import_web()

    def test_a_range_is_cut_to_the_translations_own_cap(self):
        """The default's cap, too, when the default stands in for a licensed one."""
        from bible import share_views

        self.web.max_consecutive_verses = 1
        self.web.save()

        payload = share_views._payload(self.web, 'John', 1, 1, 3)

        self.assertEqual(len(payload['verses']), 1)
        self.assertEqual(payload['reference'], 'John 1:1')

    def test_a_licensed_passage_is_rate_limited_per_address(self):
        from unittest import mock

        url = reverse('bible-share-page', args=['John', 1])
        with mock.patch('bible.share_views._licensed', return_value=True), \
                mock.patch('bible.share_views._ShareThrottle.rate', '2/min'):
            codes = [self.client.get(url, {'verse': 1, 't': 'WEB'}).status_code for _ in range(3)]

        self.assertEqual(codes, [200, 200, 429])

    def test_a_self_hosted_passage_is_not_limited(self):
        from unittest import mock

        url = reverse('bible-share-page', args=['John', 1])
        with mock.patch('bible.share_views._ShareThrottle.rate', '2/min'):
            codes = {self.client.get(url, {'verse': 1, 't': 'WEB'}).status_code for _ in range(4)}

        self.assertEqual(codes, {200})


class VerseCardNoticeTooLongTests(TestCase):
    """A notice too long to show whole means no verse card, never a clipped one."""

    NOTICE = ' '.join(['Used by permission of the publisher, all rights reserved.'] * 80)

    def test_the_card_is_not_drawn(self):
        from bible import share_card

        with self.assertRaises(share_card.NoticeTooLong):
            share_card.render('Jesus wept.', 'John 11:35', 'XYZ', self.NOTICE)

    def test_every_notice_that_is_drawn_lies_inside_the_image(self):
        """The longest notice the card accepts still starts below the verse and ends above the edge."""
        from PIL import Image, ImageDraw

        from bible import share_card

        draw = ImageDraw.Draw(Image.new('RGB', (share_card.WIDTH, share_card.HEIGHT)))
        words = 'Used by permission of the publisher, all rights reserved.'
        for repeat in range(1, 81):
            notice = ' '.join([words] * repeat)
            try:
                share_card.render('Jesus wept.', 'John 11:35', 'XYZ', notice)
            except share_card.NoticeTooLong:
                break
            _, step, lines = share_card.fit_note(draw, notice)
            bottom = share_card.HEIGHT - share_card.PAD + 8 - len(lines) * step
            self.assertLessEqual(bottom + 4 + len(lines) * step, share_card.HEIGHT)
            self.assertGreaterEqual(bottom - 64 - (share_card.PAD + 74), share_card.MIN_VERSE_BOX)
        else:
            self.fail('No notice was ever too long')

    @override_settings(FRONTEND_URL='https://www.thefaithtribe.live')
    def test_the_card_address_sends_preview_fetchers_to_the_site_card(self):
        from unittest import mock

        from bible import share_card

        cache.clear()
        import_web()
        with mock.patch('bible.share_views.share_card.render',
                        side_effect=share_card.NoticeTooLong('long')):
            response = self.client.get(
                reverse('bible-share-card', args=['John', 1]), {'verse': 1, 't': 'WEB'})

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], 'https://www.thefaithtribe.live/og-image.jpg?v=2')
