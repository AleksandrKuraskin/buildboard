"""Management command to run any registered BuildBoard agent once or in a continuous loop."""

import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from agents.services import AGENT_REGISTRY


class Command(BaseCommand):
    help = "Run a registered BuildBoard agent once or continuously (--loop)."

    def add_arguments(self, parser):
        parser.add_argument(
            "agent_name",
            type=str,
            help=f"One of: {', '.join(sorted(AGENT_REGISTRY.keys()))}",
        )
        parser.add_argument(
            "--loop",
            action="store_true",
            help="Keep running the agent periodically in this terminal (useful as a dedicated worker).",
        )
        parser.add_argument(
            "--interval",
            type=int,
            default=None,
            help="Seconds to sleep between runs when --loop is enabled (default: PARTS_FETCH_INTERVAL_SECONDS).",
        )
        parser.add_argument(
            "--retailers",
            nargs="+",
            default=None,
            help="(parts_fetch) Limit fetch to specific retailers (e.g. xkom morele rtvagd mediamarkt mediaexpert).",
        )
        parser.add_argument(
            "--categories",
            nargs="+",
            default=None,
            help="(parts_fetch) Limit fetch to specific categories (e.g. cpu gpu motherboard ram storage psu case cooling).",
        )
        parser.add_argument(
            "--max-pages",
            type=int,
            default=None,
            help="(parts_fetch) Max pages to fetch per category per retailer.",
        )
        parser.add_argument(
            "--no-dedup",
            action="store_true",
            help="(parts_fetch) Skip LLM cross-retailer deduplication.",
        )
        parser.add_argument(
            "--no-details",
            action="store_true",
            help="(parts_fetch) Skip product detail page enrichment (presentation images, ratings, full specs).",
        )
        parser.add_argument(
            "--detail-limit",
            type=int,
            default=None,
            help="(parts_fetch) Max number of product detail pages to enrich per run.",
        )
        parser.add_argument(
            "--no-benchmarks",
            action="store_true",
            help="(parts_fetch) Skip open-source benchmark enrichment.",
        )
        parser.add_argument(
            "--with-summaries",
            action="store_true",
            help="(parts_fetch) Also generate Gemini AI summaries for parts missing one.",
        )
        parser.add_argument(
            "--no-summaries",
            action="store_true",
            help="(parts_fetch) Skip Gemini AI summary generation.",
        )

    def _build_agent_kwargs(self, agent_name: str, options: dict) -> dict:
        if agent_name != "parts_fetch":
            return {}
        kwargs = {}
        if options.get("retailers"):
            kwargs["retailers"] = options["retailers"]
        if options.get("categories"):
            kwargs["categories"] = options["categories"]
        if options.get("max_pages") is not None:
            kwargs["max_pages"] = options["max_pages"]
        if options.get("no_dedup"):
            kwargs["run_dedup"] = False
        if options.get("no_details"):
            kwargs["fetch_details"] = False
        if options.get("detail_limit") is not None:
            kwargs["detail_limit"] = options["detail_limit"]
        if options.get("no_benchmarks"):
            kwargs["run_benchmarks"] = False
        if options.get("with_summaries"):
            kwargs["generate_summaries"] = True
        elif options.get("no_summaries"):
            kwargs["generate_summaries"] = False
        return kwargs

    def handle(self, *args, **options):
        agent_name = options["agent_name"]
        agent_cls = AGENT_REGISTRY.get(agent_name)
        if agent_cls is None:
            raise CommandError(
                f"Unknown agent '{agent_name}'. Available: {', '.join(sorted(AGENT_REGISTRY.keys()))}"
            )

        agent_kwargs = self._build_agent_kwargs(agent_name, options)
        loop = options["loop"]
        interval = options["interval"]
        if interval is None:
            interval = int(getattr(settings, "PARTS_FETCH_INTERVAL_SECONDS", 3600))

        while True:
            close_old_connections()
            try:
                run_log = agent_cls().run(**agent_kwargs)
                self.stdout.write(
                    self.style.SUCCESS(
                        f"[{run_log.agent_name}] {run_log.status}: {run_log.summary}"
                    )
                )
            except KeyboardInterrupt:
                self.stdout.write(self.style.WARNING("Stopped by user."))
                break
            except Exception as exc:
                if not loop:
                    raise
                self.stderr.write(self.style.ERROR(f"[{agent_name}] run failed: {exc}"))
            finally:
                close_old_connections()

            if not loop:
                break

            self.stdout.write(f"Sleeping {interval}s before next {agent_name} run...")
            try:
                time.sleep(max(1, interval))
            except KeyboardInterrupt:
                self.stdout.write(self.style.WARNING("Stopped by user."))
                break
