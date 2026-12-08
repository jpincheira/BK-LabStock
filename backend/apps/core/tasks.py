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


@shared_task
def deliver_email(email_id):
    from .mail_queue import deliver

    email = deliver(email_id)
    return email.status if email else "omitido"


@shared_task
def process_email_queue():
    from .mail_queue import process_queue

    return process_queue()
