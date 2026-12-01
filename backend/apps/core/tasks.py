from celery import shared_task


@shared_task
def scheduled_backup():
    from .backups import run_backup

    record = run_backup(kind="scheduled")
    return f"{record.filename}: {record.status}"


@shared_task
def hourly_email():
    from .emails import hourly

    return hourly()
