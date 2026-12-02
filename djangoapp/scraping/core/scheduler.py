from datetime import timedelta
import logging
import os
import sys
import threading

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone


logger = logging.getLogger('djangoapp.scraping')

_scheduler_lock = threading.Lock()
_scheduler_instance: BackgroundScheduler | None = None


def run_due_sources_job() -> None:
    """Periodic job that runs active ScrapingSource records whose interval has elapsed and expires stale events."""
    from djangoapp.models import ScrapingSource
    from .orchestrator import ScraperOrchestrator

    close_old_connections()
    try:
        orchestrator = ScraperOrchestrator()
        expired = orchestrator.expire_past_events(grace_days=1)
        if expired:
            logger.info("Lifecycle cleanup marked %s past event(s) expired.", expired)

        now = timezone.now()
        for source in ScrapingSource.objects.filter(is_active=True):
            interval = timedelta(minutes=max(15, source.scrape_interval_minutes))
            if source.last_run_at is not None and (now - source.last_run_at) < interval:
                continue
            try:
                orchestrator.run_source(source, limit=source.max_pages_per_run, triggered_by='scheduler')
            except Exception as exc:
                logger.exception("Scheduled run failed for source %s: %s", source.slug, exc)
    finally:
        close_old_connections()


def start_background_scheduler_if_enabled() -> bool:
    """
    Start APScheduler safely in web server mode only when SCRAPING_SCHEDULER_ENABLED=true,
    skipping management commands (migrate, test, makemigrations) and dev-reloader parent process.
    """
    global _scheduler_instance

    cfg = getattr(settings, 'SCRAPING_SETTINGS', {})
    if not cfg.get('SCHEDULER_ENABLED', False):
        return False

    argv_cmds = set(sys.argv[1:2])
    if argv_cmds.intersection({'migrate', 'makemigrations', 'test', 'collectstatic', 'shell', 'check'}):
        return False

    # Avoid double-start in Django's runserver autoreloader parent process
    if 'runserver' in sys.argv and os.environ.get('RUN_MAIN') != 'true':
        return False

    with _scheduler_lock:
        if _scheduler_instance is not None and _scheduler_instance.running:
            return True

        scheduler = BackgroundScheduler(timezone='Asia/Kolkata')
        scheduler.add_job(
            run_due_sources_job,
            trigger=IntervalTrigger(minutes=15),
            id='bengaluru_tech_due_scrape_job',
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        scheduler.start()
        _scheduler_instance = scheduler
        logger.info("APScheduler started (checking due scraping sources every 15 minutes).")
        return True
