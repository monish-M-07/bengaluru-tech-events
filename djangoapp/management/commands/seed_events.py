from django.core.management.base import BaseCommand
from djangoapp.models import Event


class Command(BaseCommand):
    help = "Seeds realistic Bengaluru tech events into the database if not already present."

    def handle(self, *args, **options):
        samples = [
            {
                "event_name": "AI & Cloud Connect Bengaluru",
                "date": "2026-12-05",
                "time": "16:30:00",
                "location": "Indiranagar 100ft Road, Bengaluru",
                "source": "Meetup",
                "category": Event.CATEGORY_AI,
                "description": "Deep dive into production LLM systems, vector search, and scalable cloud inference with Bengaluru engineering leaders.",
            },
            {
                "event_name": "GenAI Agents & Evaluation Workshop",
                "date": "2026-12-05",
                "time": "10:30:00",
                "location": "Church Street, Bengaluru",
                "source": "Luma",
                "category": Event.CATEGORY_AI,
                "description": "Hands-on engineering session focused on agentic workflows, tool calling reliability, and eval frameworks.",
            },
            {
                "event_name": "Cloud Native & Kubernetes Meetup",
                "date": "2026-12-12",
                "time": "10:30:00",
                "location": "Koramangala 4th Block, Bengaluru",
                "source": "CNCF Bengaluru",
                "category": Event.CATEGORY_CLOUD,
                "description": "Hands-on workshop covering Kubernetes autoscaling, observability with OpenTelemetry, and GitOps workflows.",
            },
            {
                "event_name": "Startup Engineering & Architecture Stories",
                "date": "2026-12-12",
                "time": "18:00:00",
                "location": "HSR Layout Sector 2, Bengaluru",
                "source": "Hasgeek",
                "category": Event.CATEGORY_MEETUP,
                "description": "Candid engineering talks from Bengaluru startup CTOs on scaling systems from 10k to 10M users.",
            },
            {
                "event_name": "GDG Bengaluru DevTalks & Web Performance",
                "date": "2026-12-18",
                "time": "18:00:00",
                "location": "MG Road, Bengaluru",
                "source": "GDG Bengaluru",
                "category": Event.CATEGORY_WEB,
                "description": "Lightning talks on modern web architecture, Python backend performance, and developer tooling.",
            },
            {
                "event_name": "Applied Data Science & ML Summit",
                "date": "2026-12-22",
                "time": "09:30:00",
                "location": "Whitefield Tech Park, Bengaluru",
                "source": "PyData BLR",
                "category": Event.CATEGORY_DATA,
                "description": "Real-world case studies in feature engineering, MLOps pipelines, and model evaluation at scale.",
            },
            {
                "event_name": "Python & Django Systems Meetup",
                "date": "2026-12-22",
                "time": "17:00:00",
                "location": "Bellandur ORR, Bengaluru",
                "source": "BangPypers",
                "category": Event.CATEGORY_WEB,
                "description": "Monthly meetup for Python developers exploring async Django, database indexing, and clean testing patterns.",
            },
        ]

        created_count = 0
        for item in samples:
            _, created = Event.objects.get_or_create(
                event_name=item["event_name"],
                defaults=item,
            )
            if created:
                created_count += 1

        self.stdout.write(self.style.SUCCESS(f"Seeded {created_count} new Bengaluru tech event(s)."))
