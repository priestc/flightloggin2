import re

from django.db import models
from django.contrib.auth.models import User
from django.db.models import Exists, OuterRef, Q
from django.db.models.functions import Upper
from django.utils.safestring import mark_safe


from main.mixins import GoonMixin
from .constants import *

from .utils import PlaneQuerySet
from main.enhanced_model import QuerySetManager, EnhancedModel

def parse_tag_input(text):
    """
    Split a tag string into a sorted list of unique tag names, following the
    rules django-tagging used: if the string contains a comma, tags are
    comma-separated; otherwise they are space-separated. Double quotes
    group words into a single tag.
    """
    if not text:
        return []
    text = text.strip()
    if '"' in text:
        quoted = re.findall(r'"([^"]+)"', text)
        rest = re.sub(r'"[^"]*"', ' ', text)
        parts = quoted + re.split(r'[,\s]+' if ',' not in rest else r',', rest)
    elif ',' in text:
        parts = text.split(',')
    else:
        parts = text.split()
    return sorted({p.strip() for p in parts if p.strip()})


class Plane(EnhancedModel):

    objects =        QuerySetManager(PlaneQuerySet)

    tailnumber =     models.CharField(                        max_length=32, help_text="e.g. N12345")
    user =           models.ForeignKey(                       User, blank=True, null=True, on_delete=models.CASCADE)

    type =           models.CharField(    "Type Designator",  max_length=32, blank=True, help_text="e.g. C-152, BE-76")
    model =          models.CharField(    "Model Name",       max_length=32, blank=True, help_text="e.g. Skyhawk, Duchess")
    manufacturer =   models.CharField(                        max_length=32, blank=True, help_text="e.g. Cessna, Boeing")
    cat_class =      models.IntegerField( "Category/Class",   choices=CATEGORY_CLASSES, null=False, default=0)
    description =    models.TextField(                        blank=True)
    
    hidden =         models.BooleanField(default=False)
    retired =        models.BooleanField(default=False)
    fuel_burn =      models.CharField("Fuel Burn", max_length=12, blank=True, help_text="e.g. 5.6gph, 650pph")
    
    tags =           models.CharField(max_length=255, blank=True)
    
    class Meta:
        ordering = ["manufacturer", 'type', 'tailnumber']
        # the public tailnumber/type/model pages look planes up with
        # __iexact (UPPER(x) = UPPER(...)), which can't use plain indexes
        indexes = [
            models.Index(Upper('tailnumber'), name='plane_upper_tailnumber'),
            models.Index(Upper('type'), name='plane_upper_type'),
            models.Index(Upper('model'), name='plane_upper_model'),
        ]
    
    @classmethod
    def currency_types(cls, user):
        """
        Returns all types in the user's logbook that are tagged as being fair
        game for the type currency section
        """
        
        curr_q = (models.Q(tags__icontains='tr') |
                  models.Q(tags__icontains='type rating') |
                  models.Q(tags__icontains='currency'))
        
        return tuple(cls.objects.user(user)\
                                .filter(curr_q)\
                                .values_list('type', flat=True)\
                                .order_by()\
                                .distinct())

    @classmethod    
    def get_users_tailnumber(cls, tailnumber):
        """
        Returns the users who also have flown in this tailnumber
        """
        
        from django.contrib.auth.models import User
        return User.objects\
                   .filter(profile__social=True)\
                   .filter(plane__tailnumber=tailnumber).distinct()

    @classmethod
    def get_profiles(cls, **kwarg):
        """
        Returns the profiles of the users who have flown in this
        type/tail/whatever. Takes one kwarg; model='blah', type='blah'
        """
        
        field = list(kwarg.keys())[0]
        val = list(kwarg.values())[0]
        
        # Start from the planes (an index lookup) and keep those with at
        # least one flight, rather than joining every flight in them: a
        # popular model has hundreds of thousands.
        from logbook.models import Flight
        from profile.models import Profile
        planes = cls.objects\
                    .filter(**{"%s__iexact" % field: val, "hidden": False})\
                    .filter(Exists(Flight.objects.filter(plane_id=OuterRef('pk'))))
        return Profile.objects\
                   .filter(user_id__in=planes.values('user_id'))\
                   .filter(social=True)\
                   .values('user__username', 'user__id', 'logbook_share')\
                   .order_by('user__username')\
                   .distinct()
                   
    def __str__(self):
        if self.type:
            disp = " (%s)" % self.type
        elif self.model:
            disp = " (%s)" % self.model
        elif self.manufacturer:
            disp = " (%s)" % self.manufacturer
        else:
            disp = ""
            
        return "%s%s" % (self.tailnumber, disp)
    
    def clean(self):
        """
        remove special characters and white space because they mess up
        the url resolvers
        """
        
        s = self.tailnumber
        self.tailnumber = re.sub(r'[^A-Za-z0-9-\[\]\)\(}{\.]', '', s or "")
        
        t = self.type
        self.type = re.sub(r'[^A-Za-z0-9-\[\]\)\(}{\.]', '', t or "")
    
    # for the url conf
    plane_regex = r'[A-Za-z0-9-\[\]\)\(}{\.]'
    
    def save(self, *args, **kwargs):
        """
        Automatically fill in make/models if they are not already supplied
        and then save the object to the database
        """
        
        if (not self.manufacturer and
            not self.model and
            not self.cat_class) and self.type:
                
            from .auto_fill import autofill
            d = autofill(self.type)
            
            if d.get('manufacturer', False):
                ## autofill hit a match, use that data
                self.manufacturer = d['manufacturer'] or ""
                self.model = d['model'] or ""
                self.cat_class = d['cat_class'] or 1
                self.tags = d['tags'] or ""
            
            if "frasca" in self.type.lower():
                self.manufacturer = "Frasca"
                self.cat_class = 16
        
        self.full_clean()
        
        super(Plane, self).save(*args, **kwargs)

    def hidden_tag(self):
        if self.hidden:
            return mark_safe("<span class='remarks_tag'>[Hidden]</span>")
        else:
            return ""

    def retired_tag(self):
        if self.retired:
            return mark_safe("<span class='remarks_tag'>[Retired]</span>")
        else:
            return ""
    
    def fancy_name(self):
        ret = []
        if self.manufacturer:
            ret.append(self.manufacturer)
            
        if self.model:
            ret.append(self.model)
            
        elif self.type:
            ret.append(self.type)
            
        return " ".join(ret)
    
    def get_tags(self):
        return parse_tag_input(self.tags)

    def get_tags_quote(self):
        return ['"%s"' % t if ' ' in t else t for t in self.get_tags()]

    def is_turbine(self):
        return Plane.goon(pk=self.pk, tags__icontains="turbine") == self

    def is_hp(self):
        return Plane.goon(Q(pk=self.pk) & (Q(tags__icontains="high performance") | Q(tags__icontains="hp"))) == self
 
    def is_type_rating(self):
        return Plane.goon(pk=self.pk, tags__icontains="type rating") == self
        
    def is_complex(self):
        return Plane.goon(pk=self.pk, tags__icontains="complex") == self
    
    def is_jet(self):
        return Plane.goon(pk=self.pk, tags__icontains="jet") == self
    
    def is_tail(self):
        return Plane.goon(pk=self.pk, tags__icontains="tailwheel") == self

    #############################

    def is_multi(self):
        return self.cat_class in [2,4]
    
    def is_single(self):
        return self.cat_class in [1,3]

    def is_sea(self):
        return self.cat_class in [3,4]

    def is_mes(self):
        return self.cat_class == 4
    
    def is_sim(self):
        """ Is this plane a sim, ftd or pcatd? (cat_class greater than 15) """
        return self.cat_class >= 15

    def currencies(self):
        """
        Is the user current in this plane?
        """
        from currency.FAA import FAA_Landing, FAA_Instrument

        fake_class = None
        if self.cat_class == 6:
            fake_class = 'helicopter'
        if self.cat_class in [1,2,3,4]:
            fake_class = 'fixed_wing'

        ret = {}

        if fake_class:
            inst = FAA_Instrument(self.user, fake_class=fake_class)
            if inst.eligible():
                calc = inst.calculate()
                ret['instrument'] = calc
            
        cat_class = None
        if self.is_type_rating():
            cat_class = self.type
        elif cat_class not in (15, 16, 17, 18, 19):
            cat_class = self.cat_class

        if cat_class:
            land = FAA_Landing(self.user, item=cat_class)
            if land.eligible():
                calc = land.calculate()
                ret['landing'] = calc

        return ret





#tagging.register(Plane)


class TypeStats(models.Model):
    """
    Figures for the type pages that read every flight of a type, too slow to
    work out while a visitor waits. Filled in nightly by
    `manage.py calc_type_stats`.
    """
    type_upper = models.CharField(max_length=32, primary_key=True)
    airports = models.PositiveIntegerField(
        help_text="unique airports and navaids visited by planes of this type")
    hours = models.FloatField(null=True, help_text="total flight time logged")
    updated = models.DateTimeField(auto_now=True)

    def __str__(self):
        return "%s: %s airports, %s hours" % (self.type_upper, self.airports, self.hours)


class ModelStats(models.Model):
    """The model pages' slow figures; see TypeStats."""
    model_upper = models.CharField(max_length=32, primary_key=True)
    hours = models.FloatField(null=True, help_text="total flight time logged")
    updated = models.DateTimeField(auto_now=True)

    def __str__(self):
        return "%s: %s hours" % (self.model_upper, self.hours)
