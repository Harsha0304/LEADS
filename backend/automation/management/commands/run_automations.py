import time

from django.core.management.base import BaseCommand

from automation.engine import run_cycle


class Command(BaseCommand):
    help = "Run time-based automations once, or every 60s with --loop (run as the 'worker' service)."

    def add_arguments(self, parser):
        parser.add_argument("--loop", action="store_true")

    def handle(self, *a, **o):
        while True:
            try:
                s = run_cycle()
                if any(s.values()):
                    self.stdout.write(str(s))
            except Exception as e:  # keep the worker alive
                self.stderr.write(f"cycle failed: {e}")
            if not o["loop"]:
                break
            time.sleep(60)
