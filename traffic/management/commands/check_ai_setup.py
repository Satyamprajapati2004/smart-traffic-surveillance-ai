from django.core.management.base import BaseCommand

from traffic.services.config_builder import model_status


class Command(BaseCommand):
    help = "Print which AI models/libraries are available (no heavy model loading)."

    def handle(self, *a, **o):
        for r in model_status():
            self.stdout.write(f"[{'OK ' if r['ok'] else '-- '}] {r['name']:<38} {r['path']:<32} {r['required_for']}  {r['note']}")
