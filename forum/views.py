from django.contrib import messages
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F, Q, Sum
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from main import throttle
from main.read_only import is_read_only

from . import bbcode
from .forms import EditForm, MoveForm, PostForm, TopicForm
from .models import Category, Forum, Post, Topic

TOPICS_PER_PAGE = 25
POSTS_PER_PAGE = 15

# (scope, limit, window seconds): guests are held to much tighter limits
GUEST_LIMITS = [('forum-guest-10m', 3, 10 * 60), ('forum-guest-day', 15, 24 * 60 * 60)]
MEMBER_LIMITS = [('forum-member-10m', 15, 10 * 60)]


def check_rate_limit(request):
    """True if this person may post now; records the post if so."""
    if request.user.is_authenticated:
        limits, who = MEMBER_LIMITS, request.user.pk
    else:
        limits, who = GUEST_LIMITS, throttle.client_ip(request)
    if any(throttle.is_limited(scope, who, limit) for scope, limit, _ in limits):
        return False
    for scope, _, window in limits:
        throttle.hit(scope, who, window)
    return True


def staff_required(request):
    if not request.user.is_staff:
        raise PermissionDenied


def post_counts(user_ids):
    """{user id: number of forum posts} for the author column."""
    rows = (Post.objects.filter(author_id__in=user_ids)
            .values('author_id').annotate(n=Count('id')))
    return {r['author_id']: r['n'] for r in rows}


def page_of(post):
    earlier = post.topic.posts.filter(
        Q(created__lt=post.created) | Q(created=post.created, id__lt=post.id)).count()
    return earlier // POSTS_PER_PAGE + 1


###############################################################################
# reading

def index(request):
    categories = Category.objects.prefetch_related(
        'forums__last_post__author', 'forums__last_post__topic')
    totals = Forum.objects.aggregate(posts=Sum('post_count'), topics=Sum('topic_count'))
    return render(request, 'forum/index.html', {
        'categories': categories,
        'total_posts': totals['posts'] or 0,
        'total_topics': totals['topics'] or 0,
        'total_members': User.objects.filter(is_active=True).count(),
    })


def forum(request, pk):
    forum = get_object_or_404(Forum.objects.select_related('category'), pk=pk)
    topics = (forum.topics.select_related('author', 'last_post__author')
              .order_by('-is_sticky', F('last_post_at').desc(nulls_last=True), '-id'))
    page = Paginator(topics, TOPICS_PER_PAGE).get_page(request.GET.get('page'))
    return render(request, 'forum/forum.html', {
        'forum': forum,
        'page': page,
        'can_start_topic': not forum.staff_only_topics or request.user.is_staff,
    })


def topic(request, pk):
    topic = get_object_or_404(Topic.objects.select_related('forum__category'), pk=pk)
    posts = topic.posts.select_related('author', 'edited_by')
    paginator = Paginator(posts, POSTS_PER_PAGE)
    page_number = request.GET.get('page')
    if page_number == 'last':
        page_number = paginator.num_pages
    page = paginator.get_page(page_number)

    if not is_read_only():
        Topic.objects.filter(pk=topic.pk).update(view_count=F('view_count') + 1)

    counts = post_counts({p.author_id for p in page if p.author_id})
    first_post_id = topic.posts.values_list('id', flat=True).first()
    for p in page:
        p.author_post_count = counts.get(p.author_id, 0)
        p.html = bbcode.render(p.body, linkify=bool(p.author_id))
        p.editable = p.can_edit(request.user)
        p.is_first_post = p.pk == first_post_id

    return render(request, 'forum/topic.html', {
        'topic': topic,
        'forum': topic.forum,
        'page': page,
        'can_reply': not topic.is_locked or request.user.is_staff,
        'reply_form': PostForm(user=request.user),
        'move_form': MoveForm(initial={'forum': topic.forum_id}) if request.user.is_staff else None,
    })


def post_redirect(request, pk):
    """Permalink to a post: the right page of its topic, scrolled to it."""
    post = get_object_or_404(Post.objects.select_related('topic'), pk=pk)
    url = '%s?page=%d#p%d' % (post.topic.get_absolute_url(), page_of(post), post.pk)
    return HttpResponseRedirect(url)


###############################################################################
# writing

def _author_fields(request, form):
    if request.user.is_authenticated:
        return {'author': request.user}
    return {'guest_name': form.cleaned_data['guest_name']}


def _rate_limited(request):
    messages.error(request, "You're posting too quickly. Please wait a few minutes and try again.")


def new_topic(request, pk):
    forum = get_object_or_404(Forum.objects.select_related('category'), pk=pk)
    if forum.staff_only_topics and not request.user.is_staff:
        raise PermissionDenied

    form = TopicForm(request.POST or None, user=request.user)
    if request.method == 'POST' and form.is_valid() and 'preview' not in request.POST:
        if not check_rate_limit(request):
            _rate_limited(request)
        else:
            with transaction.atomic():
                topic = Topic.objects.create(forum=forum, subject=form.cleaned_data['subject'],
                                             **_author_fields(request, form))
                post = Post.objects.create(topic=topic, body=form.cleaned_data['body'],
                                           ip=throttle.client_ip(request) or None,
                                           **_author_fields(request, form))
                topic.refresh_stats()
                forum.refresh_stats()
            return HttpResponseRedirect(post.get_absolute_url())

    return render(request, 'forum/post_form.html', {
        'forum': forum, 'form': form, 'heading': 'Post a new topic',
        'preview': _preview(request, form),
    })


def reply(request, pk):
    topic = get_object_or_404(Topic.objects.select_related('forum__category'), pk=pk)
    if topic.is_locked and not request.user.is_staff:
        messages.error(request, 'This topic is locked.')
        return HttpResponseRedirect(topic.get_absolute_url())

    initial = {}
    quote_id = request.GET.get('quote')
    if quote_id and quote_id.isdigit():
        quoted = topic.posts.filter(pk=quote_id).first()
        if quoted:
            initial['body'] = bbcode.quote(quoted)

    form = PostForm(request.POST or None, user=request.user, initial=initial)
    if request.method == 'POST' and form.is_valid() and 'preview' not in request.POST:
        if not check_rate_limit(request):
            _rate_limited(request)
        else:
            with transaction.atomic():
                post = Post.objects.create(topic=topic, body=form.cleaned_data['body'],
                                           ip=throttle.client_ip(request) or None,
                                           **_author_fields(request, form))
                topic.refresh_stats()
                topic.forum.refresh_stats()
            return HttpResponseRedirect(post.get_absolute_url())

    recent = list(topic.posts.select_related('author').order_by('-created', '-id')[:5])
    for p in recent:
        p.html = bbcode.render(p.body, linkify=bool(p.author_id))
    return render(request, 'forum/post_form.html', {
        'forum': topic.forum, 'topic': topic, 'form': form,
        'heading': 'Reply to "%s"' % topic.subject,
        'preview': _preview(request, form), 'recent_posts': recent,
    })


def _preview(request, form):
    if request.method == 'POST' and 'preview' in request.POST:
        body = request.POST.get('body', '')
        return bbcode.render(body, linkify=request.user.is_authenticated)
    return None


def edit_post(request, pk):
    post = get_object_or_404(Post.objects.select_related('topic__forum__category'), pk=pk)
    if not post.can_edit(request.user):
        raise PermissionDenied
    topic = post.topic
    edit_subject = post.is_first

    form = EditForm(request.POST or None, edit_subject=edit_subject,
                    initial={'body': post.body, 'subject': topic.subject})
    if request.method == 'POST' and form.is_valid() and 'preview' not in request.POST:
        with transaction.atomic():
            post.body = form.cleaned_data['body'].strip()
            post.edited_at = timezone.now()
            post.edited_by = request.user
            post.save(update_fields=['body', 'edited_at', 'edited_by'])
            if edit_subject:
                topic.subject = form.cleaned_data['subject'].strip()
                topic.save(update_fields=['subject'])
        return HttpResponseRedirect(post.get_absolute_url())

    return render(request, 'forum/post_form.html', {
        'forum': topic.forum, 'topic': topic, 'form': form,
        'heading': 'Edit post', 'editing': True,
        'preview': _preview(request, form),
    })


@require_POST
def delete_post(request, pk):
    post = get_object_or_404(Post.objects.select_related('topic__forum'), pk=pk)
    staff_required(request)
    topic, forum = post.topic, post.topic.forum
    with transaction.atomic():
        if post.is_first:
            # deleting the opening post removes the whole topic
            topic.delete()
            forum.refresh_stats()
            messages.info(request, 'The topic was deleted.')
            return HttpResponseRedirect(forum.get_absolute_url())
        post.delete()
        topic.refresh_stats()
        forum.refresh_stats()
    messages.info(request, 'The post was deleted.')
    return HttpResponseRedirect(topic.get_absolute_url())


@require_POST
def moderate(request, pk):
    """Staff actions on a topic: sticky, lock, move or delete it."""
    staff_required(request)
    topic = get_object_or_404(Topic.objects.select_related('forum'), pk=pk)
    action = request.POST.get('action')

    if action in ('sticky', 'unsticky'):
        topic.is_sticky = action == 'sticky'
        topic.save(update_fields=['is_sticky'])
    elif action in ('lock', 'unlock'):
        topic.is_locked = action == 'lock'
        topic.save(update_fields=['is_locked'])
    elif action == 'move':
        form = MoveForm(request.POST)
        if form.is_valid() and form.cleaned_data['forum'] != topic.forum:
            old = topic.forum
            with transaction.atomic():
                topic.forum = form.cleaned_data['forum']
                topic.save(update_fields=['forum'])
                old.refresh_stats()
                topic.forum.refresh_stats()
            messages.info(request, 'The topic was moved to %s.' % topic.forum)
    elif action == 'delete':
        forum = topic.forum
        with transaction.atomic():
            topic.delete()
            forum.refresh_stats()
        messages.info(request, 'The topic was deleted.')
        return HttpResponseRedirect(forum.get_absolute_url())

    return HttpResponseRedirect(topic.get_absolute_url())
