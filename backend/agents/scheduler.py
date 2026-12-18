"""Background scheduler for running PartsFetchAgent in dev (`runserver`) and production.

Ensures at most one process runs the periodic fetch loop across Gunicorn/ASGI workers
via a non-blocking advisory file lock (`fcntl.flock`), while never blocking server startup.
"""

from __future__ import annotations

import atexit
import logging
import os
import sys
import threading
from datetime import timedelta
from pathlib import Path
from typing import Mapping, Sequence

from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows fallback
    fcntl = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

NON_SERVER_COMMANDS = {
    "check",
    "collectstatic",
    "createsuperuser",
    "dbshell",
    "diffsettings",
    "dumpdata",
    "flush",
    "inspectdb",
    "loaddata",
    "makemigrations",
    "migrate",
    "run_agent",
    "sendtestemail",
    "shell",
    "showmigrations",
    "sqlflush",
    "sqlmigrate",
    "sqlsequencereset",
    "squashmigrations",
    "test",
    "testserver",
}


def should_autostart_scheduler(
    argv: Sequence[str] | None = None,
    environ: Mapping[str, str] | None = None,
) -> bool:
    """Return True if the current process should auto-start the PartsFetch background thread."""
    if not getattr(settings, "PARTS_FETCH_AUTO_START", True):
        return False

    args = list(sys.argv if argv is None else argv)
    env = os.environ if environ is None else environ
    if not args:
        return False

    prog = os.path.basename(args[0]).lower()
    if "pytest" in prog:
        return False

    # Running via `python manage.py <command>`
    if prog == "manage.py" or (len(args) >= 2 and args[1] in NON_SERVER_COMMANDS | {"runserver"}):
        subcommand = args[1] if len(args) >= 2 else ""
        if subcommand == "runserver":
            if "--noreload" in args:
                return True
            # Under Django's autoreloader, only start in the child serving process.
            return env.get("RUN_MAIN") == "true"
        return False

    # Production WSGI / ASGI servers (gunicorn, uvicorn, daphne, uwsgi, etc.)
    return True


class PartsFetchScheduler:
    """Daemon thread that periodically runs PartsFetchAgent with cross-process locking."""

    def __init__(
        self,
        *,
        interval_seconds: int | None = None,
        startup_delay_seconds: int | None = None,
        lock_file: str | None = None,
    ):
        self.interval_seconds = (
            interval_seconds
            if interval_seconds is not None
            else int(getattr(settings, "PARTS_FETCH_INTERVAL_SECONDS", 3600))
        )
        self.startup_delay_seconds = (
            startup_delay_seconds
            if startup_delay_seconds is not None
            else int(getattr(settings, "PARTS_FETCH_STARTUP_DELAY_SECONDS", 5))
        )
        self.lock_file = lock_file or str(
            getattr(settings, "PARTS_FETCH_LOCK_FILE", "/tmp/buildboard_parts_fetch.lock")
        )
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock_fh = None

    def _acquire_lock(self) -> bool:
        if fcntl is None:
            return True
        lock_path = Path(self.lock_file)
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(lock_path, "a+")
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            fh.seek(0)
            fh.truncate()
            fh.write(str(os.getpid()))
            fh.flush()
            self._lock_fh = fh
            return True
        except OSError:
            fh.close()
            return False

    def _release_lock(self) -> None:
        if self._lock_fh is None:
            return
        try:
            if fcntl is not None:
                fcntl.flock(self._lock_fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        try:
            self._lock_fh.close()
        except OSError:
            pass
        self._lock_fh = None

    def _seconds_until_next_run(self) -> float:
        """Compute remaining seconds if a recent successful run already populated the DB."""
        from agents.models import AgentRun
        from parts.models import Part

        try:
            if not Part.objects.exists():
                return 0.0
            last_run = (
                AgentRun.objects.filter(
                    agent_name=AgentRun.AgentName.PARTS_FETCH,
                    status=AgentRun.Status.SUCCEEDED,
                    finished_at__isnull=False,
                )
                .order_by("-finished_at")
                .first()
            )
            if last_run is None or last_run.finished_at is None:
                return 0.0
            elapsed = (timezone.now() - last_run.finished_at).total_seconds()
            remaining = self.interval_seconds - elapsed
            return max(0.0, remaining)
        except Exception:
            # DB may not be migrated yet; retry after a short delay
            return float(min(self.interval_seconds, 60))

    def run_once(self) -> None:
        """Execute one PartsFetchAgent cycle safely inside the worker thread."""
        from agents.services import PartsFetchAgent

        close_old_connections()
        try:
            logger.info("PartsFetchScheduler: starting parts_fetch run.")
            run_log = PartsFetchAgent().run()
            logger.info(
                "PartsFetchScheduler: finished [%s] (%d items): %s",
                run_log.status,
                run_log.items_processed,
                run_log.summary,
            )
        except Exception:
            logger.exception("PartsFetchScheduler: parts_fetch run failed.")
        finally:
            close_old_connections()

    def _loop(self) -> None:
        if self.startup_delay_seconds > 0:
            if self._stop_event.wait(self.startup_delay_seconds):
                return

        initial_wait = self._seconds_until_next_run()
        if initial_wait > 0:
            logger.info(
                "PartsFetchScheduler: recent fetch found, next run in %.0fs.",
                initial_wait,
            )
            if self._stop_event.wait(initial_wait):
                return

        while not self._stop_event.is_set():
            self.run_once()
            if self._stop_event.wait(max(1, self.interval_seconds)):
                break

    def start(self) -> bool:
        """Acquire the process lock and start the background scheduler thread."""
        if self._thread is not None and self._thread.is_alive():
            return True
        if not self._acquire_lock():
            logger.info(
                "PartsFetchScheduler: lock '%s' held by another process; skipping duplicate scheduler.",
                self.lock_file,
            )
            return False

        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._loop,
            name="parts-fetch-scheduler",
            daemon=True,
        )
        self._thread.start()
        atexit.register(self.stop)
        logger.info(
            "PartsFetchScheduler: started (interval=%ds, startup_delay=%ds).",
            self.interval_seconds,
            self.startup_delay_seconds,
        )
        return True

    def stop(self) -> None:
        """Signal the background thread to stop and release the process lock."""
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2)
        self._release_lock()


_scheduler_instance: PartsFetchScheduler | None = None
_scheduler_lock = threading.Lock()


def start_parts_fetch_scheduler() -> bool:
    """Start the process-wide PartsFetchScheduler singleton if eligible."""
    global _scheduler_instance
    if not should_autostart_scheduler():
        return False
    with _scheduler_lock:
        if _scheduler_instance is None:
            _scheduler_instance = PartsFetchScheduler()
        return _scheduler_instance.start()
