from datetime import date, timedelta
from typing import Tuple

from django.utils import timezone

from djangoapp.models import Event
from ..schemas import NormalizedEventData
from ..utils.url_utils import is_safe_public_url


GARBAGE_TITLES = {
    'home', 'events', 'login', 'sign in', 'sign up', 'register', 'search',
    'privacy policy', 'terms of service', 'about us', 'contact', 'menu', 'untitled',
}


def validate_normalized_event(item: NormalizedEventData) -> Tuple[bool, str]:
    """Verify mandatory domain, date window, URL safety, and anti-boilerplate checks prior to storage."""
    title_clean = item.event_name.strip().lower()
    if len(title_clean) < 4 or title_clean in GARBAGE_TITLES:
        return False, f"Invalid or generic title '{item.event_name}'"

    if not item.original_source_url:
        return False, 'Missing original_source_url'

    safe_src, reason = is_safe_public_url(item.original_source_url)
    if not safe_src:
        return False, f"Unsafe original_source_url: {reason}"

    if item.registration_url:
        safe_reg, reg_reason = is_safe_public_url(item.registration_url)
        if not safe_reg:
            return False, f"Unsafe registration_url: {reg_reason}"

    today = timezone.localdate()
    if item.date < date(2024, 1, 1) or item.date > (today + timedelta(days=730)):
        return False, f"Date '{item.date}' outside acceptable discovery window"

    if item.category not in dict(Event.CATEGORY_CHOICES):
        return False, f"Unsupported category '{item.category}'"

    return True, ''
