from celery import shared_task


@shared_task
def run_automations():
    from .automation import run_scheduled

    return run_scheduled()
