from celery import shared_task


@shared_task
def generate_alerts_task():
    from .alerts import generate_alerts

    return generate_alerts()
