import os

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


@override_settings(READ_ONLY_FLAG='/nonexistent/read-only-flag',
                   HEAVY_HUMAN_WAIT_SECONDS=0)
class LoadShedTest(TestCase):
    HEAVY = '/planes/tailnumber/N12345'
    BOT = 'Mozilla/5.0 (compatible; ClaudeBot/1.0; +claudebot@anthropic.com)'

    def setUp(self):
        import tempfile
        from main import load_shed
        self.ls = load_shed
        tmp = tempfile.NamedTemporaryFile(suffix='.json', delete=False)
        tmp.close()
        self.addCleanup(os.unlink, tmp.name)
        overrides = override_settings(HEAVY_STATE_FILE=tmp.name, HEAVY_START=2)
        overrides.enable()
        self.addCleanup(overrides.disable)

    def fill(self, n, crawler=False):
        for _ in range(n):
            self.assertTrue(self.ls.try_acquire(crawler))

    def state(self):
        with self.ls.shared_state() as state:
            return dict(state)

    def test_busy_heavy_page_gets_503_for_visitors(self):
        self.fill(2)
        response = self.client.get(self.HEAVY)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response['Retry-After'], '120')

    def test_crawlers_get_only_their_share(self):
        self.fill(1, crawler=True)        # half of 2
        self.assertEqual(self.client.get(self.HEAVY, HTTP_USER_AGENT=self.BOT).status_code, 503)
        self.assertNotEqual(self.client.get(self.HEAVY).status_code, 503)

    def test_deliberate_503_not_logged_as_error(self):
        self.fill(2)
        with self.assertNoLogs('django.request', level='ERROR'):
            self.assertEqual(self.client.get(self.HEAVY).status_code, 503)

    def test_light_pages_never_limited(self):
        self.fill(2)
        self.assertNotEqual(self.client.get('/ads.txt').status_code, 503)
        self.assertNotEqual(self.client.get('/privacy_policy').status_code, 503)

    def test_logged_in_users_never_limited(self):
        user = User.objects.create_user('pilot', 'pilot@example.com', 'pw')
        self.client.force_login(user)
        self.fill(2)
        self.assertNotEqual(self.client.get(self.HEAVY).status_code, 503)

    def test_slot_released_after_request(self):
        self.client.get(self.HEAVY)
        self.assertEqual(self.state()['slots'], {})

    def test_slot_of_dead_process_reclaimed(self):
        with self.ls.shared_state() as state:
            state['slots']['x'] = [2 ** 22 + 12345, __import__('time').time(), False]
            state['slots']['y'] = [os.getpid(), 0, False]     # far too old
        self.assertTrue(self.ls.try_acquire(False))
        self.assertEqual(len(self.state()['slots']), 1)

    def test_limit_grows_while_fast_and_busy(self):
        for _ in range(40):
            token = self.ls.try_acquire(False)
            self.fill(int(self.state()['limit']) - 1)   # reach the limit
            self.ls.release(token, 0.2)
            with self.ls.shared_state() as state:
                state['slots'] = {}
        self.assertEqual(self.state()['limit'], 3)      # HEAVY_MAX

    def test_limit_stays_when_fast_but_idle(self):
        for _ in range(20):
            self.ls.release(self.ls.try_acquire(False), 0.2)
        self.assertEqual(self.state()['limit'], 2)

    def test_limit_cut_when_slow_but_not_below_min(self):
        for _ in range(10):
            self.ls.release(self.ls.try_acquire(False), 4.0)
            with self.ls.shared_state() as state:
                state['cut_at'] = 0                       # skip the cooldown
        self.assertEqual(self.state()['limit'], 1)      # HEAVY_MIN
        self.assertNotEqual(self.client.get(self.HEAVY).status_code, 503)


class ThrottledCullCacheTest(TestCase):

    def test_culls_at_most_once_a_minute(self):
        import tempfile
        from unittest import mock
        from main import cache as cache_mod
        with tempfile.TemporaryDirectory() as d:
            c = cache_mod.ThrottledCullFileCache(
                d, {'OPTIONS': {'MAX_ENTRIES': 5, 'CULL_FREQUENCY': 2}})
            now = [1000.0]
            with mock.patch.object(cache_mod.time, 'monotonic', lambda: now[0]):
                for i in range(20):
                    c.set('k%d' % i, i)
                # only the first write checked the size, so nothing was dropped
                self.assertEqual(len(c._list_cache_files()), 20)
                now[0] += cache_mod.CULL_EVERY + 1
                c.set('late', 1)   # a minute on: the full cache is thinned
                self.assertLess(len(c._list_cache_files()), 20)
                self.assertEqual(c.get('late'), 1)
