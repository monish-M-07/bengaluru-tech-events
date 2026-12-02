import time

from django.core.management.base import BaseCommand, CommandError

from djangoapp.models import ScrapingSource
from djangoapp.scraping.core.orchestrator import ScraperOrchestrator
from djangoapp.scraping.core.scheduler import run_due_sources_job


class Command(BaseCommand):
    help = "Run automated Bengaluru tech event scraping across configured external sources."

    def add_arguments(self, parser):
        parser.add_argument(
            '--source',
            type=str,
            help='Slug or numeric ID of a single ScrapingSource to run.',
        )
        parser.add_argument(
            '--all',
            action='store_true',
            help='Run all active configured ScrapingSource records.',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Discover, extract, normalize, and score without saving Event records to database.',
        )
        parser.add_argument(
            '--limit',
            type=int,
            default=20,
            help='Maximum number of targets/events to inspect per source (default: 20).',
        )
        parser.add_argument(
            '--force',
            action='store_true',
            help='Run even if the targeted source is marked inactive.',
        )
        parser.add_argument(
            '--expire-past',
            action='store_true',
            help='Mark past published events as expired prior to collecting.',
        )
        parser.add_argument(
            '--schedule',
            action='store_true',
            help='Run continuously in scheduler mode polling due sources cleanly.',
        )
        parser.add_argument(
            '--interval-seconds',
            type=int,
            default=900,
            help='Polling interval in seconds when --schedule is used (default: 900).',
        )
        parser.add_argument(
            '--verbose',
            action='store_true',
            help='Print verbose per-event extraction and deduplication diagnostics.',
        )

    def handle(self, *args, **options):
        orchestrator = ScraperOrchestrator()
        dry_run = bool(options['dry_run'])
        limit = max(1, int(options['limit']))
        verbose = bool(options['verbose'])
        force = bool(options['force'])

        if options['expire_past'] and not dry_run:
            expired_count = orchestrator.expire_past_events(grace_days=1)
            self.stdout.write(self.style.NOTICE(f"Expired {expired_count} past published event(s)."))

        if options['schedule']:
            interval = max(30, int(options['interval_seconds']))
            self.stdout.write(self.style.SUCCESS(f"Starting foreground scheduler loop (poll every {interval}s). Ctrl+C to stop."))
            try:
                while True:
                    run_due_sources_job()
                    time.sleep(interval)
            except KeyboardInterrupt:
                self.stdout.write(self.style.WARNING("Scheduler stopped by user."))
            return

        source_arg = options.get('source')
        if source_arg:
            if source_arg.isdigit():
                source = ScrapingSource.objects.filter(pk=int(source_arg)).first()
            else:
                source = ScrapingSource.objects.filter(slug=source_arg).first()

            if source is None:
                raise CommandError(f"ScrapingSource '{source_arg}' not found.")

            run = orchestrator.run_source(
                source,
                limit=limit,
                dry_run=dry_run,
                triggered_by='cli',
                force=force,
                verbose=verbose,
            )
            self._print_run_summary(run, dry_run=dry_run)
            return

        if options['all'] or not source_arg:
            active_count = ScrapingSource.objects.filter(is_active=True).count()
            if active_count == 0:
                self.stdout.write(
                    self.style.WARNING(
                        "No active ScrapingSource records configured yet. Run 'python manage.py seed_sources' first."
                    )
                )
                return

            runs = orchestrator.run_all_active(
                limit_per_source=limit,
                dry_run=dry_run,
                triggered_by='cli',
                verbose=verbose,
            )
            for run in runs:
                self._print_run_summary(run, dry_run=dry_run)

    def _print_run_summary(self, run, *, dry_run: bool) -> None:
        prefix = '[DRY-RUN] ' if dry_run else ''
        source_label = run.source.slug if run.source else 'all'
        msg = (
            f"{prefix}{source_label}: status={run.status} | discovered={run.urls_discovered} "
            f"processed={run.urls_processed} extracted={run.events_extracted} "
            f"created={run.events_created} updated={run.events_updated} "
            f"skipped={run.duplicates_skipped} failures={run.failures_count} "
            f"({run.duration_seconds}s)"
        )
        if run.error_summary:
            msg += f" | error={run.error_summary}"
        style = self.style.SUCCESS if run.failures_count == 0 else self.style.WARNING
        self.stdout.write(style(msg))
