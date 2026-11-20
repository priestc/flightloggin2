import sys

from django.core.mail import mail_admins
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = ("Email the site admins that a scheduled job failed. The job's "
            "recent log output is read from stdin.")

    def add_arguments(self, parser):
        parser.add_argument('unit', help="name of the systemd unit that failed")

    def handle(self, *args, **options):
        log = sys.stdin.read() if not sys.stdin.isatty() else ''
        mail_admins(
            "Scheduled job failed: %s" % options['unit'],
            "%s exited with an error. Its last log lines:\n\n%s"
            % (options['unit'], log or "(no log output)"),
        )
