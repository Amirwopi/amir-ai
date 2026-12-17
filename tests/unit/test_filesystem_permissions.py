from pathlib import Path
from subprocess import CompletedProcess

from app.tools import (
    AclSource,
    PermissionStatus,
    inspect_filesystem_permissions,
)


def test_permission_report_accepts_root_and_child_without_mutating_files(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir()
    child = root / "note.txt"
    child.write_text("safe", encoding="utf-8")
    before = child.read_bytes()

    report = inspect_filesystem_permissions(root, [child])

    assert report.passed
    assert report.checks[0].within_root
    assert report.checks[1].within_root
    assert report.checks[1].readable
    assert child.read_bytes() == before


def test_permission_report_denies_outside_root_and_marks_missing_target(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("outside", encoding="utf-8")

    report = inspect_filesystem_permissions(root, [outside, "missing.txt"])

    assert not report.passed
    outside_check = report.checks[1]
    assert outside_check.status is PermissionStatus.DENIED
    assert outside_check.within_root is False
    missing_check = report.checks[2]
    assert missing_check.status is PermissionStatus.UNAVAILABLE
    assert "not_found" in missing_check.findings
    assert not (root / "missing.txt").exists()


def test_permission_report_uses_read_only_acl_command_and_marks_source(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir()
    calls: list[list[str]] = []

    def fake_command(args, **kwargs):
        del kwargs
        calls.append(args)
        return CompletedProcess(args, 0, "acl output", "")

    report = inspect_filesystem_permissions(root, command=fake_command)

    assert report.passed
    assert report.complete
    assert report.checks[0].acl_status is PermissionStatus.PASS
    assert report.checks[0].acl_source in {AclSource.WINDOWS_ICACLS, AclSource.POSIX_GETFACL}
    assert len(calls) == 1
    assert "--set" not in calls[0]
    assert "-m" not in calls[0]
