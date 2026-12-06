import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from traffic.pipeline.benchmark import benchmark
from traffic.pipeline.models import ModelUnavailable
from traffic.pipeline.runner import VideoOpenError


class Command(BaseCommand):
    help = "Measure processing FPS, latency, CPU and memory of the AI pipeline on a video file."

    def add_arguments(self, parser):
        parser.add_argument("video")
        parser.add_argument("--backend", default=settings.DETECTOR_BACKEND)
        parser.add_argument("--frames", type=int, default=300)
        parser.add_argument("--stride", type=int, default=1)
        parser.add_argument("--output", help="write the JSON result to this file")

    def handle(self, *a, **o):
        try:
            res = benchmark(o["video"], {"detector_backend": o["backend"], "model_path": settings.TRAFFIC_MODEL_PATH,
                                         "device": settings.TRAFFIC_DEVICE}, o["frames"], o["stride"])
        except (ModelUnavailable, VideoOpenError) as exc:
            raise CommandError(str(exc))
        text = json.dumps(res, indent=2)
        self.stdout.write(text)
        if o.get("output"):
            open(o["output"], "w", encoding="utf-8").write(text)
