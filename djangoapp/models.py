import hashlib
import os
import uuid
from django.db import models
from django.contrib.auth.models import User
from django.db.models.signals import post_save, post_delete, pre_save
from django.dispatch import receiver


class Event(models.Model):
    CATEGORY_AI = 'ai'
    CATEGORY_CLOUD = 'cloud'
    CATEGORY_DATA = 'data'
    CATEGORY_WEB = 'web'
    CATEGORY_MEETUP = 'meetup'

    CATEGORY_CHOICES = [
        (CATEGORY_AI, 'AI & Machine Learning'),
        (CATEGORY_CLOUD, 'Cloud & DevOps'),
        (CATEGORY_DATA, 'Data Science'),
        (CATEGORY_WEB, 'Web & Python'),
        (CATEGORY_MEETUP, 'Community Meetup'),
    ]

    TYPE_MEETUP = 'meetup'
    TYPE_CONFERENCE = 'conference'
    TYPE_WORKSHOP = 'workshop'
    TYPE_HACKATHON = 'hackathon'
    TYPE_WEBINAR = 'webinar'
    TYPE_SUMMIT = 'summit'
    TYPE_PANEL = 'panel'
    TYPE_TALK = 'talk'
    TYPE_MASTERCLASS = 'masterclass'
    TYPE_LAUNCH = 'product_launch'
    TYPE_OTHER = 'other'

    EVENT_TYPE_CHOICES = [
        (TYPE_MEETUP, 'Meetup'),
        (TYPE_CONFERENCE, 'Conference'),
        (TYPE_WORKSHOP, 'Technical Workshop'),
        (TYPE_HACKATHON, 'Hackathon'),
        (TYPE_WEBINAR, 'Technical Webinar'),
        (TYPE_SUMMIT, 'Technology Summit'),
        (TYPE_PANEL, 'Panel Discussion'),
        (TYPE_TALK, 'Research / Tech Talk'),
        (TYPE_MASTERCLASS, 'Masterclass'),
        (TYPE_LAUNCH, 'Product Launch'),
        (TYPE_OTHER, 'Community Event'),
    ]

    ORIGIN_MANUAL = 'manual'
    ORIGIN_SCRAPED = 'scraped'
    ORIGIN_HYBRID = 'hybrid'

    ORIGIN_CHOICES = [
        (ORIGIN_MANUAL, 'Manual Entry'),
        (ORIGIN_SCRAPED, 'Automated Scraper'),
        (ORIGIN_HYBRID, 'Scraped + Manually Curated'),
    ]

    STATUS_PUBLISHED = 'published'
    STATUS_PENDING = 'pending_review'
    STATUS_DRAFT = 'draft'
    STATUS_ARCHIVED = 'archived'
    STATUS_CANCELLED = 'cancelled'
    STATUS_EXPIRED = 'expired'
    STATUS_REJECTED = 'rejected'

    STATUS_CHOICES = [
        (STATUS_PUBLISHED, 'Published'),
        (STATUS_PENDING, 'Pending Review'),
        (STATUS_DRAFT, 'Draft'),
        (STATUS_ARCHIVED, 'Archived'),
        (STATUS_CANCELLED, 'Cancelled'),
        (STATUS_EXPIRED, 'Expired'),
        (STATUS_REJECTED, 'Rejected'),
    ]

    VERIFICATION_VERIFIED = 'verified'
    VERIFICATION_UNVERIFIED = 'unverified'
    VERIFICATION_NEEDS_REVIEW = 'needs_review'
    VERIFICATION_FLAGGED = 'flagged'
    VERIFICATION_REJECTED = 'rejected'

    VERIFICATION_CHOICES = [
        (VERIFICATION_VERIFIED, 'Verified'),
        (VERIFICATION_UNVERIFIED, 'Unverified'),
        (VERIFICATION_NEEDS_REVIEW, 'Needs Review'),
        (VERIFICATION_FLAGGED, 'Flagged'),
        (VERIFICATION_REJECTED, 'Rejected'),
    ]

    event_name = models.CharField(max_length=200, db_index=True)
    date = models.DateField(db_index=True)
    time = models.TimeField(null=True, blank=True)
    time_known = models.BooleanField(default=True)
    end_date = models.DateField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    timezone_name = models.CharField(max_length=64, default='Asia/Kolkata')

    location = models.CharField(max_length=255)
    venue = models.CharField(max_length=255, blank=True, default='')
    city = models.CharField(max_length=100, default='Bengaluru', db_index=True)
    is_online = models.BooleanField(default=False, db_index=True)

    source = models.CharField(max_length=150)
    organizer = models.CharField(max_length=200, blank=True, default='')
    original_source_url = models.URLField(max_length=1000, blank=True, default='')
    registration_url = models.URLField(max_length=1000, blank=True, default='')
    url_hash = models.CharField(max_length=64, blank=True, default='', db_index=True)
    registration_url_hash = models.CharField(max_length=64, blank=True, default='', db_index=True)
    image_url = models.URLField(max_length=1000, blank=True, default='')

    category = models.CharField(max_length=30, choices=CATEGORY_CHOICES, default=CATEGORY_MEETUP, db_index=True)
    subcategory = models.CharField(max_length=80, blank=True, default='')
    event_type = models.CharField(max_length=30, choices=EVENT_TYPE_CHOICES, default=TYPE_MEETUP)
    tags = models.JSONField(default=list, blank=True)
    description = models.TextField(blank=True, default='')

    price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    is_free = models.BooleanField(null=True, blank=True)
    currency = models.CharField(max_length=10, blank=True, default='INR')

    event_origin = models.CharField(max_length=20, choices=ORIGIN_CHOICES, default=ORIGIN_MANUAL, db_index=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PUBLISHED, db_index=True)
    verification_status = models.CharField(
        max_length=20,
        choices=VERIFICATION_CHOICES,
        default=VERIFICATION_VERIFIED,
        db_index=True,
    )
    quality_score = models.FloatField(default=1.0)
    extraction_method = models.CharField(max_length=40, blank=True, default='manual')
    extraction_confidence = models.FloatField(default=1.0)
    event_fingerprint = models.CharField(max_length=64, blank=True, default='', db_index=True)
    manually_edited_fields = models.JSONField(default=list, blank=True)
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_events',
    )
    last_modified_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='modified_events',
    )
    primary_source = models.ForeignKey(
        'djangoapp.ScrapingSource',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='primary_events',
    )
    last_verified_at = models.DateTimeField(null=True, blank=True)
    first_seen_at = models.DateTimeField(null=True, blank=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    last_updated_from_source = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['date', 'time']
        indexes = [
            models.Index(fields=['status', 'date', 'time'], name='evt_status_date_time_idx'),
            models.Index(fields=['city', 'status', 'date'], name='evt_city_status_date_idx'),
        ]

    def save(self, *args, **kwargs):
        if self.original_source_url and not self.url_hash:
            self.url_hash = hashlib.sha256(self.original_source_url.strip().encode('utf-8')).hexdigest()
        elif not self.original_source_url:
            self.url_hash = ''

        if self.registration_url:
            self.registration_url_hash = hashlib.sha256(self.registration_url.strip().encode('utf-8')).hexdigest()
        else:
            self.registration_url_hash = ''

        super().save(*args, **kwargs)

    def __str__(self):
        return self.event_name

    @property
    def cover_image(self):
        mapping = {
            self.CATEGORY_AI: 'djangoapp/img/hero_banner.jpg',
            self.CATEGORY_CLOUD: 'djangoapp/img/coding_lab.jpg',
            self.CATEGORY_DATA: 'djangoapp/img/ai_cloud.jpg',
            self.CATEGORY_WEB: 'djangoapp/img/tech_meetup.jpg',
            self.CATEGORY_MEETUP: 'djangoapp/img/tech_meetup.jpg',
        }
        return mapping.get(self.category, 'djangoapp/img/hero_banner.jpg')

    @property
    def is_source_url(self):
        return self.source.startswith('http://') or self.source.startswith('https://')

    @property
    def resolved_source_url(self):
        if self.original_source_url:
            return self.original_source_url
        if self.is_source_url:
            return self.source
        return ''

    @property
    def resolved_registration_url(self):
        return self.registration_url or self.resolved_source_url

    @property
    def display_organizer(self):
        if self.organizer:
            return self.organizer
        if self.is_source_url:
            return 'External Organizer'
        return self.source

    @property
    def is_upcoming(self):
        from django.utils import timezone
        return self.date >= timezone.localdate()

    def mark_fields_manually_edited(self, field_names):
        existing = set(self.manually_edited_fields or [])
        existing.update(field_names)
        self.manually_edited_fields = sorted(existing)
        if self.event_origin == self.ORIGIN_SCRAPED:
            self.event_origin = self.ORIGIN_HYBRID


class EventRegistration(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='registrations')
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='event_registrations')
    registered_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('event', 'user')

    def __str__(self):
        return f"{self.user.username} -> {self.event.event_name}"


def profile_image_upload_to(instance, filename):
    """Generate collision-free sanitized path for user profile images under media/profile_images/."""
    _, ext = os.path.splitext(filename or '')
    clean_ext = ext.lower() if ext.lower() in {'.jpg', '.jpeg', '.png', '.webp', '.gif'} else '.jpg'
    user_part = instance.user_id or 'anon'
    return f"profile_images/user_{user_part}_{uuid.uuid4().hex[:10]}{clean_ext}"


class UserProfile(models.Model):
    ROLE_ADMIN = 'admin'
    ROLE_ORGANIZER = 'organizer'
    ROLE_ATTENDEE = 'attendee'

    ROLE_CHOICES = [
        (ROLE_ADMIN, 'Admin'),
        (ROLE_ORGANIZER, 'Organizer'),
        (ROLE_ATTENDEE, 'Attendee'),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=ROLE_ATTENDEE)
    profile_image = models.ImageField(upload_to=profile_image_upload_to, null=True, blank=True)
    bio = models.CharField(max_length=240, blank=True, default='')
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.username} ({self.get_role_display()})"

    @property
    def has_profile_image(self):
        return bool(self.profile_image and self.profile_image.name)

    @property
    def avatar_url(self):
        if self.has_profile_image:
            try:
                return self.profile_image.url
            except Exception:
                return ''
        return ''

    @property
    def formatted_image_size(self):
        if not self.has_profile_image:
            return ''
        try:
            bytes_size = self.profile_image.size
            if bytes_size < 1024:
                return f"{bytes_size} B"
            if bytes_size < 1024 * 1024:
                return f"{bytes_size / 1024:.1f} KB"
            return f"{bytes_size / (1024 * 1024):.2f} MB"
        except Exception:
            return 'Unknown'


def _remove_file_if_exists(file_field):
    if not file_field:
        return
    try:
        file_field.close()
        path = file_field.path
        if path and os.path.isfile(path):
            os.remove(path)
    except Exception:
        pass


@receiver(pre_save, sender=UserProfile)
def delete_old_profile_image_on_replace(sender, instance, **kwargs):
    if not instance.pk:
        return
    try:
        previous = UserProfile.objects.get(pk=instance.pk)
    except UserProfile.DoesNotExist:
        return
    old_name = previous.profile_image.name if previous.profile_image else ''
    new_name = instance.profile_image.name if instance.profile_image else ''
    if old_name and old_name != new_name:
        _remove_file_if_exists(previous.profile_image)


@receiver(post_delete, sender=UserProfile)
def delete_profile_image_on_profile_delete(sender, instance, **kwargs):
    if instance.profile_image:
        _remove_file_if_exists(instance.profile_image)


@receiver(post_save, sender=User)
def create_or_update_user_profile(sender, instance, created, raw=False, **kwargs):
    # Skip automatic profile creation during fixture loading.
    if raw:
        return

    if created:
        role = UserProfile.ROLE_ADMIN if instance.is_superuser else UserProfile.ROLE_ATTENDEE
        UserProfile.objects.create(user=instance, role=role)
    else:
        profile, _ = UserProfile.objects.get_or_create(
            user=instance,
            defaults={'role': UserProfile.ROLE_ADMIN if instance.is_superuser else UserProfile.ROLE_ATTENDEE}
        )
        if instance.is_superuser and profile.role != UserProfile.ROLE_ADMIN:
            profile.role = UserProfile.ROLE_ADMIN
            profile.save()


class UploadedFile(models.Model):
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    file = models.FileField(upload_to='uploads/')
    uploaded_at = models.DateTimeField(auto_now_add=True)
    uploaded_by = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True, related_name='uploaded_files')

    def __str__(self):
        return self.title

    @property
    def filename(self):
        return os.path.basename(self.file.name)

    @property
    def extension(self):
        _, ext = os.path.splitext(self.file.name)
        return ext.lower().replace('.', '')

    @property
    def formatted_size(self):
        try:
            bytes_size = self.file.size
            if bytes_size < 1024:
                return f"{bytes_size} B"
            elif bytes_size < 1024 * 1024:
                return f"{bytes_size / 1024:.1f} KB"
            else:
                return f"{bytes_size / (1024 * 1024):.2f} MB"
        except Exception:
            return "Unknown"


@receiver(post_delete, sender=UploadedFile)
def delete_file_on_model_delete(sender, instance, **kwargs):
    if instance.file:
        try:
            instance.file.close()
            if os.path.isfile(instance.file.path):
                os.remove(instance.file.path)
        except Exception:
            pass


from .scraping_models import (  # noqa: E402, F401
    ScrapingSource,
    ScrapingRun,
    DiscoveredEventURL,
    SourceEvent,
    ExtractionFailure,
    EventReview,
    ModelExecutionLog,
)
