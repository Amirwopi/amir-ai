import asyncio
from pathlib import Path

import pytest

from app.api import BackgroundTaskManager, JobStatus
from app.persistence import EventStore


@pytest.mark.anyio
async def test_background_manager_completes_and_audits_job(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")

    async def runner(job_id: str) -> str:
        return f"done:{job_id}"

    manager = BackgroundTaskManager(events, runner, max_queue=2)
    await manager.start()
    job = await manager.submit("job-1")
    await asyncio.wait_for(_wait_for_status(manager, "job-1", JobStatus.COMPLETED), 2)
    completed = await manager.get(job.job_id)
    await manager.shutdown()

    assert completed.result == "done:job-1"
    assert {event.event_type for event in events.list_records()} >= {
        "background.job_queued",
        "background.job_started",
        "background.job_completed",
    }


@pytest.mark.anyio
async def test_background_manager_bounds_queue_and_cancels_pending(tmp_path: Path):
    events = EventStore(tmp_path / "events.jsonl")
    gate = asyncio.Event()

    async def runner(job_id: str) -> str:
        if job_id == "first":
            await gate.wait()
        return job_id

    manager = BackgroundTaskManager(events, runner, max_queue=1)
    await manager.start()
    await manager.submit("first")
    await asyncio.sleep(0.01)
    await manager.submit("second")
    with pytest.raises(RuntimeError, match="queue is full"):
        await manager.submit("third")
    await manager.cancel("second")
    await manager.cancel("first")
    gate.set()
    await asyncio.wait_for(_wait_for_status(manager, "first", JobStatus.CANCELLED), 2)
    assert (await manager.get("second")).status is JobStatus.CANCELLED
    await manager.shutdown()


async def _wait_for_status(manager: BackgroundTaskManager, job_id: str, expected: JobStatus):
    while True:
        if (await manager.get(job_id)).status is expected:
            return
        await asyncio.sleep(0.01)
