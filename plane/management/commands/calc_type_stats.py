"""
Work out the type pages' slow figures (unique airports visited) for every
type at once and store them in plane.TypeStats. Run nightly by a systemd
timer (deploy/provision.sh); about 4 seconds of one big query.
"""
import time

from django.core.management.base import BaseCommand
from django.db import connection, transaction

from plane.models import TypeStats

AIRPORTS_BY_TYPE = """
    SELECT upper(p.type), count(DISTINCT rb.location_id)
      FROM plane_plane p
      JOIN logbook_flight f ON f.plane_id = p.id
      JOIN route_routebase rb ON rb.route_id = f.route_id
      JOIN airport_location l ON l.id = rb.location_id
     WHERE l.loc_class <= 2 AND p.type <> ''
  GROUP BY 1
"""


class Command(BaseCommand):
    help = "Recalculate the unique-airport counts shown on the type pages"

    def handle(self, *args, **options):
        started = time.monotonic()
        with connection.cursor() as c:
            c.execute(AIRPORTS_BY_TYPE)
            rows = c.fetchall()
        with transaction.atomic():
            TypeStats.objects.all().delete()
            TypeStats.objects.bulk_create(
                TypeStats(type_upper=t, airports=n) for t, n in rows)
        self.stdout.write("type stats: %d types in %.1fs" % (
            len(rows), time.monotonic() - started))
