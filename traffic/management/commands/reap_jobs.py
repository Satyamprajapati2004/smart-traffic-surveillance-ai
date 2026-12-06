from django.core.management.base import BaseCommand

from traffic.services.jobs import reap_stale_jobs


class Command(BaseCommand):
    help = "Mark jobs left 'processing' by a stopped server as interrupted."

    def handle(self, *a, **o):
        self.stdout.write(f"{reap_stale_jobs(minutes=0)} job(s) marked interrupted")
