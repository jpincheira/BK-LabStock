from celery import shared_task


@shared_task
def purchase_reminders():
    from .reminders import run

    return run()
