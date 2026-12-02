from urllib.parse import urlparse
from django.db import models
from django.contrib.auth.models import User


class ScrapingSource(models.Model):
    """Configured external event source (config-driven API, RSS/Sitemap, JSON-LD, HTML, or Browser)."""

    CONNECTOR_JSON_LD = 'json_ld'
    CONNECTOR_HTML = 'html'
    CONNECTOR_API = 'api'
    CONNECTOR_RSS_SITEMAP = 'rss_sitemap'
    CONNECTOR_BROWSER = 'browser'
    CONNECTOR_HYBRID = 'hybrid'

    CONNECTOR_CHOICES = [
        (CONNECTOR_HYBRID, 'Hybrid (Structured + HTML Fallback)'),
        (CONNECTOR_JSON_LD, 'Structured Data (JSON-LD / OpenGraph)'),
        (CONNECTOR_API, 'JSON / GraphQL / iCal API'),
        (CONNECTOR_RSS_SITEMAP, 'RSS / Atom / Sitemap Discovery'),
        (CONNECTOR_HTML, 'Configurable HTML Selectors'),
        (CONNECTOR_BROWSER, 'Playwright Headless Browser'),
    ]

    HEALTH_HEALTHY = 'healthy'
    HEALTH_DEGRADED = 'degraded'
    HEALTH_FAILING = 'failing'
    HEALTH_PAUSED = 'paused'

    HEALTH_CHOICES = [
        (HEALTH_HEALTHY, 'Healthy'),
        (HEALTH_DEGRADED, 'Degraded'),
        (HEALTH_FAILING, 'Failing'),
        (HEALTH_PAUSED, 'Paused'),
    ]

    name = models.CharField(max_length=150, unique=True)
    slug = models.SlugField(max_length=100, unique=True)
    domain = models.CharField(max_length=255, blank=True, default='', db_index=True)
    connector_type = models.CharField(max_length=30, choices=CONNECTOR_CHOICES, default=CONNECTOR_HYBRID)
    base_url = models.URLField(max_length=500)
    discovery_urls = models.JSONField(default=list, blank=True)
    city = models.CharField(max_length=100, default='Bengaluru')
    default_category = models.CharField(max_length=30, default='meetup')
    category_scope = models.CharField(max_length=120, blank=True, default='')
    priority = models.PositiveSmallIntegerField(default=50, db_index=True)
    trust_score = models.FloatField(default=0.8)
    is_active = models.BooleanField(default=True, db_index=True)
    respect_robots_txt = models.BooleanField(default=True)
    requires_browser = models.BooleanField(default=False)
    rate_limit_seconds = models.FloatField(default=2.0)
    max_pages_per_run = models.PositiveIntegerField(default=15)
    scrape_interval_minutes = models.PositiveIntegerField(default=360)
    config_json = models.JSONField(default=dict, blank=True)
    last_run_at = models.DateTimeField(null=True, blank=True)
    last_success_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True, default='')
    consecutive_failures = models.PositiveIntegerField(default=0)
    health_status = models.CharField(max_length=20, choices=HEALTH_CHOICES, default=HEALTH_HEALTHY)
    notes = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'djangoapp'
        ordering = ['priority', 'name']

    def save(self, *args, **kwargs):
        if not self.domain and self.base_url:
            self.domain = (urlparse(self.base_url).hostname or '').lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.connector_type})"


class ScrapingRun(models.Model):
    """Execution audit log tracking metrics and failures for each scraping run."""

    STATUS_RUNNING = 'running'
    STATUS_COMPLETED = 'completed'
    STATUS_PARTIAL = 'partial_success'
    STATUS_FAILED = 'failed'
    STATUS_SKIPPED = 'skipped'

    STATUS_CHOICES = [
        (STATUS_RUNNING, 'Running'),
        (STATUS_COMPLETED, 'Completed'),
        (STATUS_PARTIAL, 'Partial Success'),
        (STATUS_FAILED, 'Failed'),
        (STATUS_SKIPPED, 'Skipped'),
    ]

    source = models.ForeignKey(
        ScrapingSource,
        on_delete=models.CASCADE,
        related_name='runs',
        null=True,
        blank=True,
    )
    triggered_by = models.CharField(max_length=40, default='cli')
    triggered_by_user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='scraping_runs',
    )
    dry_run = models.BooleanField(default=False)
    status = models.CharField(max_length=25, choices=STATUS_CHOICES, default=STATUS_RUNNING, db_index=True)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    duration_seconds = models.FloatField(null=True, blank=True)
    urls_discovered = models.PositiveIntegerField(default=0)
    urls_processed = models.PositiveIntegerField(default=0)
    events_extracted = models.PositiveIntegerField(default=0)
    events_created = models.PositiveIntegerField(default=0)
    events_updated = models.PositiveIntegerField(default=0)
    duplicates_skipped = models.PositiveIntegerField(default=0)
    failures_count = models.PositiveIntegerField(default=0)
    error_summary = models.TextField(blank=True, default='')
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        app_label = 'djangoapp'
        ordering = ['-started_at']

    def __str__(self):
        source_label = self.source.name if self.source else 'All Sources'
        return f"Run #{self.pk} - {source_label} [{self.status}]"


class DiscoveredEventURL(models.Model):
    """Discovered event page URL state, content hash cache, and retry tracking."""

    STATUS_PENDING = 'pending'
    STATUS_PROCESSED = 'processed'
    STATUS_FAILED = 'failed'
    STATUS_SKIPPED = 'skipped'
    STATUS_FILTERED = 'filtered_out'

    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending'),
        (STATUS_PROCESSED, 'Processed'),
        (STATUS_FAILED, 'Failed'),
        (STATUS_SKIPPED, 'Skipped'),
        (STATUS_FILTERED, 'Filtered Out'),
    ]

    source = models.ForeignKey(ScrapingSource, on_delete=models.CASCADE, related_name='discovered_urls')
    event = models.ForeignKey(
        'djangoapp.Event',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='discovered_urls',
    )
    url = models.URLField(max_length=1000)
    canonical_url = models.URLField(max_length=1000)
    url_hash = models.CharField(max_length=64, db_index=True)
    discovery_method = models.CharField(max_length=40, default='listing')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    content_hash = models.CharField(max_length=64, blank=True, default='')
    http_status = models.PositiveIntegerField(null=True, blank=True)
    retry_count = models.PositiveIntegerField(default=0)
    last_error = models.TextField(blank=True, default='')
    first_discovered_at = models.DateTimeField(auto_now_add=True)
    last_checked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        app_label = 'djangoapp'
        unique_together = ('source', 'url_hash')
        ordering = ['-last_checked_at', '-first_discovered_at']

    def __str__(self):
        return f"{self.source.slug}: {self.canonical_url[:80]}"


class SourceEvent(models.Model):
    """Provenance record linking an external source observation to a canonical Event."""

    EXTRACTION_SUCCESS = 'success'
    EXTRACTION_PARTIAL = 'partial'
    EXTRACTION_FAILED = 'failed'
    EXTRACTION_SKIPPED = 'skipped'

    EXTRACTION_STATUS_CHOICES = [
        (EXTRACTION_SUCCESS, 'Success'),
        (EXTRACTION_PARTIAL, 'Partial'),
        (EXTRACTION_FAILED, 'Failed'),
        (EXTRACTION_SKIPPED, 'Skipped'),
    ]

    event = models.ForeignKey('djangoapp.Event', on_delete=models.CASCADE, related_name='source_records')
    source = models.ForeignKey(ScrapingSource, on_delete=models.CASCADE, related_name='source_events')
    last_run = models.ForeignKey(
        ScrapingRun,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='source_events',
    )
    source_url = models.URLField(max_length=1000)
    url_hash = models.CharField(max_length=64, db_index=True)
    external_event_id = models.CharField(max_length=255, blank=True, default='')
    extraction_method = models.CharField(max_length=40, default='unknown')
    extraction_status = models.CharField(
        max_length=20,
        choices=EXTRACTION_STATUS_CHOICES,
        default=EXTRACTION_SUCCESS,
        db_index=True,
    )
    extraction_confidence = models.FloatField(default=1.0)
    raw_payload = models.JSONField(default=dict, blank=True)
    normalized_payload = models.JSONField(default=dict, blank=True)
    content_hash = models.CharField(max_length=64, blank=True, default='')
    quality_score = models.FloatField(default=0.0)
    last_source_update = models.DateTimeField(null=True, blank=True)
    first_seen_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField(auto_now=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'djangoapp'
        unique_together = ('source', 'url_hash')
        constraints = [
            models.UniqueConstraint(
                fields=['source', 'external_event_id'],
                condition=~models.Q(external_event_id=''),
                name='uniq_source_external_event_id',
            ),
        ]
        ordering = ['-last_seen_at']

    def __str__(self):
        return f"{self.source.slug} -> {self.event.event_name}"


class ExtractionFailure(models.Model):
    """Structured error log captured during fetch, extraction, validation, or storage."""

    STAGE_FETCH = 'fetch'
    STAGE_ROBOTS = 'robots'
    STAGE_DISCOVERY = 'discovery'
    STAGE_EXTRACTION = 'extraction'
    STAGE_VALIDATION = 'validation'
    STAGE_NORMALIZATION = 'normalization'
    STAGE_AI_FALLBACK = 'ai_fallback'
    STAGE_STORAGE = 'storage'

    STAGE_CHOICES = [
        (STAGE_FETCH, 'Fetch'),
        (STAGE_ROBOTS, 'Robots Policy'),
        (STAGE_DISCOVERY, 'Discovery'),
        (STAGE_EXTRACTION, 'Extraction'),
        (STAGE_VALIDATION, 'Validation'),
        (STAGE_NORMALIZATION, 'Normalization'),
        (STAGE_AI_FALLBACK, 'AI Fallback'),
        (STAGE_STORAGE, 'Storage'),
    ]

    run = models.ForeignKey(
        ScrapingRun,
        on_delete=models.CASCADE,
        related_name='failures',
        null=True,
        blank=True,
    )
    source = models.ForeignKey(ScrapingSource, on_delete=models.CASCADE, related_name='failures')
    source_event = models.ForeignKey(
        SourceEvent,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='failures',
    )
    discovered_url = models.ForeignKey(
        DiscoveredEventURL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='failures',
    )
    url = models.URLField(max_length=1000, blank=True, default='')
    stage = models.CharField(max_length=30, choices=STAGE_CHOICES, default=STAGE_EXTRACTION)
    error_type = models.CharField(max_length=100)
    error_message = models.TextField()
    traceback_excerpt = models.TextField(blank=True, default='')
    retry_count = models.PositiveIntegerField(default=0)
    resolved = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = 'djangoapp'
        ordering = ['-created_at']

    def __str__(self):
        return f"[{self.stage}] {self.source.slug}: {self.error_type}"


class EventReview(models.Model):
    """Moderation and deduplication queue for flagged or borderline extracted events."""

    TYPE_LOW_CONFIDENCE = 'low_confidence'
    TYPE_POSSIBLE_DUPLICATE = 'possible_duplicate'
    TYPE_CITY_MISMATCH = 'city_mismatch'
    TYPE_NEEDS_VERIFICATION = 'needs_verification'
    TYPE_SUSPICIOUS_CONTENT = 'suspicious_content'

    TYPE_CHOICES = [
        (TYPE_LOW_CONFIDENCE, 'Low Confidence / Incomplete'),
        (TYPE_POSSIBLE_DUPLICATE, 'Possible Duplicate Candidate'),
        (TYPE_CITY_MISMATCH, 'City Verification Needed'),
        (TYPE_NEEDS_VERIFICATION, 'Manual Verification Needed'),
        (TYPE_SUSPICIOUS_CONTENT, 'Suspicious / Non-Tech Content'),
    ]

    STATUS_PENDING = 'pending'
    STATUS_APPROVED = 'approved'
    STATUS_MERGED = 'merged'
    STATUS_REJECTED = 'rejected'

    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending Review'),
        (STATUS_APPROVED, 'Approved & Published'),
        (STATUS_MERGED, 'Merged with Existing Event'),
        (STATUS_REJECTED, 'Rejected'),
    ]

    event = models.ForeignKey(
        'djangoapp.Event',
        on_delete=models.CASCADE,
        related_name='reviews',
        null=True,
        blank=True,
    )
    candidate_duplicate_of = models.ForeignKey(
        'djangoapp.Event',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='duplicate_review_candidates',
    )
    source = models.ForeignKey(
        ScrapingSource,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviews',
    )
    review_type = models.CharField(max_length=35, choices=TYPE_CHOICES, default=TYPE_NEEDS_VERIFICATION)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    similarity_score = models.FloatField(null=True, blank=True)
    details = models.JSONField(default=dict, blank=True)
    notes = models.TextField(blank=True, default='')
    reviewed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='event_reviews',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        app_label = 'djangoapp'
        ordering = ['status', '-created_at']

    def __str__(self):
        return f"{self.get_review_type_display()} ({self.status})"


class ModelExecutionLog(models.Model):
    """Audit log for optional AI/LLM extraction, classification, and similarity invocations."""

    TASK_EXTRACTION = 'extraction'
    TASK_CLASSIFICATION = 'classification'
    TASK_DEDUP = 'dedup_adjudication'
    TASK_EMBEDDING = 'embedding'

    TASK_CHOICES = [
        (TASK_EXTRACTION, 'Structured Extraction Fallback'),
        (TASK_CLASSIFICATION, 'Topic Classification'),
        (TASK_DEDUP, 'Deduplication Adjudication'),
        (TASK_EMBEDDING, 'Semantic Similarity'),
    ]

    run = models.ForeignKey(
        ScrapingRun,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ai_logs',
    )
    source = models.ForeignKey(
        ScrapingSource,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ai_logs',
    )
    provider = models.CharField(max_length=40)
    model_name = models.CharField(max_length=120)
    task_type = models.CharField(max_length=30, choices=TASK_CHOICES, default=TASK_EXTRACTION)
    success = models.BooleanField(default=True)
    latency_ms = models.PositiveIntegerField(default=0)
    prompt_chars = models.PositiveIntegerField(default=0)
    response_chars = models.PositiveIntegerField(default=0)
    error_message = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = 'djangoapp'
        ordering = ['-created_at']

    def __str__(self):
        status = 'OK' if self.success else 'ERR'
        return f"{self.provider}/{self.model_name} [{self.task_type}] {status}"
