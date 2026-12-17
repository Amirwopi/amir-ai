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
