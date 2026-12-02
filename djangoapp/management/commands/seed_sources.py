from django.core.management.base import BaseCommand

from djangoapp.models import Event, ScrapingSource


DEFAULT_BENGALURU_SOURCES = [
    {
        'name': 'Luma Bengaluru',
        'slug': 'luma-bengaluru',
        'connector_type': ScrapingSource.CONNECTOR_JSON_LD,
        'base_url': 'https://luma.com/bengaluru',
        'discovery_urls': ['https://luma.com/bengaluru'],
        'city': 'Bengaluru',
        'default_category': Event.CATEGORY_AI,
        'trust_score': 0.85,
        'is_active': True,
        'respect_robots_txt': True,
        'requires_browser': False,
        'rate_limit_seconds': 2.0,
        'max_pages_per_run': 25,
        'scrape_interval_minutes': 360,
        'config_json': {
            'same_domain_only': False,
            'discover_child_links': False,
            'notes': 'Schema.org ItemList JSON-LD discovery from public Bengaluru Luma directory.',
        },
        'notes': 'Verified public JSON-LD Bengaluru events calendar.',
    },
    {
        'name': 'Meetup Bengaluru Tech',
        'slug': 'meetup-bengaluru-tech',
        'connector_type': ScrapingSource.CONNECTOR_JSON_LD,
        'base_url': 'https://www.meetup.com/find/?location=in--Bengaluru&categoryId=546&source=EVENTS',
        'discovery_urls': ['https://www.meetup.com/find/?location=in--Bengaluru&categoryId=546&source=EVENTS'],
        'city': 'Bengaluru',
        'default_category': Event.CATEGORY_MEETUP,
        'trust_score': 0.82,
        'is_active': True,
        'respect_robots_txt': True,
        'requires_browser': False,
        'rate_limit_seconds': 2.0,
        'max_pages_per_run': 25,
        'scrape_interval_minutes': 360,
        'config_json': {
            'same_domain_only': True,
            'discover_child_links': False,
            'url_include_patterns': [r'/events/'],
        },
        'notes': 'Verified public Meetup Technology category feed for Bengaluru.',
    },
    {
        'name': 'Eventbrite Bengaluru Tech',
        'slug': 'eventbrite-bengaluru-tech',
        'connector_type': ScrapingSource.CONNECTOR_JSON_LD,
        'base_url': 'https://www.eventbrite.com/b/india--bangalore/science-and-tech/',
        'discovery_urls': ['https://www.eventbrite.com/b/india--bangalore/science-and-tech/'],
        'city': 'Bengaluru',
        'default_category': Event.CATEGORY_CLOUD,
        'trust_score': 0.78,
        'is_active': True,
        'respect_robots_txt': True,
        'requires_browser': False,
        'rate_limit_seconds': 2.0,
        'max_pages_per_run': 25,
        'scrape_interval_minutes': 360,
        'config_json': {
            'same_domain_only': True,
            'discover_child_links': False,
            'url_include_patterns': [r'/e/'],
            'url_exclude_patterns': [r'/d/', r'/help', r'/support'],
        },
        'notes': 'Verified public Eventbrite Science & Tech directory for Bengaluru.',
    },
    {
        'name': 'FOSS United Events',
        'slug': 'foss-united-events',
        'connector_type': ScrapingSource.CONNECTOR_HYBRID,
        'base_url': 'https://fossunited.org/events',
        'discovery_urls': ['https://fossunited.org/events'],
        'city': 'Bengaluru',
        'default_category': Event.CATEGORY_WEB,
        'trust_score': 0.90,
        'is_active': False,
        'respect_robots_txt': True,
        'requires_browser': False,
        'rate_limit_seconds': 2.0,
        'max_pages_per_run': 10,
        'scrape_interval_minutes': 720,
        'config_json': {
            'same_domain_only': True,
            'url_include_patterns': [r'/c/bengaluru', r'/events/'],
            'url_exclude_patterns': [r'/login', r'/signup'],
        },
        'notes': 'Pre-registered community source (enable after testing detail-page selectors/network availability).',
    },
]


class Command(BaseCommand):
    help = "Seed verified Bengaluru public tech event ScrapingSource configurations idempotently."

    def handle(self, *args, **options):
        created_count = 0
        updated_count = 0
        for item in DEFAULT_BENGALURU_SOURCES:
            slug = item['slug']
            defaults = {k: v for k, v in item.items() if k != 'slug'}
            obj, created = ScrapingSource.objects.update_or_create(slug=slug, defaults=defaults)
            if created:
                created_count += 1
            else:
                updated_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Configured Bengaluru scraping sources: {created_count} created, {updated_count} updated."
            )
        )
