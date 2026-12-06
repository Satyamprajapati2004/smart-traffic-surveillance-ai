"""Celery tasks (used only when USE_CELERY=1). Windows: celery -A smarttraffic worker -l info --pool=solo"""
from celery import shared_task

from .services.jobs import process_job


@shared_task(bind=True, name="traffic.process_video_job")
def process_video_job(self, job_id):
    process_job(job_id, task_id=self.request.id or "")
