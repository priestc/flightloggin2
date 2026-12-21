import time
from unittest import mock

from django.contrib.auth.models import User
from django.core import signing
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from forum import bbcode
from forum.forms import STAMP_SALT
from forum.models import Category, Forum, Post, Topic


def old_stamp(seconds=10):
    return signing.dumps(time.time() - seconds, salt=STAMP_SALT)


@override_settings(READ_ONLY_FLAG='/nonexistent/read-only-flag')
class ForumTestCase(TestCase):

    def setUp(self):
        cache.clear()
        # the starter-forums migration ran; use a fresh category for tests
        self.category = Category.objects.create(name='Test', order=99)
        self.forum = Forum.objects.create(category=self.category, name='General')
        self.member = User.objects.create_user('pilot', 'pilot@example.com', 'pw')
        self.staff = User.objects.create_user('mod', 'mod@example.com', 'pw', is_staff=True)

    def make_topic(self, author=None, subject='Hello', body='First post', guest_name=''):
        topic = Topic.objects.create(forum=self.forum, subject=subject, author=author,
                                     guest_name=guest_name)
        Post.objects.create(topic=topic, author=author, guest_name=guest_name, body=body)
        topic.refresh_stats()
        self.forum.refresh_stats()
        return topic

    def guest_post(self, url, **data):
        payload = {'guest_name': 'Visitor', 'website': '', 'stamp': old_stamp(), 'body': 'Hi all'}
        payload.update(data)
        return self.client.post(url, payload)


class ReadingTest(ForumTestCase):

    def test_pages_render_for_guests(self):
        topic = self.make_topic(self.member)
        self.assertContains(self.client.get(reverse('forum:index')), 'General')
        self.assertContains(self.client.get(self.forum.get_absolute_url()), 'Hello')
        page = self.client.get(topic.get_absolute_url())
        self.assertContains(page, 'First post')
        self.assertContains(page, 'Quick Reply')

    def test_starter_forums_exist(self):
        self.assertTrue(Forum.objects.filter(name='Announcements', staff_only_topics=True).exists())

    def test_view_count(self):
        topic = self.make_topic(self.member)
        self.client.get(topic.get_absolute_url())
        self.client.get(topic.get_absolute_url())
        topic.refresh_from_db()
        self.assertEqual(topic.view_count, 2)

    def test_permalink_goes_to_right_page(self):
        topic = self.make_topic(self.member)
        for i in range(20):
            Post.objects.create(topic=topic, author=self.member, body='reply %d' % i)
        last = topic.posts.order_by('-id').first()
        resp = self.client.get(last.get_absolute_url())
        self.assertEqual(resp['Location'], '%s?page=2#p%d' % (topic.get_absolute_url(), last.pk))


class MemberPostingTest(ForumTestCase):

    def setUp(self):
        super().setUp()
        self.client.force_login(self.member)

    def test_new_topic_and_reply(self):
        resp = self.client.post(reverse('forum:new_topic', args=[self.forum.pk]),
                                {'subject': 'My first topic', 'body': '[b]Hello[/b] there'})
        topic = Topic.objects.get(subject='My first topic')
        self.assertEqual(topic.author, self.member)
        self.assertRedirects(resp, topic.posts.first().get_absolute_url(), fetch_redirect_response=False)

        self.client.post(reverse('forum:reply', args=[topic.pk]), {'body': 'A reply'})
        topic.refresh_from_db()
        self.forum.refresh_from_db()
        self.assertEqual(topic.reply_count, 1)
        self.assertEqual(self.forum.topic_count, 1)
        self.assertEqual(self.forum.post_count, 2)
        self.assertEqual(self.forum.last_post.body, 'A reply')
        self.assertContains(self.client.get(topic.get_absolute_url()), '<strong>Hello</strong>')

    def test_preview_does_not_post(self):
        self.client.post(reverse('forum:new_topic', args=[self.forum.pk]),
                         {'subject': 'Draft', 'body': 'not yet', 'preview': '1'})
        self.assertFalse(Topic.objects.filter(subject='Draft').exists())

    def test_quote_prefills_reply(self):
        topic = self.make_topic(self.staff, body='Original words')
        post = topic.posts.first()
        page = self.client.get(reverse('forum:reply', args=[topic.pk]) + '?quote=%d' % post.pk)
        self.assertContains(page, '[quote=&quot;mod&quot;]Original words[/quote]')

    def test_members_can_post_links(self):
        topic = self.make_topic(self.member)
        self.client.post(reverse('forum:reply', args=[topic.pk]), {'body': 'see https://example.com'})
        self.assertTrue(topic.posts.filter(body__contains='example.com').exists())

    def test_edit_own_post_not_others(self):
        mine = self.make_topic(self.member, subject='Mine').posts.first()
        theirs = self.make_topic(self.staff, subject='Theirs').posts.first()
        self.client.post(reverse('forum:edit_post', args=[mine.pk]),
                         {'subject': 'Mine (edited)', 'body': 'changed'})
        mine.refresh_from_db()
        self.assertEqual(mine.body, 'changed')
        self.assertEqual(mine.topic.subject, 'Mine (edited)')
        self.assertIsNotNone(mine.edited_at)
        resp = self.client.post(reverse('forum:edit_post', args=[theirs.pk]), {'body': 'hacked'})
        self.assertEqual(resp.status_code, 403)

    def test_locked_topic_refuses_replies(self):
        topic = self.make_topic(self.staff)
        Topic.objects.filter(pk=topic.pk).update(is_locked=True)
        self.client.post(reverse('forum:reply', args=[topic.pk]), {'body': 'let me in'})
        self.assertEqual(topic.posts.count(), 1)

    def test_staff_only_forum(self):
        self.forum.staff_only_topics = True
        self.forum.save()
        resp = self.client.post(reverse('forum:new_topic', args=[self.forum.pk]),
                                {'subject': 'x', 'body': 'y'})
        self.assertEqual(resp.status_code, 403)

    def test_members_cannot_moderate(self):
        topic = self.make_topic(self.member)
        resp = self.client.post(reverse('forum:moderate', args=[topic.pk]), {'action': 'delete'})
        self.assertEqual(resp.status_code, 403)
        resp = self.client.post(reverse('forum:delete_post', args=[topic.posts.first().pk]))
        self.assertEqual(resp.status_code, 403)
        self.assertTrue(Topic.objects.filter(pk=topic.pk).exists())

    def test_rate_limit(self):
        topic = self.make_topic(self.member)
        for i in range(20):
            self.client.post(reverse('forum:reply', args=[topic.pk]), {'body': 'spam %d' % i})
        self.assertEqual(topic.posts.count(), 1 + 15)


class GuestPostingTest(ForumTestCase):

    def test_guest_can_start_topic_and_reply(self):
        self.guest_post(reverse('forum:new_topic', args=[self.forum.pk]), subject='Guest topic')
        topic = Topic.objects.get(subject='Guest topic')
        self.assertIsNone(topic.author)
        self.assertEqual(topic.guest_name, 'Visitor')
        self.guest_post(reverse('forum:reply', args=[topic.pk]), body='Guest reply')
        self.assertEqual(topic.posts.count(), 2)
        self.assertContains(self.client.get(topic.get_absolute_url()), 'Visitor')

    def test_guest_cannot_use_member_name(self):
        topic = self.make_topic(self.member)
        self.guest_post(reverse('forum:reply', args=[topic.pk]), guest_name='PILOT')
        self.assertEqual(topic.posts.count(), 1)

    def test_honeypot(self):
        topic = self.make_topic(self.member)
        self.guest_post(reverse('forum:reply', args=[topic.pk]), website='http://spam.example')
        self.assertEqual(topic.posts.count(), 1)

    def test_too_fast(self):
        topic = self.make_topic(self.member)
        self.guest_post(reverse('forum:reply', args=[topic.pk]), stamp=old_stamp(0))
        self.assertEqual(topic.posts.count(), 1)

    def test_forged_stamp(self):
        topic = self.make_topic(self.member)
        self.guest_post(reverse('forum:reply', args=[topic.pk]), stamp='12345')
        self.assertEqual(topic.posts.count(), 1)

    def test_guests_cannot_post_links(self):
        topic = self.make_topic(self.member)
        for body in ('buy at http://spam.example', 'www.spam.example', '[url=x]y[/url]'):
            self.guest_post(reverse('forum:reply', args=[topic.pk]), body=body)
        self.assertEqual(topic.posts.count(), 1)

    def test_guest_rate_limit(self):
        topic = self.make_topic(self.member)
        for i in range(6):
            self.guest_post(reverse('forum:reply', args=[topic.pk]), body='hello %d' % i)
        self.assertEqual(topic.posts.count(), 1 + 3)

    def test_guest_cannot_edit(self):
        post = self.make_topic(guest_name='Visitor').posts.first()
        resp = self.client.post(reverse('forum:edit_post', args=[post.pk]), {'body': 'x'})
        self.assertEqual(resp.status_code, 403)

    def test_read_only_mode_blocks_posting(self):
        topic = self.make_topic(self.member)
        with mock.patch('main.read_only.is_read_only', return_value=True):
            resp = self.guest_post(reverse('forum:reply', args=[topic.pk]))
        self.assertEqual(resp.status_code, 503)
        self.assertEqual(topic.posts.count(), 1)


class ModerationTest(ForumTestCase):

    def setUp(self):
        super().setUp()
        self.client.force_login(self.staff)

    def moderate(self, topic, action, **extra):
        return self.client.post(reverse('forum:moderate', args=[topic.pk]), dict(action=action, **extra))

    def test_sticky_and_lock(self):
        topic = self.make_topic(self.member)
        self.moderate(topic, 'sticky')
        self.moderate(topic, 'lock')
        topic.refresh_from_db()
        self.assertTrue(topic.is_sticky and topic.is_locked)

    def test_sticky_listed_first(self):
        old = self.make_topic(self.member, subject='Old sticky')
        self.make_topic(self.member, subject='Newer topic')
        self.moderate(old, 'sticky')
        page = self.client.get(self.forum.get_absolute_url()).content.decode()
        self.assertLess(page.index('Old sticky'), page.index('Newer topic'))

    def test_move_updates_counts(self):
        other = Forum.objects.create(category=self.category, name='Other')
        topic = self.make_topic(self.member)
        self.moderate(topic, 'move', forum=other.pk)
        self.forum.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual((self.forum.topic_count, other.topic_count), (0, 1))
        self.assertIsNone(self.forum.last_post)

    def test_delete_reply_then_topic(self):
        topic = self.make_topic(self.member)
        reply = Post.objects.create(topic=topic, author=self.member, body='reply')
        self.client.post(reverse('forum:delete_post', args=[reply.pk]))
        self.assertEqual(topic.posts.count(), 1)
        self.client.post(reverse('forum:delete_post', args=[topic.posts.first().pk]))
        self.assertFalse(Topic.objects.filter(pk=topic.pk).exists())
        self.forum.refresh_from_db()
        self.assertEqual((self.forum.topic_count, self.forum.post_count), (0, 0))

    def test_staff_can_reply_to_locked_topic(self):
        topic = self.make_topic(self.member)
        self.moderate(topic, 'lock')
        self.client.post(reverse('forum:reply', args=[topic.pk]), {'body': 'Closing this.'})
        self.assertEqual(topic.posts.count(), 2)


class BBCodeTest(TestCase):

    def test_html_is_escaped(self):
        html = bbcode.render('<script>alert(1)</script> [b]<img src=x onerror=alert(1)>[/b]')
        self.assertNotIn('<script', html)
        self.assertNotIn('<img', html)
        self.assertIn('&lt;script&gt;', html)

    def test_formatting(self):
        html = bbcode.render('[b]bold[/b] [i]it[/i] [quote="Bob"]hi [quote]inner[/quote][/quote]')
        self.assertIn('<strong>bold</strong>', html)
        self.assertIn('<em>it</em>', html)
        self.assertIn('<cite>Bob wrote:</cite>', html)
        self.assertEqual(html.count('<blockquote>'), 2)

    def test_code_is_not_formatted(self):
        html = bbcode.render('[code][b]x[/b] http://example.com\n  indented[/code]')
        self.assertIn('[b]x[/b]', html)
        self.assertNotIn('<a ', html)
        self.assertIn('\n  indented', html)

    def test_links(self):
        html = bbcode.render('[url=https://example.com/a?b=1&c=2]site[/url] and http://x.example')
        self.assertIn('href="https://example.com/a?b=1&amp;c=2"', html)
        self.assertIn('rel="nofollow', html)
        self.assertIn('href="http://x.example"', html)

    def test_unsafe_link_schemes_are_left_as_text(self):
        html = bbcode.render('[url=javascript:alert(1)]click[/url] [url]data:text/html,x[/url]')
        self.assertNotIn('href', html)

    def test_quote_attribute_cannot_break_out(self):
        html = bbcode.render('[quote="x\\" onmouseover=\\"alert(1)"]y[/quote]')
        self.assertNotIn('onmouseover="', html)

    def test_list(self):
        html = bbcode.render('[list]\n[*]one\n[*]two\n[/list]')
        self.assertIn('<ul><li>one</li><li>two</li></ul>', html)
