from __future__ import annotations

from pathlib import Path

import pytest

from parallax.clipping import inspect_clipping_paths

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "generated"


def test_rectangular_clipping_path() -> None:
    paths = inspect_clipping_paths(str(FIXTURES / "rectangular_clipping.pdf"), 1)

    assert len(paths) == 1
    assert paths[0].operator == "W"
    assert paths[0].path_operators == ("re",)
    assert paths[0].has_curves is False


def test_curved_clipping_path() -> None:
    paths = inspect_clipping_paths(str(FIXTURES / "curved_clipping.pdf"), 1)

    assert len(paths) == 1
    assert paths[0].operator == "W"
    assert paths[0].has_curves is True
    assert "c" in paths[0].path_operators


def test_form_xobject_bbox_clipping() -> None:
    paths = inspect_clipping_paths(str(FIXTURES / "form_bbox_clipping.pdf"), 1)

    assert len(paths) == 1
    assert paths[0].operator == "BBox"
    assert paths[0].form_name == "/Fm0"
    assert "Form XObject" in paths[0].source


def test_clean_pdf_has_no_clipping_paths() -> None:
    paths = inspect_clipping_paths(str(FIXTURES / "clean_visible.pdf"), 1)

    assert paths == ()


def test_page_number_must_be_positive() -> None:
    with pytest.raises(ValueError, match="page_number"):
        inspect_clipping_paths(str(FIXTURES / "clean_visible.pdf"), 0)


def test_missing_page_raises_index_error() -> None:
    with pytest.raises(IndexError, match="does not exist"):
        inspect_clipping_paths(str(FIXTURES / "clean_visible.pdf"), 999)


def test_missing_file_raises_file_not_found() -> None:
    with pytest.raises(FileNotFoundError):
        inspect_clipping_paths(str(FIXTURES / "missing.pdf"), 1)
