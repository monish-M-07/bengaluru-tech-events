from functools import wraps
from django.shortcuts import redirect
from django.contrib import messages
from .models import UserProfile


def role_required(allowed_roles=None):
    if allowed_roles is None:
        allowed_roles = []

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if not request.user.is_authenticated:
                messages.warning(request, "Please log in to access this page.")
                return redirect(f"/login/?next={request.path}")

            # Superusers always have full access
            if request.user.is_superuser:
                return view_func(request, *args, **kwargs)

            profile, _ = UserProfile.objects.get_or_create(
                user=request.user,
                defaults={'role': UserProfile.ROLE_ADMIN if request.user.is_superuser else UserProfile.ROLE_ATTENDEE}
            )

            if profile.role in allowed_roles:
                return view_func(request, *args, **kwargs)

            messages.error(
                request,
                f"Access denied! Your role '{profile.get_role_display()}' does not have permission to access this page."
            )
            return redirect('home')

        return _wrapped_view
    return decorator

