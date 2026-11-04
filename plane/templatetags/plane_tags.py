"""
Tag cloud of the tags people put on their planes. Replaces django-tagging's
{% tag_cloud_for_model %}, computed from the Plane.tags column.
"""
import math
from collections import Counter

from django import template
from django.core.cache import cache

from plane.models import Plane, parse_tag_input

register = template.Library()


class CloudTag(str):
    font_size = 1


@register.simple_tag
def plane_tag_cloud(min_count=1, steps=4):
    key = 'plane_tag_cloud:%s:%s' % (min_count, steps)
    cloud = cache.get(key)
    if cloud is None:
        counts = Counter()
        for tags in Plane.objects.exclude(tags='').values_list('tags', flat=True).iterator():
            counts.update(t.lower() for t in parse_tag_input(tags))
        popular = {t: c for t, c in counts.items() if c >= min_count}
        cloud = []
        if popular:
            lo, hi = math.log(min(popular.values())), math.log(max(popular.values()))
            spread = (hi - lo) or 1
            for name in sorted(popular):
                tag = CloudTag(name)
                tag.font_size = 1 + int((math.log(popular[name]) - lo) / spread * (steps - 1))
                cloud.append(tag)
        cache.set(key, cloud, 60 * 60 * 24)
    return cloud
