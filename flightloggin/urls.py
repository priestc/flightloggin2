from django.conf import settings
from django.contrib import admin
from django.contrib.sitemaps import views as sitemap_views
from django.urls import include, path, re_path
from django.views.generic.base import RedirectView, TemplateView

from airport import views as airport_views
from auto8710 import views as auto8710_views
from backup import views as backup_views
from badges import views as badges_views
from currency import views as currency_views
from graphs import views as graphs_views
from logbook import views as logbook_views
from main import views as main_views
from manage import views as manage_views
from maps import states_views
from maps import views as maps_views
from milestones import views as milestones_views
from pdf import views as pdf_views
from profile import views as profile_views
from records import views as records_views
from route import views as route_views
from sigs import views as sigs_views
from site_stats import views as site_stats_views

from airport.sitemaps import LocationSitemap
from plane.sitemaps import ModelSitemap, TailnumberSitemap, TypeSitemap
from route.sitemaps import RouteSitemap

U = settings.REGEX_USERNAME

handler500 = "main.views.handler500"

sitemaps = {
    'tailnumber': TailnumberSitemap,
    'type': TypeSitemap,
    'route': RouteSitemap,
    'model': ModelSitemap,
    'location': LocationSitemap,
}

## all views get `shared` and `display_user`
## variables from `username` via ShareMiddleware

urlpatterns = [
    re_path(r'', include('landingpage.urls')),
    re_path(r'landingpage', RedirectView.as_view(url='/')),
    path('forum/', include('forum.urls')),
    re_path(r'^planes/', include('plane.urls')),
    re_path(r'^histogram/', include('histogram.urls')),
    re_path(r'^kml/', include('maps.kml_urls')),

    re_path(r'^search/locations\.html$', airport_views.search_airport),
    re_path(r'^help$', main_views.help, name="help"),
    re_path(r'^privacy_policy$', TemplateView.as_view(template_name='privacy.html'), name="privacy"),

    re_path(r'^sitemap\.xml$', sitemap_views.index,
            {'sitemaps': sitemaps, 'sitemap_url_name': 'sitemap-section'}),
    re_path(r'^sitemap-(?P<section>.+)\.xml$', sitemap_views.sitemap,
            {'sitemaps': sitemaps}, name='sitemap-section'),
    re_path(r'^robots\.txt$', main_views.robots),
    re_path(r'^ads\.txt$', main_views.ads_txt),

    re_path(r'^$', RedirectView.as_view(url='/landingpage'), name="root"),

    ############################ graphs

    re_path(
        r'^(?P<username>%s)/linegraph/' % U +
        r'(?P<columns>[\w\-]+)/' +
        r'((?P<dates>\d{4}.\d{1,2}.\d{1,2}-\d{4}.\d{1,2}.\d{1,2})/)?' +
        r'(?P<rate>(rate|norate)?)' +
        r'(?P<spikes>(-spikes|-nospikes)?)' +
        r'.(?P<ext>(png|svg))$',
        # username/linegraph/(columns)/(dates) or (all).extension
        graphs_views.linegraph_image,
    ),
    re_path(
        r'^(?P<username>%s)/bargraph/' % U +
        r'(?P<column>[\w]+)/' +
        r'(?P<func>[\w]+)/' +
        r'by-(?P<agg>[\w]+)' +
        r'.png$',
        # username/bargraph/(column)/(func)/by-(agg).png
        graphs_views.bargraph_image,
    ),

    ################################## sigs

    re_path(
        r'^(?P<username>%s)/(?P<logo>(logo|nologo))-sigs/' % U +
        r'(?P<font>\w+)-(?P<size>\d{1,2})/(?P<columns>[\w\-]+)\.png',
        sigs_views.make_totals_sig,
    ),
    re_path(
        r'^(?P<username>%s)/ds-sigs/' % U +
        r'(?P<font>\w+)-(?P<size>\d{1,2})/(?P<mode>[\w]+)\.png',
        sigs_views.make_days_since_sig,
    ),

    ################################ admin

    path('admin/', admin.site.urls),

    ############################ main site

    re_path(r'^logout/$', main_views.logout_view, name="logout"),
    re_path(r'^change_email\.html$', backup_views.change_email, name="change_email"),
    re_path(r'^(?P<userid>\d+)_remove_email\.html$', backup_views.submit_change, name="submit_change_email"),
    re_path(r'^news/?$', main_views.news, name="news"),

    re_path(r'^site_stats/?$', site_stats_views.site_stats, name="site_stats"),
    re_path(r'^stats_graph/(?P<item>[\w_]+)\.(?P<ext>(png|svg))$', site_stats_views.stats_graph, name="stats_graph"),

    re_path(r'^(?P<username>%s)/email-backup.html$' % U, backup_views.emailbackup, name="email-backup"),

    re_path(r'^route/(?P<r>[\w-]+)$', route_views.route_profile, name="profile-route"),
    re_path(r'^navaid/(?P<ident>[A-Z0-9]+)$', airport_views.airport_profile, {"navaid": True}, name="profile-navaid"),
    re_path(r'^airport/(?P<ident>[A-Z0-9-_]+)$', airport_views.airport_profile, {"navaid": False}, name="profile-airport"),
    re_path(r'^location/(?P<ident>[A-Z0-9-]+)$', airport_views.location_redirect, name="profile-location"),

    #### temporary redirects from the old URL scheme
    re_path(r'^location-(?P<ident>[A-Z0-9-]+)(\.html)?$', main_views.temp_redirect),
    re_path(r'^airport-(?P<ident>[A-Z0-9-]+)(\.html)?$', main_views.temp_redirect),
    re_path(r'^navaid-(?P<ident>[A-Z0-9-]+)(\.html)?$', main_views.temp_redirect),
    re_path(r'^model(-|/)(?P<ident>[A-Z0-9-]+)(\.html)?$', main_views.temp_redirect),
    re_path(r'^type(-|/)(?P<ident>[A-Z0-9-]+)(\.html)?$', main_views.temp_redirect),
    re_path(r'^tailnumber(-|/)(?P<ident>[A-Z0-9-]+)(\.html)?$', main_views.temp_redirect),
    re_path(r'^route-(?P<ident>[A-Z0-9-]+)(\.html)?$', main_views.temp_redirect),

    re_path(r'^badges/(?P<username>%s)$' % U, badges_views.badges, name="badges"),
    re_path(r'^8710/(?P<username>%s)$' % U, auto8710_views.auto8710, name="est"),
    re_path(r'^preferences/(?P<username>%s)$' % U, profile_views.profile, name="profile"),
    re_path(r'^import/(?P<username>%s)$' % U, manage_views.import_v, name="import"),
    re_path(r'^export/(?P<username>%s)$' % U, manage_views.export, name="export"),
    re_path(r'^records/(?P<username>%s)$' % U, records_views.records, name="records"),
    re_path(r'^events/(?P<username>%s)$' % U, records_views.events, name="events"),
    re_path(r'^linegraphs/(?P<username>%s)$' % U, graphs_views.linegraphs, name="linegraphs"),
    re_path(r'^bargraphs/(?P<username>%s)$' % U, graphs_views.bargraphs, name="bargraphs"),
    re_path(r'^maps/(?P<username>%s)$' % U, maps_views.maps, name="maps"),
    re_path(r'^sigs/(?P<username>%s)$' % U, sigs_views.sigs, name="sigs"),
    re_path(r'^print/(?P<username>%s)\.pdf$' % U, pdf_views.pdf, name="pdf"),
    re_path(r'^states/(?P<username>%s)$' % U, TemplateView.as_view(template_name="states.html"), name="states"),
    re_path(r'^countries/(?P<username>%s)$' % U, TemplateView.as_view(template_name="countries.html"), name="countries"),
    re_path(r'^states_data/(?P<username>%s)/(?P<type_>(unique|landings)+)\.json$' % U,
            states_views.states_data, name="state-data"),
    re_path(r'^countries_data/(?P<username>\w+)/(?P<type_>(unique|landings)+)\.json$',
            states_views.countries_data, name="country-data"),
    re_path(r'^milestones/(?P<username>%s)$' % U, milestones_views.milestones, name="milestones"),
    re_path(r'^smallbar/(?P<val>\d+(\.\d+)?)--(?P<max_val>\d+(\.\d+)?)\.png$', milestones_views.smallbar, name='smallbar'),
    re_path(r'^currency/(?P<username>%s)$' % U, currency_views.currency, name="currency"),
    re_path(r'^locations/(?P<username>%s)$' % U, records_views.locations, name="locations"),
    re_path(r'^backup/(?P<username>%s)$' % U, backup_views.backup, name="backup"),
    re_path(r'^massentry/(?P<username>%s)$' % U, logbook_views.mass_entry, name="mass-entry"),
    re_path(r'^massedit-page-(?P<page>\d+)/(?P<username>%s)$' % U, logbook_views.mass_edit, name="mass-edit"),

    ###########################################################################

    re_path(r'logbook$', logbook_views.root_logbook),
    re_path(r'^logbook/(?P<username>%s)$' % U, logbook_views.root_logbook, name="logbook"),
    re_path(r'^mobile/(?P<username>%s)$' % U, logbook_views.mobile_new_flight, name="mobile"),
    re_path(r'^logbook-page-(?P<page>\d+)/(?P<username>%s)' % U, logbook_views.logbook, name="logbook-page"),
    re_path(r'^edit_flight-(?P<page>\d+)/(?P<username>%s)$' % U, logbook_views.edit_flight, name="edit_flight"),
    re_path(r'^new_flight-(?P<page>\d+)/(?P<username>%s)$' % U, logbook_views.new_flight, name="new_flight"),
    re_path(r'^delete_flight-(?P<page>\d+)/(?P<username>%s)$' % U, logbook_views.delete_flight, name="delete_flight"),
    re_path(r'^nearby_airports.json$', airport_views.nearby_airports, name="nearby_airports"),

    ###########################################################################

    re_path(r'.html$', main_views.remove_html_redirection),
]
