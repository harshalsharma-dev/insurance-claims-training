from celery import Celery

from config import settings

celery_app = Celery(
    "insurance_claims",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["utils.notifications"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Kolkata",
    enable_utc=True,
)
