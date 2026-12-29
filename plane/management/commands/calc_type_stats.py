"""
Work out the type and model pages' slow figures for every type and model at
once and store them in plane.TypeStats and plane.ModelStats: unique airports
visited (types) and total hours (types and models). These read every flight
of a type or model, too slow while a visitor waits. Run nightly by a systemd
timer (deploy/provision.sh); a few big queries, ~15 seconds on the droplet.
"""
import time

from django.core.management.base import BaseCommand
from django.db import connection, transaction

from plane.models import ModelStats, TypeStats

AIRPORTS_BY_TYPE = """
    SELECT upper(p.type), count(DISTINCT rb.location_id)
      FROM plane_plane p
      JOIN logbook_flight f ON f.plane_id = p.id
      JOIN route_routebase rb ON rb.route_id = f.route_id
      JOIN airport_location l ON l.id = rb.location_id
     WHERE l.loc_class <= 2 AND p.type <> ''
  GROUP BY 1
"""

# {field} is type or model, from this file only
HOURS_BY = """
    SELECT upper(p.{field}), sum(f.total)
      FROM plane_plane p
      JOIN logbook_flight f ON f.plane_id = p.id
     WHERE p.{field} <> ''
  GROUP BY 1
"""


def rows(sql):
    with connection.cursor() as c:
        c.execute(sql)
        return c.fetchall()


class Command(BaseCommand):
    help = "Recalculate the slow figures shown on the type and model pages"

    def handle(self, *args, **options):
        started = time.monotonic()
        airports = dict(rows(AIRPORTS_BY_TYPE))
        type_hours = dict(rows(HOURS_BY.format(field='type')))
        model_hours = dict(rows(HOURS_BY.format(field='model')))

        with transaction.atomic():
            TypeStats.objects.all().delete()
            TypeStats.objects.bulk_create(
                TypeStats(type_upper=t, airports=airports.get(t, 0),
                          hours=type_hours.get(t))
                for t in set(airports) | set(type_hours))
            ModelStats.objects.all().delete()
            ModelStats.objects.bulk_create(
                ModelStats(model_upper=m, hours=h) for m, h in model_hours.items())

        self.stdout.write("plane stats: %d types, %d models in %.1fs" % (
            len(set(airports) | set(type_hours)), len(model_hours),
            time.monotonic() - started))
