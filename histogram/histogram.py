from django.views.decorators.cache import cache_page
import numpy as np
from matplotlib.figure import Figure

from django.conf import settings
from django.db.models import Sum
from graphs.image_formats import plot_png, plot_svg
from main.mixins import NothingHereMixin
from main.site_cache import cached

class BaseHistogram(NothingHereMixin):
    def __init__(self, **kwargs):      
        self.kwargs = kwargs
        self.get_data()
                 
    def output(self):

        if not self.data:
            return self.NothingHereGraph
        
        fig = Figure()
        ax = fig.add_subplot(111)

        # the histogram of the data
        ax.hist(self.data, 50, facecolor='green', alpha=0.75)

        ax.set_xlabel(self.x_label)
        ax.set_ylabel(self.y_label)
        ax.set_title(self.title)
        
        ax.minorticks_on()
        ax.grid(True)
        
        return fig
    
    def remove_outliers(self):
        import numpy
        # convert to numpy array
        A = numpy.array([float(x) for x in self.data])
        if not len(A):
            self.data = []
            return

        # remove all outliers
        dev = (3*A.std())
        self.data = list(A[(A < A.mean()+dev) & (A > A.mean()-dev)])
    
    def as_png(self):
        return plot_png(self.output)()

#########################################################

class UserTotalsHistogram(BaseHistogram):
    def get_data(self):
        from django.contrib.auth.models import User
        
        self.data = User.objects\
                        .exclude(id=settings.DEMO_USER_ID)\
                        .values('id')\
                        .annotate(t=Sum('flight__total'))\
                        .filter(t__isnull=False)\
                        .values_list('t', flat=True)
                        
        e = self.data.filter(t__gt=3000).count()
        
        self.data = self.data.exclude(t__gt=3000)
                        
        self.x_label = 'Total Flight Hours'
        self.y_label = 'Number of Users'
        self.title = "Distribution of Logbook Totals\n" + \
                     "(excluding %s people with over 3000 hours)" % e

class ModelSpeedHistogram(BaseHistogram):
    def get_data(self):
        from logbook.models import Flight
        
        model = self.kwargs.pop('model')
        
        qs = Flight.objects\
              .user('ALL')\
              .filter(plane__model__iexact=model)\
              .exclude(speed__isnull=True)\
              .exclude(speed__gte=500)\
              .exclude(speed=0)\
              .exclude(app__gt=1)\
              .exclude(route__total_line_all__lt=50)\
              .values_list('speed', flat=True)\
              .order_by()

        # every user's flights: slow, so kept a week (empty if it timed out)
        self.data = cached('model-speeds', [model], lambda: [float(x) for x in qs]) or []
        self.remove_outliers()
                  
        self.x_label = "Speed of flight (knots)"
        self.y_label = "Number of flights"
        self.title = "Speed of %s Flights" % model
        
class TypeSpeedHistogram(BaseHistogram):
    def get_data(self):
        from logbook.models import Flight

        type_ = self.kwargs.pop('type_')
        
        qs = Flight.objects\
              .user('ALL')\
              .filter(plane__type__iexact=type_)\
              .exclude(speed__isnull=True)\
              .exclude(speed=0)\
              .exclude(app__gt=1)\
              .exclude(route__total_line_all__lt=50)\
              .values_list('speed', flat=True)\
              .order_by()

        # every user's flights: slow, so kept a week (empty if it timed out)
        self.data = cached('type-speeds', [type_], lambda: [float(x) for x in qs]) or []
        self.remove_outliers()
                   
        self.x_label = "Speed of flight (knots)"
        self.y_label = "Number of flights"
        self.title = "Speed of %s Flights" % type_




