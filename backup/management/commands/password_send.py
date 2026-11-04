import datetime
from optparse import make_option

from django.core.management.base import BaseCommand

from django.contrib.auth.models import User

class Command(BaseCommand):
    def handle(self, *a, **k):
        
        for user in User.objects.all():
            try:
                p = user.get_profile()
                print(p.user.password, user.email)
            except:
                pass
            
            