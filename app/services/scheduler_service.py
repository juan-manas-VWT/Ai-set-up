import logging
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

scheduler: AsyncIOScheduler | None = None
JOB_ID = "analysis_job"
log = logging.getLogger(__name__)

async def _scheduled_job():
    from . import analysis_workflow  # imported here to avoid circular imports
    await analysis_workflow.capture_analyze_save(source="scheduled")


def start_scheduler(interval_minutes: int = 60):
    """Start the scheduler with the given interval if not already running."""
    global scheduler
    if scheduler is not None:
        return scheduler
    scheduler = AsyncIOScheduler()
    scheduler.add_job(
        _scheduled_job,
        trigger=IntervalTrigger(minutes=interval_minutes),
        id=JOB_ID,
        replace_existing=True,
    )
    scheduler.start()
    log.info(f"Scheduler started with interval {interval_minutes} minutes")
    return scheduler


def shutdown_scheduler():
    if scheduler:
        scheduler.shutdown(wait=False)
        log.info("Scheduler shut down")


def update_scheduler_interval(minutes: int) -> None:
    """Update the interval of the running scheduled job."""
    global scheduler
    if scheduler is None:
        start_scheduler(minutes)
        return
    try:
        scheduler.reschedule_job(JOB_ID, trigger=IntervalTrigger(minutes=minutes))
        log.info(f"Scheduler interval updated to {minutes} minutes")
    except Exception as e:
        log.error(f"Failed to update scheduler interval: {e}", exc_info=True)
        raise
