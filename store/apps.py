from django.apps import AppConfig


class StoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "store"

    def ready(self):
        # Registers the sign-in hook that merges guest shopping data.
        from . import signals  # noqa: F401
