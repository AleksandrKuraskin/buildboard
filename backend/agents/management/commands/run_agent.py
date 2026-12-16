"""Management command to run any registered BuildBoard agent (e.g., via cron)."""

from django.core.management.base import BaseCommand, CommandError

from agents.services import AGENT_REGISTRY


class Command(BaseCommand):
    help = "Run a registered BuildBoard agent by name."

    def add_arguments(self, parser):
        parser.add_argument(
            "agent_name",
            type=str,
            help=f"One of: {', '.join(sorted(AGENT_REGISTRY.keys()))}",
        )

    def handle(self, *args, **options):
        agent_name = options["agent_name"]
        agent_cls = AGENT_REGISTRY.get(agent_name)
        if agent_cls is None:
            raise CommandError(
                f"Unknown agent '{agent_name}'. Available: {', '.join(sorted(AGENT_REGISTRY.keys()))}"
            )
        run_log = agent_cls().run()
        self.stdout.write(
            self.style.SUCCESS(
                f"[{run_log.agent_name}] {run_log.status}: {run_log.summary}"
            )
        )
