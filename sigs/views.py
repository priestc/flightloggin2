from main.shortcuts import render_to
from logbook.constants import FIELD_TITLES, GRAPH_FIELDS
from share.decorator import no_share

from main.table import html_table

def all_agg_checkbox(prefix=""):
    out = []
    for field in GRAPH_FIELDS:
        if field == 'total' or field == 'pic':
            sel='checked="checked"'
        else:
            sel = ""
        
        out.append(
        """<input %(sel)s type="checkbox" id="c_%(field)s">
           <label for="c_%(field)s">%(display)s</label>""" %
                {'sel': sel, 'field': field, 'display': FIELD_TITLES[field]}
        )
    
    return html_table(out, 5, "checktable")

def all_agg_radiobox(any_=False, prefix="", name='radio'):
    out = []
    
    #grab from global scope so we can add to it
    fields = list(GRAPH_FIELDS)
    
    if any_:
        fields += ['any']
    
    for field in fields:
        if field == 'any':
            sel='checked="checked"'
        else:
            sel = ""
            
        out.append(
        """<input %(sel)s type="radio" id="r_%(field)s" name="%(name)s">
           <label for="r_%(field)s">%(display)s</label>""" %
                {'name': name,
                 'sel': sel,
                 'field': field,
                 'display': FIELD_TITLES[field]}
        )
    
    return html_table(out, 5, "radiotable")

@no_share('other')
@render_to('sigs.html')
def sigs(request):
    checkbox_table = all_agg_checkbox()
    radiobox_table = all_agg_radiobox(any_=True, name='lastx')
    return locals()


def _field_name(name):
    """The sigs page used to put the checkbox/radio ids ('c_total', 'r_any')
    in the URL instead of the field names, and those URLs live on in forum
    signatures, so accept either."""
    if name[:2] in ('c_', 'r_') and name[2:] in GRAPH_FIELDS + ['any']:
        return name[2:]
    return name


@no_share('other')
def make_totals_sig(request, columns, logo, font, size=12):
    from django.http import Http404
    from .classes import TotalsSig
    columns = [_field_name(c) for c in columns.split('-')]
    bad = [c for c in columns if c not in GRAPH_FIELDS]
    if bad:
        raise Http404("Unknown sig field: %s" % ", ".join(bad))
    
    sig = TotalsSig(request.display_user,
                    columns=columns,
                    font=font,
                    logo=logo,
                    size=size)
    
    from django.http import HttpResponse
    response = HttpResponse(content_type="image/png")
    sig.output().save(response, "png")
    return response

@no_share('other')
def make_days_since_sig(request, mode, font, size=12):
    from django.http import Http404
    from .classes import DaysSinceSig
    mode = _field_name(mode)
    if mode not in GRAPH_FIELDS + ['any']:
        raise Http404("Unknown sig field: %s" % mode)
    
    sig = DaysSinceSig(request.display_user,
                       mode=mode,
                       font=font,
                       size=size)
    
    from django.http import HttpResponse
    response = HttpResponse(content_type="image/png")
    sig.output().save(response, "png")
    return response
