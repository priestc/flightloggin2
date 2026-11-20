import datetime

from django.core.management.base import BaseCommand, CommandError

from django.contrib.auth.models import User

from backup.classes import Backup, EmailBackup
from backup.models import UsersToday

class Command(BaseCommand):
    help = 'Sends email backups to each user depending on their preferences'
    
    def add_arguments(self, parser):
        parser.add_argument('--weekly', '-w', dest='weekly', action='store_true', help="Do the weekly schedule")
        parser.add_argument('--monthly', '-m', dest='monthly', action='store_true', help="Do the monthly schedule")
        parser.add_argument('--daily', '-d', dest='daily', action='store_true', help="Do the daily schedule")
        parser.add_argument('--biweekly', '-b', dest='biweekly', action='store_true', help="Do the biweekly schedule")
    
    def handle(self, *args, **options):
        
        today = datetime.date.today()
        
        if options['weekly']:
            schedule = "weekly"
            week_ago = today - datetime.timedelta(days=7)
            records = UsersToday.objects.filter(date__gte=week_ago)
            users = User.objects.filter(profile__backup_freq=1,
                                        userstoday__in=records).distinct()
        
        elif options['biweekly']:
            schedule = "biweekly"
            two_weeks_ago = today - datetime.timedelta(days=14)
            records = UsersToday.objects.filter(date__gte=two_weeks_ago)
            users = User.objects.filter(profile__backup_freq=2,
                                        userstoday__in=records).distinct()
        
        elif options['monthly']:
            schedule = "monthly"
            month_ago = today - datetime.timedelta(days=30)
            records = UsersToday.objects.filter(date__gte=month_ago)
            users = User.objects.filter(profile__backup_freq=3,
                                        userstoday__in=records).distinct()
            
        elif options['daily']:
            schedule = "daily"
            today = datetime.date.today()
            records = UsersToday.objects.filter(date__gte=today)
            users = User.objects.filter(profile__backup_freq=4,
                                        userstoday__date=today)

        else:
            raise CommandError("Pick a schedule: --daily, --weekly, "
                               "--biweekly or --monthly")
        
        print("** %s ** - %s" % (schedule.upper(), datetime.datetime.now()))
        print("%s emails to send" % users.count())
        print("%s total users in this interval\n" % \
                User.objects.filter(userstoday__in=records).distinct().count())
        
        start = datetime.datetime.now()
        failures = 0
        for user in users:
            try:
                result = EmailBackup(user, auto=True).send()
            except Exception as e:
                ## one user's bad address or data shouldn't stop everyone
                ## else's backup; log it and carry on
                failures += 1
                print("ERROR: %s - %s" % (user, e))
            else:
                print("%s [%s]" % (user.username, result))
        
        print("\n=====\ntotal processing time: %s" % \
                                (datetime.datetime.now() - start))
        if failures:
            # non-zero exit so the systemd timer's failure alert fires
            raise CommandError("%s backup email(s) failed" % failures)
