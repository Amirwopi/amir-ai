from pathlib import Path

from app.memory import (
    ConflictKind,
    MemoryProvenance,
    ProcedureStatus,
    ProcedureStore,
)


def test_procedure_conflict_requires_explicit_human_review(tmp_path: Path):
    store = ProcedureStore(tmp_path / "procedures.jsonl")
    provenance = MemoryProvenance(source_type="test", verified=True)
    procedure = store.create(
        name="Recover service",
        description="Recover service safely",
        steps=("inspect", "restart"),
        preconditions=("service is stopped",),
        expected_outcomes=("service is healthy",),
        verification_refs=("verification:1",),
        provenance=provenance,
        procedure_id="recover",
    )
    active = store.activate(procedure.procedure_id, verification_refs=("verification:1",))
    store.revise(
        active.procedure_id,
        preconditions=("service is running",),
        expected_outcomes=("service remains healthy",),
        provenance=provenance,
    )

    conflicts = store.conflicts(procedure.procedure_id)

    assert any(conflict.kind is ConflictKind.PRECONDITION for conflict in conflicts)
    assert any(conflict.kind is ConflictKind.OUTCOME for conflict in conflicts)
    assert all(conflict.requires_human_review for conflict in conflicts)

    reviewed = store.mark_review_required(procedure.procedure_id, provenance=provenance)

    assert reviewed.status is ProcedureStatus.REVIEW_REQUIRED
    assert store.inspect(procedure.procedure_id).current == reviewed
