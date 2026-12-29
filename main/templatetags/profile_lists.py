from django import template
from django.urls import NoReverseMatch, reverse
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()



@register.filter(name='list_users')
def list_users(profiles):
    "Lists all users, with an appropriate link and link color"
    
    if not profiles:
        return mark_safe("<em>None</em>")
    
    out = "" 

    for user in profiles:
        username = user['user__username']
        share = user['logbook_share']
        
        try:
            url = reverse('logbook', kwargs={"username": username}) if share else None
        except NoReverseMatch:
            # a few old usernames don't match REGEX_USERNAME
            url = None

        if url:
            out +="""<a href="%s" title="Click to see this user's logbook">%s</a>"""\
                    % (escape(url), escape(username))
               
        else:
            out += """<a title="This user does not allow others to view his/her logbook"
                         class="noshare" href="">%s</a>""" % escape(username)
        
        out += ", "

    
    ## remove the last trailing ", "
    out = out[:-2]
    
    return mark_safe(out)

###############################################################################

@register.filter(name='list_airports')
def list_airports(airports):
    
    if not airports:
        return mark_safe("<em>None</em>")
    
    out = ""
    for a in airports:
        ident = a.identifier
        url  = reverse('profile-airport', kwargs={"ident": ident})
        out += "<a href=\"%s\" title=\"%s\">%s</a>, "\
                     % (escape(url), escape(a.location_summary()), escape(ident))
        
    ## remove the last trailing ", "
    out = out[:-2]
    
    return mark_safe(out)

###############################################################################

@register.filter(name='list_tailnumbers')
def list_airports(tailnumbers):
    
    if not tailnumbers:
        return mark_safe("<em>None</em>")
    
    out = ""
    for tn in tailnumbers:
        ## hacks to deal with legacy data entered before validation was good
        tn_spaceless = tn.replace(' ','')\
                         .replace('#','')\
                         .replace('?','')\
                         .replace('\\','')\
                         .replace('/','')\
                         .replace(',','') or "None"
        try:                
            url  = reverse('profile-tailnumber', kwargs={"tn": tn_spaceless})
        except:
            url = ""
            
        out += "<a href=\"%s\">%s</a>, " % (escape(url), escape(tn))
        
    ## remove the last trailing ", "
    out = out[:-2]
    
    return mark_safe(out)

###############################################################################

@register.filter(name='list_types')
def list_types(types):
    
    if not types:
        return mark_safe("<em>None</em>")
    
    out = ""
    for ty in types:
        ty_spaceless = ty.replace(' ','')\
                         .replace('#','')\
                         .replace('?','')\
                         .replace('\\','')\
                         .replace('_','')\
                         .replace('/','')\
                         .replace(',','') or "None"
        try:
            url  = reverse('profile-type', kwargs={"ty": ty_spaceless})
        except:
            url = ""
            
        out += "<a href=\"%s\">%s</a>, " % (escape(url), escape(ty))
        
    ## remove the last trailing ", "
    out = out[:-2]
    
    return mark_safe(out)

###############################################################################

@register.filter(name='list_models')
def list_models(models):
    
    if not models:
        return mark_safe("<em>None</em>")
    
    out = ""
    for m in models:
        m_spaceless = m.replace(' ','_')\
                         .replace('#','')\
                         .replace('?','')\
                         .replace('\\','')\
                         .replace('/','')\
                         .replace(',','') or "None"
                        
        url  = reverse('profile-model', kwargs={"model": m_spaceless})
        out += "<a href=\"%s\">%s</a>, " % (escape(url), escape(m))
        
    ## remove the last trailing ", "
    out = out[:-2]
    
    return mark_safe(out)
    
###############################################################################

@register.filter(name='routebase_row')
def routebase_row(rb):
    
    # returns either the Location object, or a string representing the ident
    dest = rb.destination()
    
    ident = getattr(dest, "identifier", dest)
    
    if not rb.location or rb.custom():
        return mark_safe("<th>{0}</th><td>&nbsp;</td>".format(escape(ident)))
        
    if rb.location.loc_class == 1:   # airport
        view = "profile-airport"
        right = "<td>%s - %s</td>" %\
                 (escape(rb.location.name), escape(rb.location.location_summary()))
                 
    elif rb.location.loc_class == 2:
        view = "profile-navaid"
        right = "<td>%s</td>" % escape(rb.location.location_summary())
    
    url = reverse(view, kwargs={"ident": ident})
    out = '<th><a href="{url}">{ident}</a></th>\n'.format(url=escape(url), ident=escape(ident))
    out += right
    
    return mark_safe(out)
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    


###############################################################################

@register.filter(name='sample_note')
def sample_note(items):
    "Under a list that is a random selection (main.sampling.Sample), say so."
    if not getattr(items, 'is_sample', False):
        return ""
    from django.contrib.humanize.templatetags.humanize import intcomma
    return mark_safe(
        '<p class="sample-note"><em>Showing a random %s of %s.</em></p>'
        % (intcomma(len(items)), intcomma(items.total)))
