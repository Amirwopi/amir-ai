from pathlib import Path
from subprocess import CompletedProcess

from app.release import InstallStatus, InstallTarget, validate_offline_install


def _fake_runner(args, **kwargs):
    del kwargs
    if args[:2] == ["uv", "build"]:
        output = Path(args[args.index("--out-dir") + 1])
        output.mkdir(parents=True, exist_ok=True)
        (output / "amir_ai-0.1.0-py3-none-any.whl").write_bytes(b"wheel")
    return CompletedProcess(args, 0, "", "")


def _metadata(root: Path):
    root.mkdir(exist_ok=True)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "amir-ai"\nversion = "0.1.0"\nrequires-python = ">=3.11,<3.14"\n',
        encoding="utf-8",
    )
    (root / "uv.lock").write_text(
        'requires-python = ">=3.11, <3.14"\n[[package]]\nname = "amir-ai"\nversion = "0.1.0"\n',
        encoding="utf-8",
    )


def test_offline_install_matrix_reports_host_smoke_and_peer_unavailability(tmp_path: Path):
    _metadata(tmp_path)
    targets = (
        InstallTarget(name="host", platform="win32", python_executable="python"),
        InstallTarget(name="linux", platform="linux"),
    )

    report = validate_offline_install(tmp_path, targets=targets, command=_fake_runner)

    assert report.passed
    assert not report.complete
    assert any(
        check.name == "offline_install" and check.status is InstallStatus.UNAVAILABLE
        for check in report.checks
    )
    assert any(check.name == "import_smoke" for check in report.checks)


def test_offline_install_matrix_rejects_build_failure(tmp_path: Path):
    _metadata(tmp_path)

    def failing_runner(args, **kwargs):
        del kwargs
        return CompletedProcess(args, 1, "", "build failed")

    report = validate_offline_install(tmp_path, command=failing_runner)

    assert not report.passed
    assert any(
        check.name == "build_wheel" and check.status is InstallStatus.FAIL
        for check in report.checks
    )
