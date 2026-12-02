from django.apps import AppConfig


class DjangoappConfig(AppConfig):
    name = "djangoapp"

    def ready(self):
        from .scraping.core.scheduler import start_background_scheduler_if_enabled

        start_background_scheduler_if_enabled()
