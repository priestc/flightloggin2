import base64
import io
import json
import time
import urllib.parse
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from . import google_login

CLIENT_ID = 'test-client.apps.googleusercontent.com'


def fake_token_response(claims):
    def b64(d):
        return base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b'=').decode()
    id_token = '%s.%s.sig' % (b64({'alg': 'RS256'}), b64(claims))
    resp = io.BytesIO(json.dumps({'id_token': id_token}).encode())
    resp.__enter__ = lambda self=resp: self
    resp.__exit__ = lambda *a: None
    return mock.MagicMock(__enter__=lambda s: resp, __exit__=lambda *a: None)


@override_settings(GOOGLE_OAUTH_CLIENT_ID=CLIENT_ID,
                   GOOGLE_OAUTH_CLIENT_SECRET='secret',
                   DEMO_USER_ID=-1,
                   READ_ONLY_FLAG='/nonexistent/read-only-flag')
class GoogleLoginTest(TestCase):

    def start(self):
        """Begin the flow; returns (state, nonce) Google would echo back."""
        resp = self.client.get(reverse('google_login'))
        self.assertEqual(resp.status_code, 302)
        query = urllib.parse.parse_qs(urllib.parse.urlparse(resp['Location']).query)
        self.assertEqual(query['client_id'], [CLIENT_ID])
        self.assertEqual(query['code_challenge_method'], ['S256'])
        return query['state'][0], query['nonce'][0]

    def claims(self, expected_nonce, **overrides):
        c = {'iss': 'https://accounts.google.com', 'aud': CLIENT_ID,
             'exp': time.time() + 300, 'nonce': expected_nonce,
             'email': 'Pilot@Example.com', 'email_verified': True}
        c.update(overrides)
        return c

    def callback(self, state, claims):
        with mock.patch('urllib.request.urlopen', return_value=fake_token_response(claims)) as m:
            resp = self.client.get(reverse('google_login_callback'),
                                   {'state': state, 'code': 'abc'})
        return resp, m

    def logged_in_as(self):
        uid = self.client.session.get('_auth_user_id')
        return User.objects.get(pk=uid).username if uid else None

    def test_matches_account_by_email(self):
        User.objects.create_user('pilot', 'pilot@example.com', 'pw')
        state, nonce = self.start()
        resp, urlopen = self.callback(state, self.claims(nonce))
        self.assertEqual(self.logged_in_as(), 'pilot')
        self.assertEqual(resp['Location'], reverse('logbook', args=['pilot']))
        sent = urllib.parse.parse_qs(urlopen.call_args[0][0].data.decode())
        self.assertIn('code_verifier', sent)

    def test_no_account_for_email(self):
        User.objects.create_user('pilot', 'someone-else@example.com', 'pw')
        state, nonce = self.start()
        resp, _ = self.callback(state, self.claims(nonce))
        self.assertIsNone(self.logged_in_as())
        self.assertEqual(resp['Location'], reverse('landingpage'))

    def test_unverified_email_is_refused(self):
        User.objects.create_user('pilot', 'pilot@example.com', 'pw')
        state, nonce = self.start()
        self.callback(state, self.claims(nonce, email_verified=False))
        self.assertIsNone(self.logged_in_as())

    def test_bad_claims_are_refused(self):
        User.objects.create_user('pilot', 'pilot@example.com', 'pw')
        for bad in ({'aud': 'someone-else'}, {'iss': 'https://evil.example'},
                    {'exp': time.time() - 10}, {'nonce': 'wrong'}):
            state, nonce = self.start()
            self.callback(state, self.claims(nonce, **bad))
            self.assertIsNone(self.logged_in_as(), bad)

    def test_wrong_state_is_refused(self):
        User.objects.create_user('pilot', 'pilot@example.com', 'pw')
        _, nonce = self.start()
        resp, urlopen = self.callback('forged', self.claims(nonce))
        self.assertIsNone(self.logged_in_as())
        urlopen.assert_not_called()

    def test_state_cannot_be_replayed(self):
        User.objects.create_user('pilot', 'pilot@example.com', 'pw')
        state, nonce = self.start()
        self.callback(state, self.claims(nonce))
        self.client.logout()
        self.callback(state, self.claims(nonce))
        self.assertIsNone(self.logged_in_as())

    def test_inactive_account_is_skipped(self):
        User.objects.create_user('pilot', 'pilot@example.com', 'pw', is_active=False)
        state, nonce = self.start()
        self.callback(state, self.claims(nonce))
        self.assertIsNone(self.logged_in_as())

    def test_several_accounts_lets_user_choose(self):
        User.objects.create_user('old', 'pilot@example.com', 'pw')
        User.objects.create_user('new', 'PILOT@example.com', 'pw')
        User.objects.create_user('stranger', 'other@example.com', 'pw')
        state, nonce = self.start()
        resp, _ = self.callback(state, self.claims(nonce))
        self.assertEqual(resp['Location'], reverse('google_login_choose'))
        self.assertIsNone(self.logged_in_as())

        page = self.client.get(reverse('google_login_choose'))
        self.assertContains(page, 'old')
        self.assertContains(page, 'new')
        self.assertNotContains(page, 'stranger')

        # an account outside the choices can't be picked
        stranger = User.objects.get(username='stranger')
        self.client.post(reverse('google_login_choose'), {'user_id': stranger.pk})
        self.assertIsNone(self.logged_in_as())

        new = User.objects.get(username='new')
        resp = self.client.post(reverse('google_login_choose'), {'user_id': new.pk})
        self.assertEqual(self.logged_in_as(), 'new')
        self.assertNotIn(google_login.CHOICES_KEY, self.client.session)

    def test_choose_page_without_google_login(self):
        resp = self.client.get(reverse('google_login_choose'))
        self.assertEqual(resp['Location'], reverse('landingpage'))

    @override_settings(GOOGLE_OAUTH_CLIENT_ID='', GOOGLE_OAUTH_CLIENT_SECRET='')
    def test_disabled_without_credentials(self):
        resp = self.client.get(reverse('google_login'))
        self.assertEqual(resp['Location'], reverse('landingpage'))


@override_settings(DEMO_USER_ID=-1,
                   READ_ONLY_FLAG='/nonexistent/read-only-flag',
                   EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class LoginLinkTest(TestCase):

    def setUp(self):
        from django.core.cache import cache
        cache.clear()   # throttle counts

    def request_link(self, data):
        from django.core import mail
        mail.outbox.clear()
        resp = self.client.post(reverse('email_login_link'), {'data': data})
        self.assertEqual(resp['Location'], reverse('landingpage'))
        return mail.outbox

    def links_in(self, message):
        import re
        return re.findall(r'https?://\S+/login/link/\S+/', message.body)

    def logged_in_as(self):
        uid = self.client.session.get('_auth_user_id')
        return User.objects.get(pk=uid).username if uid else None

    def test_link_logs_in_once(self):
        User.objects.create_user('pilot', 'pilot@example.com', 'pw')
        outbox = self.request_link('Pilot@Example.com')
        self.assertEqual(len(outbox), 1)
        self.assertEqual(outbox[0].to, ['pilot@example.com'])
        url = self.links_in(outbox[0])[0]

        # opening the link doesn't log in (mail scanners fetch links)
        page = self.client.get(url)
        self.assertContains(page, 'Log in as pilot')
        self.assertIsNone(self.logged_in_as())

        resp = self.client.post(url)
        self.assertEqual(resp['Location'], reverse('logbook', args=['pilot']))
        self.assertEqual(self.logged_in_as(), 'pilot')

        # used up
        self.client.logout()
        self.client.post(url)
        self.assertIsNone(self.logged_in_as())
        self.assertContains(self.client.get(url), "doesn't work")

    def test_by_username_uses_backup_email(self):
        from profile.models import Profile
        user = User.objects.create_user('pilot', '', 'pw')
        Profile.objects.filter(user=user).update(backup_email='backup@example.com') \
            or Profile.objects.create(user=user, backup_email='backup@example.com')
        outbox = self.request_link('pilot')
        self.assertEqual(outbox[0].to, ['backup@example.com'])

    def test_unknown_address_sends_nothing(self):
        self.assertEqual(self.request_link('nobody@example.com'), [])

    def test_shared_address_gets_one_email_with_each_account(self):
        User.objects.create_user('one', 'pilot@example.com', 'pw')
        User.objects.create_user('two', 'PILOT@example.com', 'pw')
        outbox = self.request_link('pilot@example.com')
        self.assertEqual(len(outbox), 1)
        self.assertEqual(len(self.links_in(outbox[0])), 2)

    def test_expired_link(self):
        from landingpage import login_link  # the copy the URLconf uses
        User.objects.create_user('pilot', 'pilot@example.com', 'pw')
        url = self.links_in(self.request_link('pilot@example.com')[0])[0]
        later = login_link.token_generator._now() + __import__('datetime').timedelta(minutes=31)
        with mock.patch.object(login_link.token_generator, '_now', return_value=later):
            self.client.post(url)
        self.assertIsNone(self.logged_in_as())

    def test_reset_token_is_not_a_login_link(self):
        from django.contrib.auth.tokens import default_token_generator
        from django.utils.encoding import force_bytes
        from django.utils.http import urlsafe_base64_encode
        user = User.objects.create_user('pilot', 'pilot@example.com', 'pw')
        url = reverse('login_link', kwargs={
            'uidb64': urlsafe_base64_encode(force_bytes(user.pk)),
            'token': default_token_generator.make_token(user)})
        self.client.post(url)
        self.assertIsNone(self.logged_in_as())

    def test_inactive_account(self):
        User.objects.create_user('pilot', 'pilot@example.com', 'pw', is_active=False)
        self.assertEqual(self.request_link('pilot@example.com'), [])

    def test_rate_limited(self):
        User.objects.create_user('pilot', 'pilot@example.com', 'pw')
        sent = sum(len(self.request_link('pilot@example.com')) for _ in range(5))
        self.assertEqual(sent, 3)
