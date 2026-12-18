from django.apps import AppConfig


class AgentsConfig(AppConfig):
    name = "agents"

    def ready(self) -> None:
        from .scheduler import start_parts_fetch_scheduler

        start_parts_fetch_scheduler()
