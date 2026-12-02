import hashlib
from urllib.parse import urlparse
from django.db import migrations


def backfill_foundation_fields(apps, schema_editor):
    ScrapingSource = apps.get_model('djangoapp', 'ScrapingSource')
    Event = apps.get_model('djangoapp', 'Event')

    for src in ScrapingSource.objects.all():
        if not src.domain and src.base_url:
            src.domain = (urlparse(src.base_url).hostname or '').lower()
            src.save(update_fields=['domain'])

    for ev in Event.objects.all():
        changed_fields = []
        if ev.registration_url and not ev.registration_url_hash:
            ev.registration_url_hash = hashlib.sha256(ev.registration_url.strip().encode('utf-8')).hexdigest()
            changed_fields.append('registration_url_hash')
        if ev.event_origin == 'manual' and not ev.extraction_method:
            ev.extraction_method = 'manual'
            changed_fields.append('extraction_method')
        if changed_fields:
            ev.save(update_fields=changed_fields)


class Migration(migrations.Migration):

    dependencies = [
        ('djangoapp', '0006_alter_event_options_alter_scrapingsource_options_and_more'),
    ]

    operations = [
        migrations.RunPython(backfill_foundation_fields, migrations.RunPython.noop),
    ]
