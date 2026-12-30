from django.apps import AppConfig


class FinderConfig(AppConfig):
    name = 'finder'
    verbose_name = 'Поиск по фото'

    def ready(self):
        from . import signals  # noqa: F401
