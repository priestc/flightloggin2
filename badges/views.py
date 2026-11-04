from .models import AwardedBadge
from main.shortcuts import render_to

@render_to('badges.html')
def badges(request):
    badges = AwardedBadge.objects.filter(user=request.display_user)\
    						     .order_by('-awarded_flight__date')
    return locals()