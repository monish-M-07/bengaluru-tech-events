from datetime import datetime
from .models import UserProfile


def auth_roles(request):
    # Track session visit counter and last activity
    visit_count = request.session.get('visit_count', 0)
    visit_count += 1
    request.session['visit_count'] = visit_count
    request.session['last_activity'] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Read Cookies
    theme = request.COOKIES.get('theme', 'light')
    preferred_category = request.COOKIES.get('preferred_category', 'all')
    last_page = request.COOKIES.get('last_page', '')

    # Read Session Information
    session_key = request.session.session_key
    search_history = request.session.get('search_history', [])
    login_time = request.session.get('login_time', '')

    context = {
        'theme': theme,
        'preferred_category': preferred_category,
        'last_page': last_page,
        'session_visit_count': visit_count,
        'session_key': session_key,
        'session_search_history': search_history,
        'session_login_time': login_time,
        'session_last_activity': request.session.get('last_activity'),
    }

    if not request.user.is_authenticated:
        context.update({
            'user_role': None,
            'user_role_display': None,
            'is_admin': False,
            'is_organizer': False,
            'is_attendee': False,
            'can_manage_events': False,
        })
        return context

    profile, _ = UserProfile.objects.get_or_create(
        user=request.user,
        defaults={'role': UserProfile.ROLE_ADMIN if request.user.is_superuser else UserProfile.ROLE_ATTENDEE}
    )

    if request.user.is_superuser and profile.role != UserProfile.ROLE_ADMIN:
        profile.role = UserProfile.ROLE_ADMIN
        profile.save()

    role = profile.role
    is_admin = (role == UserProfile.ROLE_ADMIN) or request.user.is_superuser
    is_organizer = (role == UserProfile.ROLE_ORGANIZER)
    is_attendee = (role == UserProfile.ROLE_ATTENDEE)
    can_manage_events = is_admin or is_organizer

    context.update({
        'user_role': role,
        'user_role_display': profile.get_role_display(),
        'user_profile': profile,
        'user_avatar_url': profile.avatar_url,
        'is_admin': is_admin,
        'is_organizer': is_organizer,
        'is_attendee': is_attendee,
        'can_manage_events': can_manage_events,
    })

    return context
