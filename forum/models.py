"""
A phpBB-style message board: categories hold forums, forums hold topics,
topics hold posts. Anyone can read; members and guests can post.

Counts and "last post" pointers are stored on Forum and Topic so the index
pages don't have to count every row; refresh_stats() recomputes them after
any change (the board is small, so recomputing is cheap and can't drift).
"""
from django.conf import settings
from django.db import models
from django.urls import reverse


class Category(models.Model):
    name = models.CharField(max_length=100)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['order', 'id']
        verbose_name_plural = 'categories'

    def __str__(self):
        return self.name


class Forum(models.Model):
    category = models.ForeignKey(Category, related_name='forums', on_delete=models.CASCADE)
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=300, blank=True)
    order = models.PositiveIntegerField(default=0)
    # only staff can start topics here (e.g. an announcements forum); anyone can still reply
    staff_only_topics = models.BooleanField(default=False)

    topic_count = models.PositiveIntegerField(default=0, editable=False)
    post_count = models.PositiveIntegerField(default=0, editable=False)
    last_post = models.ForeignKey('Post', null=True, blank=True, related_name='+',
                                  on_delete=models.SET_NULL, editable=False)

    class Meta:
        ordering = ['category__order', 'order', 'id']

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse('forum:forum', args=[self.pk])

    def refresh_stats(self):
        self.topic_count = self.topics.count()
        self.post_count = Post.objects.filter(topic__forum=self).count()
        self.last_post = (Post.objects.filter(topic__forum=self)
                          .order_by('-created', '-id').first())
        self.save(update_fields=['topic_count', 'post_count', 'last_post'])


class Topic(models.Model):
    forum = models.ForeignKey(Forum, related_name='topics', on_delete=models.CASCADE)
    subject = models.CharField(max_length=120)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                               related_name='forum_topics', on_delete=models.SET_NULL)
    guest_name = models.CharField(max_length=30, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    is_sticky = models.BooleanField(default=False)
    is_locked = models.BooleanField(default=False)
    view_count = models.PositiveIntegerField(default=0)

    reply_count = models.PositiveIntegerField(default=0, editable=False)
    last_post = models.ForeignKey('Post', null=True, blank=True, related_name='+',
                                  on_delete=models.SET_NULL, editable=False)
    last_post_at = models.DateTimeField(null=True, blank=True, db_index=True, editable=False)

    class Meta:
        ordering = ['-is_sticky', '-last_post_at', '-id']

    def __str__(self):
        return self.subject

    def get_absolute_url(self):
        return reverse('forum:topic', args=[self.pk])

    @property
    def author_name(self):
        return self.author.username if self.author else (self.guest_name or 'Guest')

    def refresh_stats(self):
        posts = self.posts.order_by('-created', '-id')
        self.reply_count = max(posts.count() - 1, 0)
        self.last_post = posts.first()
        self.last_post_at = self.last_post.created if self.last_post else self.created
        self.save(update_fields=['reply_count', 'last_post', 'last_post_at'])


class Post(models.Model):
    topic = models.ForeignKey(Topic, related_name='posts', on_delete=models.CASCADE)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                               related_name='forum_posts', on_delete=models.SET_NULL)
    guest_name = models.CharField(max_length=30, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    body = models.TextField()   # BBCode; rendered by forum.bbcode.render
    created = models.DateTimeField(auto_now_add=True, db_index=True)
    edited_at = models.DateTimeField(null=True, blank=True)
    edited_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                  related_name='+', on_delete=models.SET_NULL)

    class Meta:
        ordering = ['created', 'id']

    def __str__(self):
        return 'Post %s in "%s"' % (self.pk, self.topic)

    def get_absolute_url(self):
        return reverse('forum:post', args=[self.pk])

    @property
    def author_name(self):
        return self.author.username if self.author else (self.guest_name or 'Guest')

    @property
    def is_first(self):
        return not self.topic.posts.filter(
            models.Q(created__lt=self.created) |
            models.Q(created=self.created, id__lt=self.id)).exists()

    def can_edit(self, user):
        if not user.is_authenticated:
            return False
        return user.is_staff or (self.author_id == user.pk and not self.topic.is_locked)
