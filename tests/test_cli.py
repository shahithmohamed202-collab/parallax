from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pymupdf
import pytest

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures" / "generated"


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    """Run the public module entry point from the repository root."""

    return subprocess.run(
        [sys.executable, "-m", "parallax", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def test_cli_prints_json_report_to_stdout() -> None:
    completed = run_cli(str(FIXTURES / "clean_visible.pdf"))

    assert completed.returncode == 0
    assert completed.stderr == ""
    report = json.loads(completed.stdout)
    assert report["application"] == {"name": "Parallax", "version": "0.1.0"}
    assert report["input_filename"] == "clean_visible.pdf"
    assert report["source"] == "clean_visible.pdf"
    assert report["page_count"] == 1
    assert "pages" in report
    assert "observations" in report


def test_cli_writes_json_report_to_file(tmp_path: Path) -> None:
    output = tmp_path / "report.json"
    completed = run_cli(str(FIXTURES / "white_on_white.pdf"), "--output", str(output))

    assert completed.returncode == 0
    assert completed.stdout == ""
    report = json.loads(output.read_text(encoding="utf-8"))
    assert any(item["kind"] == "white_text_color" for item in report["observations"])


def test_cli_pretty_formats_json() -> None:
    completed = run_cli(str(FIXTURES / "clean_visible.pdf"), "--pretty")

    assert completed.returncode == 0
    assert "\n  \"application\"" in completed.stdout
    json.loads(completed.stdout)


def test_cli_missing_input_returns_error_without_traceback(tmp_path: Path) -> None:
    completed = run_cli(str(tmp_path / "missing.pdf"))

    assert completed.returncode != 0
    assert "PDF file does not exist" in completed.stderr
    assert "Traceback" not in completed.stderr


def test_cli_invalid_pdf_returns_error_without_traceback(tmp_path: Path) -> None:
    invalid = tmp_path / "invalid.pdf"
    invalid.write_text("not a PDF", encoding="utf-8")

    completed = run_cli(str(invalid))

    assert completed.returncode != 0
    assert "Could not open PDF" in completed.stderr
    assert "Traceback" not in completed.stderr


def test_cli_encrypted_pdf_returns_password_error(tmp_path: Path) -> None:
    encrypted = tmp_path / "encrypted.pdf"
    document = pymupdf.open()
    document.new_page()
    document.save(
        encrypted,
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        owner_pw="owner",
        user_pw="secret",
    )
    document.close()

    completed = run_cli(str(encrypted))

    assert completed.returncode != 0
    assert "password-protected" in completed.stderr
    assert "Traceback" not in completed.stderr


def test_cli_output_directory_error_returns_nonzero(tmp_path: Path) -> None:
    completed = run_cli(
        str(FIXTURES / "clean_visible.pdf"), "--output", str(tmp_path / "missing" / "report.json")
    )

    assert completed.returncode != 0
    assert "cannot write report" in completed.stderr
    assert "Traceback" not in completed.stderr


def test_cli_version_and_invalid_arguments() -> None:
    version_result = run_cli("--version")
    invalid_result = run_cli("--unknown")
    missing_argument = run_cli()

    assert version_result.returncode == 0
    assert "0.1.0" in version_result.stdout
    assert invalid_result.returncode != 0
    assert "Traceback" not in invalid_result.stderr
    assert missing_argument.returncode != 0
    assert "input" in missing_argument.stderr


@pytest.mark.parametrize(
    ("filename", "observation_kind"),
    [
        ("clean_visible.pdf", None),
        ("white_on_white.pdf", "white_text_color"),
        ("invisible_render_mode.pdf", "invisible_text_rendering"),
        ("suspicious_unicode.pdf", "zero_width_unicode"),
    ],
)
def test_cli_retains_fixture_observations(filename: str, observation_kind: str | None) -> None:
    completed = run_cli(str(FIXTURES / filename))

    assert completed.returncode == 0
    report = json.loads(completed.stdout)
    kinds = {item["kind"] for item in report["observations"]}
    if observation_kind is None:
        assert kinds == set()
    else:
        assert observation_kind in kinds
        observation = next(item for item in report["observations"] if item["kind"] == observation_kind)
        assert observation["severity"]
        assert observation["evidence"]["page_number"] == 1
        assert observation["evidence"]["source"]
        assert observation["interpretation"]
        assert observation["limitations"]
    if filename == "suspicious_unicode.pdf":
        assert any(item["evidence"]["code_point"] == 0x200B for item in report["observations"])
