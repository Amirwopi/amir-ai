"""Opt-in multi-process durability tests for local JSONL persistence."""

from __future__ import annotations

import multiprocessing
from pathlib import Path

from app.persistence import EventStore


def _append_events(path_text: str, worker: int, count: int) -> None:
    store = EventStore(Path(path_text))
    for index in range(count):
        store.append_event(
            event_type="stress.record",
            task_id=f"task-{worker}-{index}",
            payload={"worker": worker, "index": index},
        )


def test_multiple_processes_append_complete_canonical_records(tmp_path: Path):
    path = tmp_path / "events.jsonl"
    workers = 4
    records_per_worker = 16
    processes = [
        multiprocessing.Process(
            target=_append_events,
            args=(str(path), worker, records_per_worker),
        )
        for worker in range(workers)
    ]
    for process in processes:
        process.start()
    for process in processes:
        process.join(timeout=30)
        assert process.exitcode == 0

    records = EventStore(path).list_records()

    assert len(records) == workers * records_per_worker
    assert len({record.event_id for record in records}) == len(records)
    assert all(record.event_type == "stress.record" for record in records)


def _claim_checkpoint(path_text: str, owner: str, ready, start, results) -> None:
    from datetime import UTC, datetime, timedelta

    from app.tasks import CheckpointClaimError, CheckpointRecord, CheckpointStore

    path = Path(path_text)
    store = CheckpointStore(path.parent / "checkpoints", EventStore(path.parent / "events.jsonl"))
    ready.put(True)
    start.wait(timeout=10)
    try:
        store.claim(
            CheckpointRecord(task_id="shared-task", pending_step_ids=["step"]),
            owner_id=owner,
            lease_id=f"lease-{owner}",
            lease_expires_at=datetime.now(UTC) + timedelta(minutes=1),
        )
    except CheckpointClaimError:
        results.put("rejected")
    else:
        results.put("claimed")


def test_concurrent_processes_cannot_claim_same_checkpoint(tmp_path: Path):
    context = multiprocessing.get_context("spawn")
    ready, results, start = context.Queue(), context.Queue(), context.Event()
    target = tmp_path / "checkpoints" / "shared-task.json"
    processes = [
        context.Process(
            target=_claim_checkpoint,
            args=(str(target), f"worker-{index}", ready, start, results),
        )
        for index in range(2)
    ]
    for process in processes:
        process.start()
    for _ in processes:
        assert ready.get(timeout=15)
    start.set()
    for process in processes:
        process.join(timeout=30)
        assert process.exitcode == 0
    assert sorted(results.get(timeout=5) for _ in processes) == ["claimed", "rejected"]
