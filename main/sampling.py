"""
Limits for the public pages that cover every user's flights: the tailnumber,
type, model and airport pages and their Google Earth maps.

Popular models, types and busy airports have thousands of pilots, planes and
routes. Showing all of them makes the page slow to build and too long to read,
so past a limit each list shows a random selection instead, and says so. The
selection is made when the value is cached, so it stays the same for as long
as the cache keeps it rather than changing on every reload.
"""
import random

# people or tailnumbers listed on one page
LIST_LIMIT = 250
# flights whose routes go into one map; each is a line drawn in Google Earth
MAP_FLIGHT_LIMIT = 2000


class Sample(list):
    """A list, possibly a random selection, that knows how many items there
    were in all. Kept in the order the items came in."""

    def __init__(self, items, total):
        super().__init__(items)
        self.total = total

    @property
    def is_sample(self):
        return self.total > len(self)


def sample(items, limit=LIST_LIMIT):
    """Up to limit of items, picked at random when there are more, in their
    original order."""
    items = list(items)
    if len(items) <= limit:
        return Sample(items, len(items))
    keep = set(random.sample(range(len(items)), limit))
    return Sample([x for i, x in enumerate(items) if i in keep], len(items))


def sample_route_ids(route_ids, limit=MAP_FLIGHT_LIMIT):
    """
    Route ids for a map: at most limit of them, chosen at random by the
    database when there are more, so only the sample is sent back and the
    heavy part of building the map only ever touches the sample.

    route_ids is a values_list('route_id', flat=True) queryset, e.g. of the
    flights in some model, or the stops at some airport (where one route can
    appear more than once; repeats are dropped, so a sample may come out a
    little under limit). Returns (ids, total distinct routes).
    """
    route_ids = route_ids.order_by().exclude(route_id=None)
    total = route_ids.distinct().count()
    if total <= limit:
        return list(set(route_ids)), total
    return list(set(route_ids.order_by('?')[:limit])), total
