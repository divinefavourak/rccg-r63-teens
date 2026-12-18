"""The "I'm coming" card a teen shares once they have registered (coming_card.py)."""
import base64
import io
import shutil
import tempfile
from datetime import datetime, timezone as dt_timezone

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.cache import cache
from django.test import override_settings
from PIL import Image
from rest_framework.test import APITestCase

from events import coming_card
from events.models import EventRegistration
from events.test_registration_counters import make_event, make_registration
from profiles.models import TeenProfile

User = get_user_model()

_LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}


def photo(colour=(200, 30, 30), size=(800, 600), fmt='JPEG', name='me.jpg'):
    out = io.BytesIO()
    Image.new('RGB', size, colour).save(out, fmt)
    return SimpleUploadedFile(name, out.getvalue(), content_type=f'image/{fmt.lower()}')


def decode(data_url):
    prefix = 'data:image/jpeg;base64,'
    assert data_url.startswith(prefix)
    return Image.open(io.BytesIO(base64.b64decode(data_url[len(prefix):])))


@override_settings(
    CACHES=_LOCMEM,
    PUBLIC_API_URL='https://api.example.com',
    EVENT_LINK_BASE='https://www.example.com/e',
)
class ComingCardTests(APITestCase):

    def setUp(self):
        cache.clear()
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        storage = self.settings(
            MEDIA_ROOT=self.media,
            STORAGES={
                **settings.STORAGES,
                'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
            },
        )
        storage.enable()
        self.addCleanup(storage.disable)

        self.event = make_event(title='Teens Camp 2026', slug='teens-camp')
        self.ada = User.objects.create_user(username='ada', email='ada@example.com', password='x')
        self.registration = make_registration(self.event, user=self.ada)
        self.client.force_authenticate(user=self.ada)

    def url(self, registration=None):
        return f'/api/v1/events/registrations/{(registration or self.registration).pk}/coming-card/'

    def test_a_card_comes_back_as_a_picture_with_words_and_the_link(self):
        response = self.client.post(self.url(), {'photo_source': 'none'}, format='json')

        self.assertEqual(response.status_code, 200, response.data)
        card = decode(response.data['image'])
        # Full screen for a status or a story, unless a post is asked for.
        self.assertEqual(card.size, (1080, 1920))
        self.assertEqual(response.data['share_url'], 'https://www.example.com/e/teens-camp')
        self.assertIn('Teens Camp 2026', response.data['share_text'])
        self.assertIn('https://www.example.com/e/teens-camp', response.data['share_text'])
        # The badge, by default, with the words on it.
        self.assertTrue(response.data['share_text'].startswith('I’ll be attending Teens Camp'))
        self.assertTrue(response.data['filename'].endswith('.jpg'))
        self.assertFalse(response.data['used_photo'])

    def test_a_post_is_four_by_five(self):
        response = self.client.post(
            self.url(), {'shape': 'post', 'photo_source': 'upload', 'photo': photo((10, 20, 230)),
                         'design': 'classic'},
            format='multipart')

        self.assertEqual(response.status_code, 200, response.data)
        card = decode(response.data['image']).convert('RGB')
        self.assertEqual(card.size, (1080, 1350))
        centre = card.getpixel(coming_card.LAYOUTS['post'].photo_centre)
        self.assertTrue(all(abs(a - b) < 20 for a, b in zip(centre, (10, 20, 230))), centre)
        self.assertIn('-post-', response.data['filename'])

    def test_the_other_phrase_and_a_colour(self):
        response = self.client.post(
            self.url(), {'phrase': 'there', 'theme': 'pink', 'photo_source': 'none',
                         'design': 'classic'}, format='json')

        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data['share_text'].startswith('I’ll be at Teens Camp 2026!'))
        # The background is the colour asked for (a corner, clear of the rings).
        corner = decode(response.data['image']).convert('RGB').getpixel((coming_card.WIDTH - 5, HEIGHT_NEAR_BOTTOM))
        self.assertTrue(all(abs(a - b) < 12 for a, b in zip(corner, coming_card.THEMES['pink'])))

    def test_the_poster_frames_the_photo_and_carries_the_event(self):
        from events import coming_poster
        self.event.theme = 'Transfiguration'
        self.event.save()
        response = self.client.post(
            self.url(), {'photo_source': 'upload', 'photo': photo((10, 20, 230)),
                         'design': 'poster'},
            format='multipart')
        self.assertEqual(response.status_code, 200, response.data)
        card = decode(response.data['image']).convert('RGB')
        self.assertEqual(card.size, (1080, 1920))
        layout = coming_poster.LAYOUTS['story']
        middle = card.getpixel((540, layout.frame_y + layout.frame // 2))
        self.assertTrue(all(abs(a - b) < 20 for a, b in zip(middle, (10, 20, 230))), middle)
        # The frame's dark edge, just outside the photo.
        edge = card.getpixel((540, layout.frame_y - 8))
        self.assertTrue(all(a < 80 for a in edge), edge)

    def test_the_poster_bar_says_when(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from events import coming_poster
        lagos = ZoneInfo('Africa/Lagos')
        self.event.start_datetime = datetime(2026, 12, 21, 16, 30, tzinfo=lagos)
        self.event.end_datetime = datetime(2026, 12, 23, 13, 0, tzinfo=lagos)
        self.assertEqual(coming_poster.date_lines(self.event), ['21st – 23rd', 'Dec. 2026'])
        self.assertEqual(coming_poster.time_lines(self.event), ['From', '4:30pm'])
        self.event.end_datetime = datetime(2027, 1, 2, 13, 0, tzinfo=lagos)
        self.assertEqual(coming_poster.date_lines(self.event),
                         ['21st Dec 2026 –', '2nd Jan 2027'])
        self.event.end_datetime = datetime(2026, 12, 21, 20, 0, tzinfo=lagos)
        self.assertEqual(coming_poster.date_lines(self.event), ['21st Dec.', '2026'])
        self.assertEqual(coming_poster.time_lines(self.event), ['4:30pm', 'prompt'])

    def test_a_long_title_fits_its_corner(self):
        from events import coming_poster
        for title in ('Regional Teenagers Annual Convention and Leadership Conference',
                      "WWWWWWWW CAMP CONVENTION '27", 'Supercalifragilisticexpialidocious'):
            for line, font in coming_poster._wrap_upper(title.upper(), 310, 40):
                self.assertLessEqual(font.getlength(line), 310, (title, line))

    def test_the_year_is_the_events_own(self):
        from datetime import datetime, timezone as tz
        from events import coming_poster
        # 00:30 on New Year's Day in Lagos is still the old year in UTC.
        self.event.start_datetime = datetime(2026, 12, 31, 23, 30, tzinfo=tz.utc)
        start, _ = coming_poster._local(self.event)
        self.assertEqual(start.year, 2027)

    def test_every_phrase_and_colour_draws_a_poster(self):
        for phrase in coming_card.PHRASES:
            for theme in coming_card.THEMES:
                response = self.client.post(
                    self.url(), {'phrase': phrase, 'theme': theme, 'shape': 'post',
                                 'photo_source': 'none', 'design': 'poster'}, format='json')
                self.assertEqual(response.status_code, 200, (phrase, theme, response.data))

    def test_the_badge_is_the_default_and_carries_the_photo(self):
        from events import coming_badge
        response = self.client.post(
            self.url(), {'photo_source': 'upload', 'photo': photo((10, 20, 230))},
            format='multipart')
        self.assertEqual(response.status_code, 200, response.data)
        card = decode(response.data['image']).convert('RGB')
        self.assertEqual(card.size, (1080, 1920))
        layout = coming_badge.LAYOUTS['story']
        # The middle of the photo on the badge.
        w = layout.badge_w
        inside = (56 + 6 + w // 2, layout.badge_y + 70 + int(w * 1.39 * 0.33))
        colour = card.getpixel(inside)
        self.assertTrue(all(abs(a - b) < 20 for a, b in zip(colour, (10, 20, 230))), colour)
        # Crimson around it, by default.
        corner = card.getpixel((1060, 1900))
        self.assertGreater(corner[0], corner[1] + 30, corner)

    def test_every_phrase_colour_and_shape_draws_a_badge(self):
        self.event.theme = 'Arise and Shine'
        self.event.title = 'Regional Teenagers Annual Convention and Leadership Conference 2026'
        self.event.save()
        # Drawn directly: through the API this many would be throttled.
        for phrase in coming_card.PHRASES:
            for theme in coming_card.THEMES:
                for shape in coming_card.LAYOUTS:
                    jpeg = coming_card.render(self.registration, phrase=phrase, theme=theme,
                                              shape=shape, design='badge', link='https://x.ng/e/a')
                    self.assertTrue(jpeg.startswith(b'\xff\xd8'), (phrase, theme, shape))

    def test_a_long_badge_keeps_the_date_and_link_on_the_card(self):
        from events import coming_badge
        self.event.theme = 'Arise and Shine, for Your Light Has Come and the Glory of the Lord'
        self.event.title = 'Teens Camp 2026'
        self.event.save()
        for shape in ('post', 'story'):
            for phrase in coming_badge.WORDS:
                image = coming_badge.render(self.registration, phrase=phrase, theme='red',
                                            shape=shape, photo=None, link='https://x.ng/e/a')
                at = image.info['badge_layout']
                height = coming_badge.LAYOUTS[shape].height
                self.assertLess(at['text_end'] + 80, at['date_y'], (shape, phrase, at))
                self.assertLess(at['bottom'], at['foot_y'] - 20, (shape, phrase, at))
                self.assertLessEqual(at['foot_y'], height - 24, (shape, phrase, at))

    def test_a_long_venue_keeps_the_start_time(self):
        from unittest import mock
        from events import coming_badge
        self.event.venue = ('The Redeemed Christian Church of God, Redemption Camp '
                            'Auditorium, Kilometre 46 Lagos-Ibadan Expressway')
        self.event.city = 'Lagos'
        self.event.save()
        drawn = []
        real = coming_badge.ImageDraw.ImageDraw.text

        def spy(draw, xy, text, *args, **kwargs):
            drawn.append(text)
            return real(draw, xy, text, *args, **kwargs)
        with mock.patch.object(coming_badge.ImageDraw.ImageDraw, 'text', spy):
            coming_badge.render(self.registration, phrase='coming', theme='red', shape='post',
                                photo=None, link='')
        from events.coming_poster import time_lines, venue_text
        when = ' '.join(time_lines(self.event))
        self.assertTrue(when)
        line = next(t for t in drawn if t.startswith(venue_text(self.event)[:12]))
        self.assertTrue(line.endswith(f' · {when}'), line)
        self.assertIn('…', line)

    def test_the_badge_has_their_full_name_and_tribe_in_its_colour(self):
        from unittest import mock

        from events import coming_badge, tribes
        tribe = tribes.create(self.event, 'ỌṄỤ', '#1565C0')
        self.registration.tribe = tribe
        self.registration.attendee_name = 'Adaeze Okafor-Bello'
        self.assertEqual(coming_badge.role_line(self.registration), ('ỌṄỤ', (0x15, 0x65, 0xC0)))
        drawn = []
        real = coming_badge.ImageDraw.ImageDraw.text

        def spy(draw, xy, text, *args, **kwargs):
            drawn.append((text, kwargs.get('fill')))
            return real(draw, xy, text, *args, **kwargs)
        with mock.patch.object(coming_badge.ImageDraw.ImageDraw, 'text', spy):
            coming_badge.render(self.registration, phrase='attending', theme='red',
                                shape='story', photo=None, link='')
        self.assertIn(('ỌṄỤ', (0x15, 0x65, 0xC0)), drawn)
        # The whole name, on one line or, when long, on two: never cut short.
        texts = [text for text, _ in drawn]
        self.assertTrue('Adaeze Okafor-Bello' in texts
                        or ('Adaeze' in texts and 'Okafor-Bello' in texts), texts)

    def test_the_tribe_stays_on_the_badge_under_a_two_line_name(self):
        from unittest import mock

        from events import coming_badge, tribes
        self.registration.tribe = tribes.create(self.event, 'ỌṄỤ', '#1565C0')
        self.registration.attendee_name = 'Adaeze Okafor-Bello'
        real_text, real_badge = coming_badge.ImageDraw.ImageDraw.text, coming_badge._badge
        for shape in ('post', 'story'):
            drawn, badge = [], {}

            def spy(draw, xy, text, *args, **kwargs):
                drawn.append((xy, text, kwargs.get('font')))
                return real_text(draw, xy, text, *args, **kwargs)

            def keep(*args, **kwargs):
                badge['box'] = real_badge(*args, **kwargs)
                return badge['box']
            with mock.patch.object(coming_badge.ImageDraw.ImageDraw, 'text', spy), \
                    mock.patch.object(coming_badge, '_badge', keep):
                coming_badge.render(self.registration, phrase='attending', theme='red',
                                    shape=shape, photo=None, link='')
            (x, y), _, font = next(item for item in drawn if item[1] == 'ỌṄỤ')
            _, by, _, bh = badge['box']
            self.assertLessEqual(y + font.getbbox('ỌṄỤ', anchor='lt')[3], by + bh, shape)

    def test_a_light_tribe_colour_is_darkened_to_read_on_the_badge(self):
        from events import coming_badge, tribes
        self.registration.tribe = tribes.create(self.event, 'MURNA', '#FFEB3B')
        _, colour = coming_badge.role_line(self.registration)
        self.assertLess(sum(colour), sum((0xFF, 0xEB, 0x3B)))

    def test_no_tribe_no_line_under_the_name(self):
        from events import coming_badge
        self.registration.attendee_parish = 'Rehoboth Parish'
        self.assertEqual(coming_badge.role_line(self.registration), ('', None))

    def test_the_badge_uses_open_fonts_unless_licensed_ones_are_there(self):
        from events import coming_badge
        self.assertEqual(coming_badge._SCRIPT.name, 'sacramento.woff2')
        self.assertEqual(coming_badge._BOLD.name, 'montserrat-var.woff2')
        for licence in ('OFL-sacramento.txt', 'OFL-montserrat.txt'):
            self.assertTrue((coming_badge._ASSETS / licence).exists(), licence)
        # The three seals along the top.
        for logo in (coming_badge._RCCG, coming_badge._LOGO, coming_badge._DTCE):
            self.assertTrue(logo.exists(), logo)

    def test_an_uploaded_photo_is_used_and_not_kept(self):
        response = self.client.post(
            self.url(), {'photo_source': 'upload', 'design': 'classic', 'photo': photo((10, 20, 230))}, format='multipart')

        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data['used_photo'])
        # The middle of the photo circle is the uploaded colour.
        centre = decode(response.data['image']).convert('RGB').getpixel(STORY.photo_centre)
        self.assertTrue(all(abs(a - b) < 20 for a, b in zip(centre, (10, 20, 230))), centre)
        # Nothing was written to storage.
        stored = [p for p in __import__('pathlib').Path(self.media).rglob('*') if p.is_file()]
        self.assertEqual(stored, [])

    def test_the_profile_photo_is_used_when_there_is_one(self):
        TeenProfile.objects.create(
            user=self.ada, gender='female', avatar=photo((240, 240, 0), name='ada.png', fmt='PNG'))

        response = self.client.post(self.url(), {'photo_source': 'profile', 'design': 'classic'}, format='json')

        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data['used_photo'])
        centre = decode(response.data['image']).convert('RGB').getpixel(STORY.photo_centre)
        self.assertTrue(all(abs(a - b) < 20 for a, b in zip(centre, (240, 240, 0))), centre)

    def test_without_a_profile_photo_the_card_shows_an_initial(self):
        response = self.client.post(self.url(), {}, format='json')

        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(response.data['used_photo'])

    def test_an_upload_must_be_a_picture(self):
        junk = SimpleUploadedFile('me.jpg', b'not a picture', content_type='image/jpeg')
        response = self.client.post(
            self.url(), {'photo_source': 'upload', 'photo': junk}, format='multipart')

        self.assertEqual(response.status_code, 400)
        self.assertIn('photo', response.data)

    def test_upload_without_a_photo_is_refused(self):
        response = self.client.post(self.url(), {'photo_source': 'upload'}, format='multipart')
        self.assertEqual(response.status_code, 400)
        self.assertIn('photo', response.data)

    def test_unknown_choices_are_refused(self):
        response = self.client.post(
            self.url(), {'phrase': 'maybe', 'theme': 'plaid', 'shape': 'banner', 'photo_source': 'x'},
            format='json')

        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.data), {'phrase', 'theme', 'shape', 'photo_source'})

    def test_a_body_that_is_not_an_object_is_refused(self):
        self.assertEqual(self.client.post(self.url(), [], format='json').status_code, 400)

    def test_a_list_where_a_word_belongs_is_refused(self):
        response = self.client.post(
            self.url(), {'phrase': ['coming'], 'theme': ['green']}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.data), {'phrase', 'theme'})

    def test_a_profile_photo_too_large_to_decode_is_skipped(self):
        # A flat PNG: a few KB on disk, 60 million pixels once decoded.
        TeenProfile.objects.create(
            user=self.ada, gender='female',
            avatar=photo((240, 240, 0), size=(10000, 6000), name='huge.png', fmt='PNG'))

        response = self.client.post(self.url(), {'photo_source': 'profile'}, format='json')

        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(response.data['used_photo'])

    def test_a_registration_made_for_my_email_is_mine_too(self):
        leader = User.objects.create_user(username='leader', email='l@example.com', password='x')
        filed = make_registration(make_event(slug='retreat'), user=leader)

        response = self.client.post(self.url(filed), {'photo_source': 'none'}, format='json')
        self.assertEqual(response.status_code, 200, response.data)

    def test_someone_elses_registration_is_not_found_even_for_an_admin(self):
        admin = User.objects.create_superuser(
            username='admin', email='admin@example.com', password='x')
        self.client.force_authenticate(user=admin)

        response = self.client.post(self.url(), {'photo_source': 'none'}, format='json')
        self.assertEqual(response.status_code, 404)

    def test_a_cancelled_registration_makes_no_card(self):
        self.registration.status = EventRegistration.Status.CANCELLED
        self.registration.save(update_fields=['status'])

        response = self.client.post(self.url(), {'photo_source': 'none'}, format='json')
        self.assertEqual(response.status_code, 400)

    def test_a_login_is_needed(self):
        self.client.force_authenticate(user=None)
        response = self.client.post(self.url(), {}, format='json')
        self.assertEqual(response.status_code, 401)


STORY = coming_card.LAYOUTS['story']
HEIGHT_NEAR_BOTTOM = STORY.height - 5


class WordsTests(APITestCase):

    def test_one_day_shows_the_time(self):
        event = make_event(
            start_datetime=datetime(2026, 12, 19, 9, 0, tzinfo=dt_timezone.utc),
            end_datetime=datetime(2026, 12, 19, 15, 0, tzinfo=dt_timezone.utc),
            timezone_name='Africa/Lagos',
        )
        self.assertEqual(coming_card.when_label(event), 'Sat 19 Dec · 10:00 AM')

    def test_several_days_show_the_span(self):
        event = make_event(
            start_datetime=datetime(2026, 12, 18, 15, 0, tzinfo=dt_timezone.utc),
            end_datetime=datetime(2026, 12, 20, 12, 0, tzinfo=dt_timezone.utc),
            timezone_name='Africa/Lagos',
        )
        self.assertEqual(coming_card.when_label(event), 'Fri 18 – Sun 20 Dec')

    def test_emoji_are_left_out_of_the_picture(self):
        self.assertEqual(coming_card._clean('Teens Camp 🔥🔥 2026'), 'Teens Camp 2026')

    def test_a_long_title_is_cut_to_two_lines(self):
        font = coming_card._font(44, 800)
        lines = coming_card._wrap('word ' * 60, font, 500, 2)
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[-1].endswith('…'))
        self.assertTrue(all(font.getlength(line) <= 500 for line in lines))
