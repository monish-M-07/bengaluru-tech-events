from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User
from django.utils import timezone

from .models import (
    DiscoveredEventURL,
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
from .scraping.core.orchestrator import ScraperOrchestrator


class UserProfileInline(admin.StackedInline):
    model = UserProfile
    can_delete = False
    verbose_name_plural = 'Role & Profile'


class UserAdmin(BaseUserAdmin):
    inlines = (UserProfileInline,)


admin.site.unregister(User)
admin.site.register(User, UserAdmin)


class SourceEventInline(admin.TabularInline):
    model = SourceEvent
    extra = 0
    can_delete = False
    fields = ('source', 'source_url', 'extraction_method', 'quality_score', 'last_seen_at')
    readonly_fields = fields


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = (
        'event_name',
        'category',
        'date',
        'city',
        'is_online',
        'event_origin',
        'status',
        'verification_status',
        'quality_score',
        'primary_source',
    )
    list_filter = ('status', 'event_origin', 'verification_status', 'category', 'is_online', 'city', 'date')
    search_fields = ('event_name', 'location', 'venue', 'organizer', 'source', 'subcategory')
    readonly_fields = (
        'event_fingerprint',
        'url_hash',
        'registration_url_hash',
        'manually_edited_fields',
        'created_by',
        'last_modified_by',
        'last_verified_at',
        'first_seen_at',
        'last_seen_at',
        'last_updated_from_source',
    )
    inlines = (SourceEventInline,)
    actions = ('mark_published', 'mark_cancelled', 'mark_expired')

    def save_model(self, request, obj, form, change):
        if change and form.changed_data:
            obj.mark_fields_manually_edited(form.changed_data)
            obj.last_modified_by = request.user
        elif not change and not obj.primary_source:
            obj.event_origin = Event.ORIGIN_MANUAL
            obj.extraction_method = 'manual'
            obj.verification_status = Event.VERIFICATION_VERIFIED
            obj.created_by = request.user
            obj.last_modified_by = request.user
        super().save_model(request, obj, form, change)

    @admin.action(description='Mark selected events as Published & Verified')
    def mark_published(self, request, queryset):
        updated = queryset.update(
            status=Event.STATUS_PUBLISHED,
            verification_status=Event.VERIFICATION_VERIFIED,
            last_verified_at=timezone.now(),
        )
        self.message_user(request, f"Published {updated} event(s).", messages.SUCCESS)

    @admin.action(description='Mark selected events as Cancelled')
    def mark_cancelled(self, request, queryset):
        updated = queryset.update(status=Event.STATUS_CANCELLED)
        self.message_user(request, f"Marked {updated} event(s) cancelled.", messages.WARNING)

    @admin.action(description='Mark selected events as Expired')
    def mark_expired(self, request, queryset):
        updated = queryset.update(status=Event.STATUS_EXPIRED)
        self.message_user(request, f"Marked {updated} event(s) expired.", messages.INFO)


@admin.register(ScrapingSource)
class ScrapingSourceAdmin(admin.ModelAdmin):
    list_display = (
        'name',
        'domain',
        'connector_type',
        'priority',
        'is_active',
        'health_status',
        'trust_score',
        'consecutive_failures',
        'last_run_at',
    )
    list_filter = ('connector_type', 'is_active', 'health_status', 'city')
    search_fields = ('name', 'slug', 'domain', 'base_url', 'category_scope')
    readonly_fields = ('last_run_at', 'last_success_at', 'last_error', 'consecutive_failures', 'created_at', 'updated_at')
    prepopulated_fields = {'slug': ('name',)}
    ordering = ('priority', 'name')
    actions = ('run_selected_sources', 'enable_sources', 'disable_sources')

    @admin.action(description='Run scraping now for selected sources')
    def run_selected_sources(self, request, queryset):
        orchestrator = ScraperOrchestrator()
        total_created = 0
        total_updated = 0
        for source in queryset:
            run = orchestrator.run_source(
                source,
                limit=source.max_pages_per_run,
                triggered_by='admin',
                user=request.user,
                force=True,
            )
            total_created += run.events_created
            total_updated += run.events_updated
        self.message_user(
            request,
            f"Completed {queryset.count()} source run(s): {total_created} created, {total_updated} updated.",
            messages.SUCCESS,
        )

    @admin.action(description='Enable selected scraping sources')
    def enable_sources(self, request, queryset):
        queryset.update(is_active=True)

    @admin.action(description='Disable selected scraping sources')
    def disable_sources(self, request, queryset):
        queryset.update(is_active=False)


@admin.register(ScrapingRun)
class ScrapingRunAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'source',
        'status',
        'dry_run',
        'triggered_by',
        'urls_discovered',
        'events_created',
        'events_updated',
        'failures_count',
        'duration_seconds',
        'started_at',
    )
    list_filter = ('status', 'dry_run', 'triggered_by', 'started_at')
    search_fields = ('source__name', 'error_summary')
    readonly_fields = [f.name for f in ScrapingRun._meta.fields]


@admin.register(DiscoveredEventURL)
class DiscoveredEventURLAdmin(admin.ModelAdmin):
    list_display = ('source', 'canonical_url', 'event', 'discovery_method', 'status', 'retry_count', 'last_checked_at')
    list_filter = ('status', 'discovery_method', 'source')
    search_fields = ('canonical_url', 'url', 'last_error')
    readonly_fields = ('url_hash', 'first_discovered_at', 'last_checked_at')


@admin.register(SourceEvent)
class SourceEventAdmin(admin.ModelAdmin):
    list_display = ('source', 'event', 'extraction_method', 'extraction_status', 'extraction_confidence', 'quality_score', 'last_seen_at')
    list_filter = ('extraction_status', 'extraction_method', 'source')
    search_fields = ('event__event_name', 'source_url', 'external_event_id')
    readonly_fields = ('url_hash', 'content_hash', 'first_seen_at', 'last_seen_at', 'updated_at')


@admin.register(ExtractionFailure)
class ExtractionFailureAdmin(admin.ModelAdmin):
    list_display = ('source', 'stage', 'error_type', 'retry_count', 'resolved', 'created_at', 'url')
    list_filter = ('resolved', 'stage', 'source', 'created_at')
    search_fields = ('error_message', 'url', 'error_type')
    readonly_fields = ('created_at',)
    actions = ('mark_resolved',)

    @admin.action(description='Mark selected failures as resolved')
    def mark_resolved(self, request, queryset):
        queryset.update(resolved=True)


@admin.register(EventReview)
class EventReviewAdmin(admin.ModelAdmin):
    list_display = ('review_type', 'status', 'event', 'candidate_duplicate_of', 'source', 'similarity_score', 'created_at')
    list_filter = ('status', 'review_type', 'source')
    search_fields = ('event__event_name', 'notes')
    actions = ('approve_and_publish', 'reject_events')

    @admin.action(description='Approve & publish reviewed event(s)')
    def approve_and_publish(self, request, queryset):
        now = timezone.now()
        for review in queryset.select_related('event'):
            if review.event:
                review.event.status = Event.STATUS_PUBLISHED
                review.event.verification_status = Event.VERIFICATION_VERIFIED
                review.event.save(update_fields=['status', 'verification_status'])
            review.status = EventReview.STATUS_APPROVED
            review.reviewed_by = request.user
            review.reviewed_at = now
            review.save(update_fields=['status', 'reviewed_by', 'reviewed_at'])

    @admin.action(description='Reject reviewed event(s)')
    def reject_events(self, request, queryset):
        now = timezone.now()
        for review in queryset.select_related('event'):
            if review.event:
                review.event.status = Event.STATUS_REJECTED
                review.event.save(update_fields=['status'])
            review.status = EventReview.STATUS_REJECTED
            review.reviewed_by = request.user
            review.reviewed_at = now
            review.save(update_fields=['status', 'reviewed_by', 'reviewed_at'])


@admin.register(ModelExecutionLog)
class ModelExecutionLogAdmin(admin.ModelAdmin):
    list_display = ('provider', 'model_name', 'task_type', 'success', 'latency_ms', 'created_at')
    list_filter = ('provider', 'task_type', 'success', 'created_at')


@admin.register(EventRegistration)
class EventRegistrationAdmin(admin.ModelAdmin):
    list_display = ('user', 'event', 'registered_at')
    list_filter = ('registered_at',)


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'role', 'has_profile_image', 'updated_at')
    list_filter = ('role', 'updated_at')
    search_fields = ('user__username', 'user__email', 'bio')
    readonly_fields = ('updated_at', 'avatar_preview')
    actions = ('clear_profile_images',)

    @admin.display(description='Avatar Preview')
    def avatar_preview(self, obj):
        if obj.has_profile_image:
            from django.utils.html import format_html
            return format_html(
                '<img src="{}" alt="avatar" style="height:64px;width:64px;border-radius:50%;object-fit:cover;">',
                obj.avatar_url,
            )
        return 'No image uploaded'

    @admin.action(description='Remove uploaded profile images for selected users')
    def clear_profile_images(self, request, queryset):
        cleared = 0
        for profile in queryset:
            if profile.has_profile_image:
                profile.profile_image = None
                profile.save()
                cleared += 1
        self.message_user(request, f"Removed profile image(s) for {cleared} account(s).", messages.INFO)


@admin.register(UploadedFile)
class UploadedFileAdmin(admin.ModelAdmin):
    list_display = ('title', 'filename', 'formatted_size', 'uploaded_by', 'uploaded_at')
    search_fields = ('title', 'description')
    list_filter = ('uploaded_at',)
