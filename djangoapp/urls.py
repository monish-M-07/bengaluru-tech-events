from django.urls import path
from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("events/", views.events, name="events"),
    path("events/<int:id>/", views.event_detail, name="event_detail"),
    path("events/<int:id>/rsvp/", views.toggle_rsvp, name="toggle_rsvp"),
    path("search/", views.search, name="search"),

    # Authentication
    path("signup/", views.signup_view, name="signup"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),

    # User Profile & Profile Images
    path("profile/", views.profile_settings, name="profile_settings"),
    path("profile/remove-image/", views.remove_profile_image, name="remove_profile_image"),
    path("manage-profiles/", views.manage_profiles, name="manage_profiles"),
    path("manage-profiles/<int:profile_id>/upload/", views.admin_upload_profile_image, name="admin_upload_profile_image"),
    path("manage-profiles/<int:profile_id>/remove/", views.admin_remove_profile_image, name="admin_remove_profile_image"),

    # Event Management (RBAC Protected)
    path("manage-events/", views.event_crud, name="event_crud"),
    path("add-event/", views.add_event, name="add_event"),
    path("edit-event/<int:id>/", views.update_event, name="update_event"),
    path("delete-event/<int:id>/", views.delete_event, name="delete_event"),

    # File Upload & Download System
    path("files/", views.file_list, name="file_list"),
    path("files/upload/", views.upload_file, name="upload_file"),
    path("files/download/<int:file_id>/", views.download_file, name="download_file"),
    path("files/delete/<int:file_id>/", views.delete_uploaded_file, name="delete_uploaded_file"),

    # Session & Cookie Management
    path("session-info/", views.session_dashboard, name="session_dashboard"),
    path("session/preferences/", views.update_preferences, name="update_preferences"),
    path("session/reset-counter/", views.reset_visit_counter, name="reset_visit_counter"),
    path("session/clear/", views.clear_session_data, name="clear_session_data"),
    path("cookies/clear/", views.clear_cookies, name="clear_cookies"),

    # Automated Scraping & Intelligence Console (Admin-Only)
    path("admin-scraping/", views.scraping_dashboard, name="scraping_dashboard"),
    path("admin-scraping/run/<int:source_id>/", views.trigger_source_scrape, name="trigger_source_scrape"),
    path("admin-scraping/run-all/", views.trigger_all_scrapes, name="trigger_all_scrapes"),
    path("admin-scraping/toggle/<int:source_id>/", views.toggle_scraping_source, name="toggle_scraping_source"),
    path("admin-scraping/review/<int:review_id>/", views.resolve_event_review, name="resolve_event_review"),
    path("admin-scraping/failure/<int:failure_id>/resolve/", views.resolve_extraction_failure, name="resolve_extraction_failure"),
    path("admin-scraping/expire-past/", views.expire_past_events_view, name="expire_past_events"),
]
