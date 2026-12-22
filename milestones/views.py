from django.http import Http404
from main.shortcuts import render_to
from share.decorator import no_share

from logbook.models import Flight
from .calculations import *

@no_share('other')
@render_to('milestones.html')
def milestones(request):

    u = request.display_user
    
    part135 =   Part135_IFR(u)
    part135v =  Part135_VFR(u)
    atp =       ATP(u)
    private =   Part61_Private(u)
    comm =      Part61_SE_Commercial(u)

    currencies = [private, comm, part135v, part135, atp]
    
    del u   
    
    return locals()

def smallbar(request, val, max_val):
    """
    Returns a small progress bar for use in the milestones app
    """
    
    from .small_progress_bar import SmallProgressBar
    if not float(max_val):
        raise Http404("a progress bar needs a maximum above 0")
    return SmallProgressBar(float(val), float(max_val)).as_png()
