from django.core.management.base import BaseCommand
from django.db.models import Q

from route.models import Route, RouteBase

# Characters that matter inside the HTML that Route.easy_render() stores.
UNSAFE = r'[<>"\'&]'


class Command(BaseCommand):
    help = ("Re-render routes that include custom locations or unknown "
            "identifiers containing HTML characters. Run once after deploying "
            "the escaping fix in Route.easy_render().")

    def handle(self, *args, **options):
        q = Q(unknown__regex=UNSAFE)
        for field in ('name', 'municipality', 'identifier'):
            q |= Q(**{'location__%s__regex' % field: UNSAFE})

        ids = set(RouteBase.objects.filter(q).values_list('route_id', flat=True))
        for route in Route.objects.filter(id__in=ids).iterator():
            route.easy_render()
        self.stdout.write("Re-rendered %d routes" % len(ids))
