import os
from datetime import datetime, time as dt_time, timedelta
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.http import FileResponse, Http404
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils import timezone
from .models import (
    Event,
    EventRegistration,
    EventReview,
    ExtractionFailure,
    ModelExecutionLog,
    ScrapingRun,
    ScrapingSource,
    SourceEvent,
    UploadedFile,
    UserProfile,
)
from .forms import AdminProfileImageUploadForm, EventForm, ProfileImageForm
from .decorators import role_required
from .scraping.ai.semantic_search import rank_events_semantically
from .scraping.core.orchestrator import ScraperOrchestrator
from .scraping.utils.url_utils import canonicalize_url, url_sha256


# ==========================================
# PUBLIC / PROTECTED CORE PAGES
# ==========================================

def _active_upcoming_events():
    """Return published events that have not already finished (date/time aware in local timezone)."""
    now_local = timezone.localtime()
    today = now_local.date()
    now_time = now_local.time()
    grace_time = (now_local - timedelta(hours=3)).time() if now_local.hour >= 3 else dt_time(0, 0)

    today_active = Q(date=today) & (
        Q(end_time__gte=now_time)
        | (Q(end_time__isnull=True) & (Q(time__isnull=True) | Q(time_known=False) | Q(time__gte=grace_time)))
    )
    return Event.objects.filter(status=Event.STATUS_PUBLISHED).filter(Q(date__gt=today) | today_active)


def _is_event_finished(event: Event) -> bool:
    if event.status == Event.STATUS_EXPIRED:
        return True
    now_local = timezone.localtime()
    today = now_local.date()
    if event.date < today:
        return True
    if event.date == today:
        now_time = now_local.time()
        if event.end_time and event.end_time < now_time:
            return True
        if event.end_time is None and event.time_known and event.time:
            grace_time = (now_local - timedelta(hours=3)).time() if now_local.hour >= 3 else dt_time(0, 0)
            if event.time < grace_time:
                return True
    return False


def _get_category_counts():
    all_events = _active_upcoming_events()
    counts = {'all': all_events.count()}
    for key, label in Event.CATEGORY_CHOICES:
        counts[key] = all_events.filter(category=key).count()
    return counts


@login_required
def home(request):
    published_qs = _active_upcoming_events()
    total_events = published_qs.count()
    total_files = UploadedFile.objects.count()
    active_category = request.GET.get('category', '').strip()
    upcoming_events = published_qs.order_by('date', 'time')
    if active_category and active_category != 'all':
        upcoming_events = upcoming_events.filter(category=active_category)
    return render(request, "djangoapp/index1.html", {
        "total_events": total_events,
        "total_files": total_files,
        "recent_events": upcoming_events,
        "table_events": published_qs.order_by('date', 'time')[:10],
        "active_category": active_category or 'all',
        "categories": Event.CATEGORY_CHOICES,
        "category_counts": _get_category_counts(),
    })


@login_required
def events(request):
    active_category = request.GET.get('category', '').strip()
    events_list = _active_upcoming_events().order_by('date', 'time')
    if active_category and active_category != 'all':
        events_list = events_list.filter(category=active_category)
    return render(request, "djangoapp/events.html", {
        "db_events": events_list,
        "active_category": active_category or 'all',
        "categories": Event.CATEGORY_CHOICES,
        "category_counts": _get_category_counts(),
    })


@login_required
def event_detail(request, id):
    event = get_object_or_404(Event, id=id)
    return render(request, "djangoapp/event_detail.html", {
        "event": event,
        "is_finished": _is_event_finished(event),
    })


@login_required
def toggle_rsvp(request, id):
    event = get_object_or_404(Event, id=id)
    messages.info(
        request,
        f"Registration for '{event.event_name}' is handled directly on the organizer's official website.",
    )
    return redirect('event_detail', id=id)


@login_required
def search(request):
    keyword = request.GET.get('query', '').strip() or request.GET.get('keyword', '').strip()
    category = request.GET.get('category', '').strip()
    location = request.GET.get('location', '').strip()
    date_str = request.GET.get('date', '').strip()

    has_search = bool(keyword or (category and category != 'all') or location or date_str)
    results = None

    if has_search:
        results = _active_upcoming_events().order_by('date', 'time')
        if keyword:
            keyword_qs = results.filter(
                Q(event_name__icontains=keyword)
                | Q(location__icontains=keyword)
                | Q(venue__icontains=keyword)
                | Q(source__icontains=keyword)
                | Q(organizer__icontains=keyword)
                | Q(subcategory__icontains=keyword)
                | Q(description__icontains=keyword)
            )
            matched_ids = set(keyword_qs.values_list('id', flat=True))
            semantic_hits = rank_events_semantically(keyword, results, min_score=0.14)
            matched_ids.update(ev.id for ev, _score in semantic_hits[:20])
            results = results.filter(id__in=matched_ids)
        if category and category != 'all':
            if category == 'ai':
                results = results.filter(Q(category=Event.CATEGORY_AI) | Q(event_name__icontains='AI'))
            elif category == 'ml':
                results = results.filter(
                    Q(event_name__icontains='Machine Learning')
                    | Q(subcategory__icontains='ML')
                    | Q(description__icontains='machine learning')
                )
            elif category == 'data-science':
                results = results.filter(Q(category=Event.CATEGORY_DATA) | Q(event_name__icontains='Data'))
            elif category in dict(Event.CATEGORY_CHOICES):
                results = results.filter(category=category)
            else:
                results = results.filter(Q(event_name__icontains=category) | Q(subcategory__icontains=category))
        if location:
            results = results.filter(Q(location__icontains=location) | Q(venue__icontains=location))
        if date_str:
            results = results.filter(date=date_str)

        search_label = keyword or location or (category if category and category != 'all' else '') or date_str
        if search_label:
            history = request.session.get('search_history', [])
            if search_label not in history:
                history.insert(0, search_label)
                request.session['search_history'] = history[:5]
                request.session.modified = True

    return render(request, "djangoapp/search.html", {
        'search_query': keyword,
        'selected_category': category,
        'selected_location': location,
        'selected_date': date_str,
        'search_results': results,
        'search_history': request.session.get('search_history', [])
    })


# ==========================================
# AUTHENTICATION VIEWS
# ==========================================

def signup_view(request):
    if request.user.is_authenticated:
        if request.user.is_superuser or (hasattr(request.user, 'profile') and request.user.profile.role in [UserProfile.ROLE_ADMIN, UserProfile.ROLE_ORGANIZER]):
            return redirect('event_crud')
        return redirect('home')

    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        email = request.POST.get('email', '').strip()
        password = request.POST.get('password', '')
        confirm_password = request.POST.get('confirm_password', '')

        # Public signups are always standard Users (Attendee); only superusers have Admin access
        role = UserProfile.ROLE_ATTENDEE

        # Validation
        if not username or not password:
            messages.error(request, "Username and password are required.")
            return render(request, 'djangoapp/signup.html', {
                'username': username,
                'email': email,
                'role': role,
            })

        if password != confirm_password:
            messages.error(request, "Passwords do not match.")
            return render(request, 'djangoapp/signup.html', {
                'username': username,
                'email': email,
                'role': role,
            })

        if len(password) < 6:
            messages.error(request, "Password must be at least 6 characters long.")
            return render(request, 'djangoapp/signup.html', {
                'username': username,
                'email': email,
                'role': role,
            })

        if User.objects.filter(username=username).exists():
            messages.error(request, f"Username '{username}' is already taken.")
            return render(request, 'djangoapp/signup.html', {
                'username': username,
                'email': email,
                'role': role,
            })

        # Create user & assign Attendee role
        user = User.objects.create_user(username=username, email=email, password=password)

        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.role = UserProfile.ROLE_ATTENDEE
        profile.save()

        login(request, user)
        messages.success(request, f"Welcome, {username}! Your account has been created as a User ({profile.get_role_display()}).")

        return redirect('home')

    return render(request, 'djangoapp/signup.html')


def login_view(request):
    if request.user.is_authenticated:
        if request.user.is_superuser or (hasattr(request.user, 'profile') and request.user.profile.role in [UserProfile.ROLE_ADMIN, UserProfile.ROLE_ORGANIZER]):
            return redirect('event_crud')
        return redirect('home')

    next_url = request.GET.get('next') or request.POST.get('next', '')

    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')

        user = authenticate(request, username=username, password=password)

        if user is not None:
            login(request, user)
            request.session['login_time'] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            profile, _ = UserProfile.objects.get_or_create(
                user=user,
                defaults={'role': UserProfile.ROLE_ADMIN if user.is_superuser else UserProfile.ROLE_ATTENDEE}
            )
            role_display = "Admin" if user.is_superuser else profile.get_role_display()
            messages.success(request, f"Welcome back, {user.username}! Logged in as {role_display}.")

            # If user is Admin or Organizer, take them directly to the Admin CRUD operations page!
            if user.is_superuser or profile.role in [UserProfile.ROLE_ADMIN, UserProfile.ROLE_ORGANIZER]:
                return redirect('event_crud')

            # Otherwise (Attendee / normal user), go to intended page or Home
            if next_url and next_url not in ['/', '/login/', '/signup/']:
                return redirect(next_url)
            return redirect('home')
        else:
            messages.error(request, "Invalid username or password. Please try again.")

    return render(request, 'djangoapp/login.html', {'next': next_url})


def logout_view(request):
    logout(request)
    messages.success(request, "You have been logged out successfully.")
    return redirect('login')


# ==========================================
# EVENT MANAGEMENT (ROLE-BASED CRUD)
# ==========================================

# READ (Admin & Organizer)
@role_required(allowed_roles=[UserProfile.ROLE_ADMIN, UserProfile.ROLE_ORGANIZER])
def event_crud(request):
    events_list = Event.objects.all().order_by('-date')
    form = EventForm()
    return render(request, 'djangoapp/event_crud.html', {'events': events_list, 'form': form})


# CREATE (Admin & Organizer)
@role_required(allowed_roles=[UserProfile.ROLE_ADMIN, UserProfile.ROLE_ORGANIZER])
def add_event(request):
    if request.method == 'POST':
        post_data = request.POST.copy()
        if not post_data.get('category'):
            post_data['category'] = Event.CATEGORY_MEETUP

        form = EventForm(post_data)
        if form.is_valid():
            event = form.save(commit=False)
            orig_url = canonicalize_url(event.original_source_url or '')
            reg_url = canonicalize_url(event.registration_url or '')
            event.original_source_url = orig_url
            event.registration_url = reg_url or orig_url
            event.url_hash = url_sha256(orig_url) if orig_url else ''
            event.time_known = bool(event.time)
            event.event_origin = Event.ORIGIN_MANUAL
            event.extraction_method = 'manual'
            event.verification_status = Event.VERIFICATION_VERIFIED
            event.status = Event.STATUS_PUBLISHED
            event.created_by = request.user
            event.last_modified_by = request.user
            event.save()
            messages.success(request, "Event published successfully!")
            return redirect('event_crud')

        messages.error(request, "Could not publish event. Please fix the highlighted errors below.")
        events_list = Event.objects.all().order_by('-date')
        return render(request, 'djangoapp/event_crud.html', {'events': events_list, 'form': form})

    return redirect('event_crud')


# UPDATE (Admin & Organizer)
@role_required(allowed_roles=[UserProfile.ROLE_ADMIN, UserProfile.ROLE_ORGANIZER])
def update_event(request, id):
    event = get_object_or_404(Event, id=id)

    if request.method == 'POST':
        post_data = request.POST.copy()
        if not post_data.get('category'):
            post_data['category'] = event.category

        # Snapshot prior values before form binding modifies the instance
        prior_values = {
            field: getattr(event, field)
            for field in (
                'event_name', 'category', 'date', 'time', 'location',
                'venue', 'source', 'organizer', 'original_source_url',
                'registration_url', 'description',
            )
        }

        form = EventForm(post_data, instance=event)
        if form.is_valid():
            updated = form.save(commit=False)
            updated.original_source_url = canonicalize_url(updated.original_source_url or '')
            updated.registration_url = canonicalize_url(updated.registration_url or '')
            updated.url_hash = url_sha256(updated.original_source_url) if updated.original_source_url else ''
            updated.time_known = bool(updated.time)

            tracked_changes = [
                field for field, old_val in prior_values.items()
                if getattr(updated, field) != old_val
            ]
            if tracked_changes:
                updated.mark_fields_manually_edited(tracked_changes)
            updated.last_modified_by = request.user
            updated.save()

            messages.success(request, f"Event '{updated.event_name}' updated successfully!")
            return redirect('event_crud')

        messages.error(request, "Could not update event. Please fix the errors highlighted below.")
        return render(request, 'djangoapp/edit_event.html', {'event': event, 'form': form})

    form = EventForm(instance=event)
    return render(request, 'djangoapp/edit_event.html', {'event': event, 'form': form})


# DELETE (Admin & Organizer)
@role_required(allowed_roles=[UserProfile.ROLE_ADMIN, UserProfile.ROLE_ORGANIZER])
def delete_event(request, id):
    event = get_object_or_404(Event, id=id)

    if request.method == 'POST':
        name = event.event_name
        event.delete()
        messages.success(request, f"Event '{name}' deleted successfully.")

    return redirect('event_crud')



# ==========================================
# FILE UPLOAD & DOWNLOAD SYSTEM
# ==========================================

@role_required(allowed_roles=[UserProfile.ROLE_ADMIN])
def file_list(request):
    files = UploadedFile.objects.all().order_by('-uploaded_at')

    # Calculate total size
    total_bytes = 0
    for f in files:
        try:
            if f.file and os.path.isfile(f.file.path):
                total_bytes += f.file.size
        except Exception:
            pass

    if total_bytes < 1024 * 1024:
        total_storage = f"{total_bytes / 1024:.1f} KB"
    else:
        total_storage = f"{total_bytes / (1024 * 1024):.2f} MB"

    return render(request, 'djangoapp/files.html', {
        'files': files,
        'total_files': files.count(),
        'total_storage': total_storage,
    })


@role_required(allowed_roles=[UserProfile.ROLE_ADMIN])
def upload_file(request):
    if request.method == 'POST':
        uploaded = request.FILES.get('file')

        if not uploaded:
            messages.error(request, "Please choose a file to upload.")
            return redirect('file_list')

        # Limit file size to 50MB
        max_size = 50 * 1024 * 1024
        if uploaded.size > max_size:
            messages.error(request, "File exceeds maximum allowed size of 50 MB.")
            return redirect('file_list')

        title = request.POST.get('title', '').strip()
        if not title:
            title = uploaded.name

        description = request.POST.get('description', '').strip()

        file_record = UploadedFile.objects.create(
            title=title,
            description=description,
            file=uploaded,
            uploaded_by=request.user,
        )

        messages.success(request, f"File '{file_record.filename}' uploaded successfully!")
        return redirect('file_list')

    return redirect('file_list')


@role_required(allowed_roles=[UserProfile.ROLE_ADMIN])
def download_file(request, file_id):
    file_obj = get_object_or_404(UploadedFile, id=file_id)

    if not file_obj.file or not os.path.exists(file_obj.file.path):
        messages.error(request, "Sorry, this file could not be found on server storage.")
        return redirect('file_list')

    # Stream file to browser as an attachment download
    return FileResponse(
        file_obj.file.open('rb'),
        as_attachment=True,
        filename=file_obj.filename,
    )


@role_required(allowed_roles=[UserProfile.ROLE_ADMIN])
def delete_uploaded_file(request, file_id):
    file_obj = get_object_or_404(UploadedFile, id=file_id)

    # Permission check: Admin, Organizer, or the user who uploaded the file
    is_staff_or_admin = request.user.is_superuser or (
        hasattr(request.user, 'profile') and request.user.profile.role in [UserProfile.ROLE_ADMIN, UserProfile.ROLE_ORGANIZER]
    )
    is_owner = (file_obj.uploaded_by == request.user)

    if not (is_staff_or_admin or is_owner):
        messages.error(request, "Access Denied: You do not have permission to delete this file.")
        return redirect('file_list')

    if request.method == 'POST':
        name = file_obj.title
        file_path = file_obj.file.path if (file_obj.file and hasattr(file_obj.file, 'path')) else None
        if file_obj.file:
            file_obj.file.close()
        file_obj.delete()
        if file_path and os.path.isfile(file_path):
            try:
                os.remove(file_path)
            except Exception:
                pass
        messages.success(request, f"File '{name}' deleted successfully.")

    return redirect('file_list')



# ==========================================
# SESSION & COOKIES MANAGEMENT
# ==========================================

@role_required(allowed_roles=[UserProfile.ROLE_ADMIN])
def session_dashboard(request):
    """
    Dedicated dashboard displaying current session and cookie values,
    and providing actions to manage, inspect, or clear them.
    """
    # Session Details
    session_key = request.session.session_key
    try:
        expiry_date = request.session.get_expiry_date().strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        expiry_date = "N/A"

    visit_count = request.session.get('visit_count', 0)
    login_time = request.session.get('login_time', 'N/A')
    last_activity = request.session.get('last_activity', 'N/A')
    search_history = request.session.get('search_history', [])

    # Cookie Details
    theme = request.COOKIES.get('theme', 'light')
    preferred_category = request.COOKIES.get('preferred_category', 'all')
    raw_cookies = dict(request.COOKIES)

    return render(request, 'djangoapp/session_info.html', {
        'session_key': session_key,
        'session_expiry': expiry_date,
        'session_visit_count': visit_count,
        'session_login_time': login_time,
        'session_last_activity': last_activity,
        'search_history': search_history,
        'active_theme': theme,
        'preferred_category': preferred_category,
        'raw_cookies': raw_cookies,
    })


@role_required(allowed_roles=[UserProfile.ROLE_ADMIN])
def update_preferences(request):
    """
    Sets custom cookies (Theme and Preferred Category) on the HTTP response.
    Demonstrates response.set_cookie().
    """
    if request.method == 'POST':
        theme = request.POST.get('theme', 'light')
        preferred_category = request.POST.get('preferred_category', 'all')

        response = redirect('session_dashboard')

        # Set cookies (valid for 30 days)
        response.set_cookie('theme', theme, max_age=30 * 24 * 3600, samesite='Lax')
        response.set_cookie('preferred_category', preferred_category, max_age=30 * 24 * 3600, samesite='Lax')

        messages.success(request, f"Preferences saved! Theme set to '{theme.title()}' and Category to '{preferred_category.title()}'.")
        return response

    return redirect('session_dashboard')


@role_required(allowed_roles=[UserProfile.ROLE_ADMIN])
def reset_visit_counter(request):
    """
    Resets the session-based visit counter to zero.
    Demonstrates modifying session dictionary.
    """
    request.session['visit_count'] = 0
    request.session.modified = True
    messages.success(request, "Session visit counter has been reset to 0.")
    return redirect('session_dashboard')


@role_required(allowed_roles=[UserProfile.ROLE_ADMIN])
def clear_session_data(request):
    """
    Clears session data using request.session.flush() and regenerates session key.
    Demonstrates session termination / reset.
    """
    user_id = request.user.id
    request.session.flush()

    # Re-login the user to keep the authenticated state while giving a brand new session
    if user_id:
        user = User.objects.get(id=user_id)
        login(request, user)
        request.session['login_time'] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    messages.success(request, "Session data flushed and a new Session ID has been generated!")
    return redirect('session_dashboard')


@role_required(allowed_roles=[UserProfile.ROLE_ADMIN])
def clear_cookies(request):
    """
    Deletes custom cookies from the client browser.
    Demonstrates response.delete_cookie().
    """
    response = redirect('session_dashboard')
    response.delete_cookie('theme')
    response.delete_cookie('preferred_category')
    response.delete_cookie('last_page')

    messages.success(request, "Custom user cookies ('theme', 'preferred_category', 'last_page') have been deleted.")
    return response


# ==========================================
# AUTOMATED SCRAPING & INTELLIGENCE CONSOLE (Admin-Only)
# ==========================================

@role_required(allowed_roles=[UserProfile.ROLE_ADMIN])
def scraping_dashboard(request):
    sources = ScrapingSource.objects.all().order_by('-is_active', 'name')
    recent_runs = ScrapingRun.objects.select_related('source', 'triggered_by_user').all()[:20]
    pending_reviews = EventReview.objects.select_related('event', 'candidate_duplicate_of', 'source').filter(
        status=EventReview.STATUS_PENDING
    )[:25]
    open_failures = ExtractionFailure.objects.select_related('source', 'run').filter(resolved=False)[:25]
    ai_logs = ModelExecutionLog.objects.select_related('source').all()[:15]

    stats = {
        'active_sources': ScrapingSource.objects.filter(is_active=True).count(),
        'total_sources': sources.count(),
        'scraped_events': Event.objects.filter(event_origin__in=[Event.ORIGIN_SCRAPED, Event.ORIGIN_HYBRID]).count(),
        'pending_reviews': EventReview.objects.filter(status=EventReview.STATUS_PENDING).count(),
        'open_failures': ExtractionFailure.objects.filter(resolved=False).count(),
        'total_source_links': SourceEvent.objects.count(),
        'ai_calls': ModelExecutionLog.objects.count(),
    }

    return render(request, "djangoapp/scraping_dashboard.html", {
        "sources": sources,
        "recent_runs": recent_runs,
        "pending_reviews": pending_reviews,
        "open_failures": open_failures,
        "ai_logs": ai_logs,
        "stats": stats,
    })


@role_required(allowed_roles=[UserProfile.ROLE_ADMIN])
def trigger_source_scrape(request, source_id):
    source = get_object_or_404(ScrapingSource, id=source_id)
    if request.method == 'POST':
        dry_run = request.POST.get('dry_run') == '1'
        orchestrator = ScraperOrchestrator()
        run = orchestrator.run_source(
            source,
            limit=source.max_pages_per_run,
            dry_run=dry_run,
            triggered_by='admin',
            user=request.user,
            force=True,
        )
        prefix = '[Dry Run] ' if dry_run else ''
        messages.success(
            request,
            f"{prefix}{source.name}: {run.status} (discovered={run.urls_discovered}, created={run.events_created}, updated={run.events_updated}, failures={run.failures_count}).",
        )
    return redirect('scraping_dashboard')


@role_required(allowed_roles=[UserProfile.ROLE_ADMIN])
def trigger_all_scrapes(request):
    if request.method == 'POST':
        orchestrator = ScraperOrchestrator()
        runs = orchestrator.run_all_active(limit_per_source=15, triggered_by='admin', user=request.user)
        created = sum(r.events_created for r in runs)
        updated = sum(r.events_updated for r in runs)
        messages.success(request, f"Completed scraping across {len(runs)} active source(s): {created} created, {updated} updated.")
    return redirect('scraping_dashboard')


@role_required(allowed_roles=[UserProfile.ROLE_ADMIN])
def toggle_scraping_source(request, source_id):
    source = get_object_or_404(ScrapingSource, id=source_id)
    if request.method == 'POST':
        source.is_active = not source.is_active
        source.save(update_fields=['is_active', 'updated_at'])
        state = 'activated' if source.is_active else 'paused'
        messages.info(request, f"Source '{source.name}' {state}.")
    return redirect('scraping_dashboard')


@role_required(allowed_roles=[UserProfile.ROLE_ADMIN])
def resolve_event_review(request, review_id):
    review = get_object_or_404(EventReview, id=review_id)
    if request.method == 'POST':
        action = request.POST.get('action', '').strip()
        now = timezone.now()
        if action == 'approve' and review.event:
            review.event.status = Event.STATUS_PUBLISHED
            review.event.verification_status = Event.VERIFICATION_VERIFIED
            review.event.save(update_fields=['status', 'verification_status'])
            review.status = EventReview.STATUS_APPROVED
            messages.success(request, f"Approved and published '{review.event.event_name}'.")
        elif action == 'reject' and review.event:
            review.event.status = Event.STATUS_REJECTED
            review.event.save(update_fields=['status'])
            review.status = EventReview.STATUS_REJECTED
            messages.info(request, f"Rejected '{review.event.event_name}'.")
        elif action == 'merge' and review.event and review.candidate_duplicate_of:
            # Reassign SourceEvent provenance to the canonical target and archive duplicate
            SourceEvent.objects.filter(event=review.event).update(event=review.candidate_duplicate_of)
            review.event.status = Event.STATUS_ARCHIVED
            review.event.save(update_fields=['status'])
            review.status = EventReview.STATUS_MERGED
            messages.success(
                request,
                f"Merged '{review.event.event_name}' into '{review.candidate_duplicate_of.event_name}'.",
            )
        review.reviewed_by = request.user
        review.reviewed_at = now
        review.save(update_fields=['status', 'reviewed_by', 'reviewed_at'])
    return redirect('scraping_dashboard')


@role_required(allowed_roles=[UserProfile.ROLE_ADMIN])
def resolve_extraction_failure(request, failure_id):
    failure = get_object_or_404(ExtractionFailure, id=failure_id)
    if request.method == 'POST':
        failure.resolved = True
        failure.save(update_fields=['resolved'])
        messages.success(request, f"Marked failure #{failure.id} resolved.")
    return redirect('scraping_dashboard')


@role_required(allowed_roles=[UserProfile.ROLE_ADMIN])
def expire_past_events_view(request):
    if request.method == 'POST':
        count = ScraperOrchestrator.expire_past_events(grace_days=1)
        messages.info(request, f"Marked {count} outdated published event(s) as expired.")
    return redirect('scraping_dashboard')


# ==========================================
# USER PROFILE & AVATAR MANAGEMENT
# ==========================================

@login_required
def profile_settings(request):
    """Allow authenticated users to inspect and manage their own profile image and bio."""
    profile, _ = UserProfile.objects.get_or_create(
        user=request.user,
        defaults={'role': UserProfile.ROLE_ADMIN if request.user.is_superuser else UserProfile.ROLE_ATTENDEE},
    )

    if request.method == 'POST':
        form = ProfileImageForm(request.POST, request.FILES, instance=profile)
        if form.is_valid():
            form.save()
            messages.success(request, "Your profile settings have been updated!")
            return redirect('profile_settings')
        messages.error(request, "Please fix the errors highlighted below.")
    else:
        form = ProfileImageForm(instance=profile)

    return render(request, 'djangoapp/profile.html', {
        'profile': profile,
        'form': form,
    })


@login_required
def remove_profile_image(request):
    """Remove the currently authenticated user's profile image and delete it from disk."""
    profile, _ = UserProfile.objects.get_or_create(
        user=request.user,
        defaults={'role': UserProfile.ROLE_ADMIN if request.user.is_superuser else UserProfile.ROLE_ATTENDEE},
    )
    if request.method == 'POST' and profile.has_profile_image:
        profile.profile_image = None
        profile.save()
        messages.success(request, "Your profile image has been removed.")
    return redirect('profile_settings')


@role_required(allowed_roles=[UserProfile.ROLE_ADMIN])
def manage_profiles(request):
    """Admin console to inspect, upload, replace, or remove profile images across user accounts."""
    profiles = UserProfile.objects.select_related('user').all().order_by('user__username')
    total_bytes = 0
    with_images = 0
    for p in profiles:
        if p.has_profile_image:
            with_images += 1
            try:
                if os.path.isfile(p.profile_image.path):
                    total_bytes += p.profile_image.size
            except Exception:
                pass

    total_storage = f"{total_bytes / 1024:.1f} KB" if total_bytes < 1024 * 1024 else f"{total_bytes / (1024 * 1024):.2f} MB"
    return render(request, 'djangoapp/manage_profiles.html', {
        'profiles': profiles,
        'stats': {
            'total_profiles': profiles.count(),
            'with_images': with_images,
            'total_storage': total_storage,
        },
    })


@role_required(allowed_roles=[UserProfile.ROLE_ADMIN])
def admin_upload_profile_image(request, profile_id):
    """Admin endpoint to upload or replace a specific user's profile image."""
    target_profile = get_object_or_404(UserProfile.objects.select_related('user'), id=profile_id)
    if request.method == 'POST':
        form = AdminProfileImageUploadForm(request.POST, request.FILES, instance=target_profile)
        if form.is_valid():
            form.save()
            messages.success(request, f"Updated profile image for '{target_profile.user.username}'.")
        else:
            err_msg = '; '.join(str(e) for errs in form.errors.values() for e in errs)
            messages.error(request, f"Upload failed for '{target_profile.user.username}': {err_msg}")
    return redirect('manage_profiles')


@role_required(allowed_roles=[UserProfile.ROLE_ADMIN])
def admin_remove_profile_image(request, profile_id):
    """Admin endpoint to remove a specific user's profile image."""
    target_profile = get_object_or_404(UserProfile.objects.select_related('user'), id=profile_id)
    if request.method == 'POST' and target_profile.has_profile_image:
        target_profile.profile_image = None
        target_profile.save()
        messages.success(request, f"Removed profile image for '{target_profile.user.username}'.")
    return redirect('manage_profiles')


