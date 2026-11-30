"""Background jobs of the inventory app."""
from celery import shared_task


@shared_task(name='inventory.marg_import', soft_time_limit=1200, time_limit=1260, acks_late=False)
def marg_import_task(run_id, apply=False, user_id=None):
    """Check (preview) or apply one Marg import. Its own time limit: a busy outlet's year takes a few minutes."""
    from apps.inventory.marg_import.run import run_job
    run_job(run_id, apply, user_id)
