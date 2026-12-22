from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

AD_SCRIPT = 'pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-123'


@override_settings(ADSENSE_CLIENT='ca-pub-123',
                   READ_ONLY_FLAG='/nonexistent/read-only-flag')
class AdsTest(TestCase):

    def test_ads_shown_to_visitors(self):
        response = self.client.get('/privacy_policy')
        self.assertContains(response, AD_SCRIPT)
        self.assertNotContains(response, 'http://pagead2')

    def test_ads_on_landing_page(self):
        from django.utils import timezone
        from site_stats.models import StatDB
        StatDB.objects.create(dt=timezone.now())
        self.assertContains(self.client.get(reverse('landingpage')), AD_SCRIPT)

    def test_no_ads_when_logged_in(self):
        user = User.objects.create_user('pilot', 'pilot@example.com', 'pw')
        self.client.force_login(user)
        self.assertNotContains(self.client.get('/privacy_policy'), 'googlesyndication')

    def test_no_ads_on_error_pages(self):
        response = self.client.get('/no/such/page/here/')
        self.assertEqual(response.status_code, 404)
        self.assertNotContains(response, 'googlesyndication', status_code=404)

    @override_settings(ADSENSE_CLIENT='')
    def test_ads_off_when_setting_empty(self):
        self.assertNotContains(self.client.get('/privacy_policy'), 'googlesyndication')
        self.assertEqual(self.client.get('/ads.txt').status_code, 404)

    def test_ads_txt(self):
        response = self.client.get('/ads.txt')
        self.assertEqual(response['Content-Type'], 'text/plain')
        self.assertEqual(response.content.decode(),
                         'google.com, pub-123, DIRECT, f08c47fec0942fa0\n')


@override_settings(READ_ONLY_FLAG='/nonexistent/read-only-flag')
class LoadShedTest(TestCase):

    def setUp(self):
        from main import load_shed
        self.slots = load_shed._slots

    def hold_slot(self):
        self.assertTrue(self.slots.acquire(timeout=1))
        self.addCleanup(self.slots.release)

    def test_busy_heavy_page_gets_503_for_visitors(self):
        self.hold_slot()
        with override_settings(HEAVY_WAIT_SECONDS=0):
            response = self.client.get('/planes/tailnumber/N12345')
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response['Retry-After'], '120')

    def test_light_pages_never_limited(self):
        self.hold_slot()
        with override_settings(HEAVY_WAIT_SECONDS=0):
            self.assertNotEqual(self.client.get('/ads.txt').status_code, 503)
            self.assertNotEqual(self.client.get('/privacy_policy').status_code, 503)

    def test_logged_in_users_never_limited(self):
        user = User.objects.create_user('pilot', 'pilot@example.com', 'pw')
        self.client.force_login(user)
        self.hold_slot()
        with override_settings(HEAVY_WAIT_SECONDS=0):
            self.assertNotEqual(self.client.get('/planes/tailnumber/N12345').status_code, 503)

    def test_slot_released_after_request(self):
        self.client.get('/planes/tailnumber/N12345')
        self.assertTrue(self.slots.acquire(timeout=0))
        self.slots.release()
