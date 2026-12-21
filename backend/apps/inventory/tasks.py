from celery import shared_task


@shared_task
def generate_alerts_task():
    from .alerts import generate_alerts
    from .ops import run_count_schedules

    run_count_schedules()
    return generate_alerts()


@shared_task
def supply_tick():
    from .supply_messages import tick
    return tick()
