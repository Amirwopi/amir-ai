from pathlib import Path

import pytest

from app.memory import MemoryProvenance, ProcedureStatus, ProcedureStore


def test_procedure_versions_preserve_outcomes_failures_and_verification(tmp_path: Path):
    store = ProcedureStore(tmp_path / "procedures.jsonl")
    provenance = MemoryProvenance(source_type="test", verified=True)
    original = store.create(
        name="Deploy service",
        description="Deploy the service safely",
        steps=("validate", "deploy", "verify"),
        preconditions=("workspace is clean",),
        expected_outcomes=("service is healthy",),
        known_failures=("health check timeout",),
        verification_refs=("verification:initial",),
        provenance=provenance,
        procedure_id="deploy",
    )
    revised = store.revise(
        original.procedure_id,
        steps=("validate", "deploy", "health-check", "verify"),
        provenance=provenance,
        known_failures=("health check timeout", "rollback failed"),
    )
    active = store.activate(revised.procedure_id, verification_refs=("verification:release-1",))
    reopened = ProcedureStore(store.path).inspect("deploy")

    assert revised.version == 2
    assert active.version == 3
    assert active.status is ProcedureStatus.ACTIVE
    assert active.verification_refs == ("verification:release-1",)
    assert active.known_failures == ("health check timeout", "rollback failed")
    assert reopened.current == active
    assert len(reopened.history) == 3


def test_activation_requires_preconditions_and_verification(tmp_path: Path):
    store = ProcedureStore(tmp_path / "procedures.jsonl")
    procedure = store.create(
        name="Unsafe",
        description="Needs review",
        steps=("run",),
        provenance=MemoryProvenance(source_type="test"),
    )

    with pytest.raises(ValueError, match="preconditions"):
        store.activate(procedure.procedure_id, verification_refs=("ref",))

    revised = store.revise(
        procedure.procedure_id,
        preconditions=("approved",),
        provenance=MemoryProvenance(source_type="test"),
    )
    with pytest.raises(ValueError, match="verification"):
        store.activate(revised.procedure_id, verification_refs=())
