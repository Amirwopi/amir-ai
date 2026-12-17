from pathlib import Path
from subprocess import CompletedProcess

from app.release import FindingSeverity, ReleasePreflight


def fake_git(stdout: str = "", returncode: int = 0):
    def command(args, **kwargs):
        del kwargs
        joined = " ".join(args)
        if "status" in joined:
            return CompletedProcess(args, returncode, "", "")
        if "ls-files" in joined:
            return CompletedProcess(args, returncode, "README.md\0LICENSE\0", "")
        if "rev-parse" in joined:
            return CompletedProcess(args, returncode, "abc123\n", "")
        if "ls-remote" in joined:
            return CompletedProcess(args, returncode, stdout or "abc123\trefs/heads/main\n", "")
        return CompletedProcess(args, returncode, "", "")

    return command


def copy_required_files(tmp_path: Path):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "amir-ai"\nversion = "0.1.0"\nrequires-python = ">=3.11,<3.14"\n',
        encoding="utf-8",
    )
    (tmp_path / "uv.lock").write_text(
        'requires-python = ">=3.11, <3.14"\n[[package]]\nname = "amir-ai"\nversion = "0.1.0"\n',
        encoding="utf-8",
    )
    for name in ReleasePreflight.REQUIRED_FILES:
        (tmp_path / name).touch()


def test_release_preflight_passes_reproducible_metadata_and_sync(tmp_path: Path):
    copy_required_files(tmp_path)

    report = ReleasePreflight(tmp_path, command=fake_git()).run(remote="origin")

    assert report.passed
    assert report.findings == ()


def test_release_preflight_reports_dirty_missing_and_secret_findings(tmp_path: Path):
    copy_required_files(tmp_path)
    (tmp_path / "README.md").write_text('token = "plaintext-secret-value"', encoding="utf-8")
    (tmp_path / "LICENSE").unlink()

    report = ReleasePreflight(tmp_path, command=fake_git()).run()

    assert not report.passed
    assert {finding.code for finding in report.findings} == {
        "missing_artifact",
        "secret_like_content",
    }
    assert all(finding.severity is FindingSeverity.ERROR for finding in report.findings)


def test_release_preflight_detects_offline_dependency_gap(tmp_path: Path):
    copy_required_files(tmp_path)
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "amir-ai"\nversion = "0.1.0"\n'
        'requires-python = ">=3.11,<3.14"\ndependencies = ["missing>=1"]\n',
        encoding="utf-8",
    )

    report = ReleasePreflight(tmp_path, command=fake_git()).run(require_clean=False)

    assert not report.passed
    assert any(item.code == "offline_dependency_missing" for item in report.findings)


def test_release_preflight_detects_remote_mismatch(tmp_path: Path):
    copy_required_files(tmp_path)

    report = ReleasePreflight(
        tmp_path,
        command=fake_git(stdout="different\trefs/heads/main\n"),
    ).run(remote="origin")

    assert not report.passed
    assert any(item.code == "remote_mismatch" for item in report.findings)
