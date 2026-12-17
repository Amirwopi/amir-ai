"""Bounded replay benchmark for the canonical JSONL task event history.

Usage:
    uv run python benchmarks/replay_benchmark.py --records 1000

The benchmark is intentionally dependency-free and reports elapsed replay time
rather than declaring a universal performance target. CI/regression tests use a
small bounded workload and validate completeness separately.
"""

from __future__ import annotations

import argparse
import tempfile
import time
from pathlib import Path

from app.persistence import EventStore
from app.tasks import TaskRepository, TaskStatus


def build_history(path: Path, records: int) -> EventStore:
    events = EventStore(path)
    repository = TaskRepository(events)
    task = repository.create("benchmark", task_id="benchmark-task")
    task = repository.transition(task.task_id, TaskStatus.ANALYZING, expected_version=task.version)
    task = repository.transition(task.task_id, TaskStatus.PLANNING, expected_version=task.version)
    task = repository.transition(task.task_id, TaskStatus.READY, expected_version=task.version)
    for index in range(records):
        events.append_event(
            event_type="benchmark.observation",
            task_id=task.task_id,
            payload={"index": index},
        )
    return events


def run(records: int) -> tuple[int, float]:
    with tempfile.TemporaryDirectory(prefix="amir-ai-replay-") as directory:
        events = build_history(Path(directory) / "events.jsonl", records)
        started = time.perf_counter()
        replayed = list(events.for_task("benchmark-task"))
        elapsed = time.perf_counter() - started
    return len(replayed), elapsed


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--records", type=int, default=1_000)
    args = parser.parse_args()
    if args.records < 1 or args.records > 100_000:
        parser.error("--records must be between 1 and 100000")
    count, elapsed = run(args.records)
    print(f"records={count} elapsed_seconds={elapsed:.6f}")


if __name__ == "__main__":
    main()
