from django.contrib import admin

from .models import Category, Forum, Post, Topic


class ForumInline(admin.TabularInline):
    model = Forum
    fields = ('name', 'description', 'order', 'staff_only_topics')
    extra = 0


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'order')
    list_editable = ('order',)
    inlines = [ForumInline]


@admin.register(Forum)
class ForumAdmin(admin.ModelAdmin):
    list_display = ('name', 'category', 'order', 'topic_count', 'post_count', 'staff_only_topics')
    list_filter = ('category',)


@admin.register(Topic)
class TopicAdmin(admin.ModelAdmin):
    list_display = ('subject', 'forum', 'author', 'guest_name', 'created', 'reply_count',
                    'is_sticky', 'is_locked')
    list_filter = ('forum', 'is_sticky', 'is_locked')
    search_fields = ('subject', 'guest_name', 'author__username')
    raw_id_fields = ('author',)


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'author', 'guest_name', 'ip', 'created')
    search_fields = ('body', 'guest_name', 'author__username', 'ip')
    raw_id_fields = ('author', 'edited_by', 'topic')
    list_filter = ('created',)
