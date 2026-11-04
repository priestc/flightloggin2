from django.db.models import Model, Manager
from django.db.models.query import QuerySet

from .mixins import UserMixin, GoonMixin


class ManagerMixin(object):
    def __init__(self, qs_class=None, name=None):
        """
        Passed in should be a class descended from QuerySet. If that qs_class
        attribute is left blank, then a name must be passed in, which the
        default QuerySet class will be renamed to
        """
        
        super().__init__()
        
        if not qs_class:
            qs_class = self.qs
            
        self.queryset_class = qs_class
        
        if name:
            self.queryset_class.__name__ = name
        
    def get_queryset(self):
        return self.queryset_class(self.model, using=self._db)

    def __getattr__(self, attr):
        # Only called for attributes not found normally; forward public
        # names to the queryset. Private names must fail fast so copy(),
        # pickling and Django's manager introspection don't recurse.
        if attr.startswith('_') or attr == 'queryset_class':
            raise AttributeError(attr)
        return getattr(self.get_queryset(), attr)

    def deconstruct(self):
        # Custom managers here are never used in migrations.
        return (False, 'django.db.models.Manager', None, (), {})
                 
###################################################
        
class EnhancedQuerySet(QuerySet, UserMixin):
    pass

# GeoQuerySet was removed in Django 2.0; spatial lookups work on any queryset.
EnhancedGeoQuerySet = EnhancedQuerySet

###################################################

class QuerySetManager(ManagerMixin, Manager):
    qs = EnhancedQuerySet

class GeoQuerySetManager(ManagerMixin, Manager):
    qs = EnhancedGeoQuerySet

###################################################
   
class EnhancedModel(Model, GoonMixin):
    class Meta:
        abstract = True
