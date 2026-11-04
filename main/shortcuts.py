"""
Small replacements for the helpers this project used from django-annoying.
"""
import functools

from django.shortcuts import render


def render_to(template=None, content_type=None):
    """
    Decorator for views that return a dict of template context.

    If the view returns a dict it is rendered with `template` (or with the
    value of the dict's 'TEMPLATE' key, if present). Anything else (for
    example an HttpResponse or redirect) is returned unchanged.
    """
    def renderer(view):
        @functools.wraps(view)
        def wrapper(request, *args, **kwargs):
            output = view(request, *args, **kwargs)
            if not isinstance(output, dict):
                return output
            tmpl = output.pop('TEMPLATE', template)
            return render(request, tmpl, output, content_type=content_type)
        return wrapper
    return renderer


def get_object_or_None(klass, *args, **kwargs):
    """Like get_object_or_404, but returns None if the object does not exist."""
    manager = getattr(klass, '_default_manager', klass)
    try:
        return manager.get(*args, **kwargs)
    except manager.model.DoesNotExist:
        return None
