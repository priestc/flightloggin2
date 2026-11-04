from django.db.models import Manager


class QuerySetMixin(object):
    def get_queryset(self):
        return self.model.QuerySet(self.model, using=self._db)

    def __getattr__(self, name):
        if name.startswith('_'):
            raise AttributeError(name)
        return getattr(self.get_queryset(), name)


class QuerySetManager(QuerySetMixin, Manager):
    pass


# GeoManager was removed in Django 2.0; spatial lookups work on any manager.
GeoQuerySetManager = QuerySetManager
