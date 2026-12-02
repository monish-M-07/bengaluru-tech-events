from datetime import timedelta
import logging
import time
import traceback
from typing import List, Optional

from django.contrib.auth.models import User
from django.utils import timezone

from djangoapp.models import (
    DiscoveredEventURL,
    Event,
    ExtractionFailure,
    ScrapingRun,
    ScrapingSource,
)
from ..services.deduplication import persist_normalized_event
from ..services.normalization import normalize_candidate
from ..services.validation import validate_normalized_event
from ..utils.http_client import PoliteHttpClient
from ..utils.url_utils import url_sha256
from .registry import SourceRegistry, default_registry


logger = logging.getLogger('djangoapp.scraping')


class ScraperOrchestrator:
    """
    Coordinates end-to-end collection across configured sources:
      1. Connector resolution via SourceRegistry
      2. URL/inline event discovery
      3. Per-target error-isolated extraction
      4. Normalization, classification & quality scoring
      5. Strict schema & domain validation
      6. Multi-stage deduplication & manual-field-preserving storage
      7. Health/failure/run metrics persistence
    """

    def __init__(
        self,
        *,
        registry: Optional[SourceRegistry] = None,
        http_client: Optional[PoliteHttpClient] = None,
    ) -> None:
        self.registry = registry or default_registry
        self.http_client = http_client or PoliteHttpClient()

    def run_source(
        self,
        source: ScrapingSource,
        *,
        limit: int = 20,
        dry_run: bool = False,
        triggered_by: str = 'cli',
        user: Optional[User] = None,
        force: bool = False,
        verbose: bool = False,
    ) -> ScrapingRun:
        started_monotonic = time.monotonic()
        run = ScrapingRun(
            source=source,
            triggered_by=triggered_by,
            triggered_by_user=user,
            dry_run=dry_run,
            status=ScrapingRun.STATUS_RUNNING,
        )
        if not dry_run:
            run.save()

        if not source.is_active and not force:
            run.status = ScrapingRun.STATUS_SKIPPED
            run.error_summary = f"Source '{source.slug}' is inactive (pass force=True to override)."
            run.finished_at = timezone.now()
            run.duration_seconds = round(time.monotonic() - started_monotonic, 3)
            if not dry_run:
                run.save()
            return run

        connector = self.registry.build_connector(source, http_client=self.http_client)
        effective_limit = min(max(1, limit), max(1, source.max_pages_per_run))

        try:
            targets = connector.discover(limit=effective_limit)
        except Exception as exc:
            run.failures_count += 1
            run.status = ScrapingRun.STATUS_FAILED
            run.error_summary = f"Discovery failed: {exc}"
            run.finished_at = timezone.now()
            run.duration_seconds = round(time.monotonic() - started_monotonic, 3)
            if not dry_run:
                ExtractionFailure.objects.create(
                    run=run,
                    source=source,
                    url=source.base_url,
                    stage=ExtractionFailure.STAGE_DISCOVERY,
                    error_type=type(exc).__name__,
                    error_message=str(exc),
                    traceback_excerpt=traceback.format_exc()[-1500:],
                )
                self._update_source_health(source, had_success=False, had_failures=True)
                run.save()
            return run

        run.urls_discovered = len(targets)

        for target in targets:
            run.urls_processed += 1
            u_hash = url_sha256(target.canonical_url)
            discovered_obj = None
            if not dry_run:
                discovered_obj, _ = DiscoveredEventURL.objects.get_or_create(
                    source=source,
                    url_hash=u_hash,
                    defaults={
                        'url': target.url[:1000],
                        'canonical_url': target.canonical_url[:1000],
                        'discovery_method': target.discovery_method[:40],
                    },
                )

            try:
                candidates = connector.extract_target(target)
                if not candidates:
                    if not dry_run and discovered_obj:
                        discovered_obj.status = DiscoveredEventURL.STATUS_SKIPPED
                        discovered_obj.last_checked_at = timezone.now()
                        discovered_obj.save()
                    continue

                run.events_extracted += len(candidates)
                target_processed_any = False

                for cand in candidates:
                    normalized = normalize_candidate(cand, source=source)
                    if normalized is None:
                        if verbose:
                            logger.info("Skipped candidate '%s' (no valid event date)", cand.title)
                        continue

                    valid, reason = validate_normalized_event(normalized)
                    if not valid:
                        run.failures_count += 1
                        if not dry_run:
                            ExtractionFailure.objects.create(
                                run=run,
                                source=source,
                                url=target.url[:1000],
                                stage=ExtractionFailure.STAGE_VALIDATION,
                                error_type='ValidationError',
                                error_message=reason,
                            )
                        continue

                    decision = persist_normalized_event(
                        normalized,
                        source=source,
                        run=run if not dry_run else None,
                        dry_run=dry_run,
                    )
                    target_processed_any = True

                    if decision.action == 'created':
                        run.events_created += 1
                    elif decision.action == 'updated':
                        run.events_updated += 1
                    elif decision.action == 'skipped':
                        run.duplicates_skipped += 1

                    if verbose:
                        logger.info(
                            "[%s] %s -> %s (%s, q=%.2f)",
                            source.slug,
                            normalized.event_name,
                            decision.action.upper(),
                            decision.match_stage,
                            normalized.quality_score,
                        )

                if not dry_run and discovered_obj:
                    discovered_obj.status = (
                        DiscoveredEventURL.STATUS_PROCESSED if target_processed_any else DiscoveredEventURL.STATUS_SKIPPED
                    )
                    discovered_obj.last_checked_at = timezone.now()
                    discovered_obj.save()

            except Exception as exc:
                run.failures_count += 1
                logger.warning("Extraction failed for %s (%s): %s", target.url, source.slug, exc)
                if not dry_run:
                    ExtractionFailure.objects.create(
                        run=run,
                        source=source,
                        url=target.url[:1000],
                        stage=ExtractionFailure.STAGE_EXTRACTION,
                        error_type=type(exc).__name__,
                        error_message=str(exc),
                        traceback_excerpt=traceback.format_exc()[-1500:],
                    )
                    if discovered_obj:
                        discovered_obj.status = DiscoveredEventURL.STATUS_FAILED
                        discovered_obj.retry_count += 1
                        discovered_obj.last_checked_at = timezone.now()
                        discovered_obj.save()

        had_success = (run.events_extracted > 0 or run.urls_discovered == 0) and run.failures_count == 0
        if run.failures_count > 0 and (run.events_created + run.events_updated + run.events_extracted) == 0 and run.urls_processed > 0:
            run.status = ScrapingRun.STATUS_FAILED
        elif run.failures_count > 0:
            run.status = ScrapingRun.STATUS_PARTIAL
        else:
            run.status = ScrapingRun.STATUS_COMPLETED

        run.finished_at = timezone.now()
        run.duration_seconds = round(time.monotonic() - started_monotonic, 3)

        if not dry_run:
            self._update_source_health(
                source,
                had_success=had_success or (run.events_extracted > 0),
                had_failures=(run.failures_count > 0),
            )
            run.save()

        return run

    def run_all_active(
        self,
        *,
        limit_per_source: int = 20,
        dry_run: bool = False,
        triggered_by: str = 'cli',
        user: Optional[User] = None,
        verbose: bool = False,
    ) -> List[ScrapingRun]:
        sources = list(ScrapingSource.objects.filter(is_active=True).order_by('id'))
        runs: List[ScrapingRun] = []
        for source in sources:
            runs.append(
                self.run_source(
                    source,
                    limit=limit_per_source,
                    dry_run=dry_run,
                    triggered_by=triggered_by,
                    user=user,
                    verbose=verbose,
                )
            )
        return runs

    @staticmethod
    def expire_past_events(grace_days: int = 1) -> int:
        """Transition outdated published events cleanly into 'expired' lifecycle state."""
        cutoff = timezone.localdate() - timedelta(days=max(0, grace_days))
        return Event.objects.filter(
            status=Event.STATUS_PUBLISHED,
            date__lt=cutoff,
        ).update(status=Event.STATUS_EXPIRED)

    @staticmethod
    def _update_source_health(source: ScrapingSource, *, had_success: bool, had_failures: bool) -> None:
        now = timezone.now()
        source.last_run_at = now
        if had_success and not had_failures:
            source.last_success_at = now
            source.consecutive_failures = 0
            source.health_status = ScrapingSource.HEALTH_HEALTHY
        elif had_success and had_failures:
            source.last_success_at = now
            source.health_status = ScrapingSource.HEALTH_DEGRADED
        else:
            source.consecutive_failures += 1
            source.health_status = (
                ScrapingSource.HEALTH_FAILING
                if source.consecutive_failures >= 3
                else ScrapingSource.HEALTH_DEGRADED
            )
        source.save(update_fields=['last_run_at', 'last_success_at', 'consecutive_failures', 'health_status', 'updated_at'])
