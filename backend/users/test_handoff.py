"""
The website hands a signed-in teen to the web app with a one-time code that
the web app exchanges like a Google sign-in.
"""
from django.test import override_settings
from rest_framework.test import APITestCase

from .models import User

LOCAL_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}


@override_settings(CACHES=LOCAL_CACHE)
class HandoffTests(APITestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.user = User.objects.create_user(username='teen', email='teen@example.com', password='x-pass-12345')

    def code(self):
        self.client.force_authenticate(self.user)
        response = self.client.post('/api/v1/auth/handoff/')
        self.client.force_authenticate(None)
        self.assertEqual(200, response.status_code)
        return response.json()['code']

    def exchange(self, code):
        return self.client.post('/api/v1/auth/google/exchange/', {'code': code}, format='json')

    def test_needs_a_signed_in_request(self):
        response = self.client.post('/api/v1/auth/handoff/')
        self.assertIn(response.status_code, (401, 403))

    def test_the_code_signs_the_same_person_in(self):
        response = self.exchange(self.code())
        self.assertEqual(200, response.status_code)
        body = response.json()
        self.assertTrue(body.get('access') or body.get('token') or body.get('tokens'))
        self.assertEqual(self.user.username, (body.get('user') or {}).get('username'))

    def test_the_code_works_once(self):
        code = self.code()
        self.assertEqual(200, self.exchange(code).status_code)
        self.assertEqual(400, self.exchange(code).status_code)

    def test_the_code_does_not_verify_the_email(self):
        self.user.is_verified = False
        self.user.save(update_fields=['is_verified'])
        self.assertEqual(200, self.exchange(self.code()).status_code)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_verified)
