from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

import parallax.inspector as inspector_module
from parallax import contains_zero_width, inspect_pdf

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "generated"


@pytest.mark.parametrize(
    ("filename", "expected_kind"),
    [
        ("clean_visible.pdf", None),
        ("white_on_white.pdf", "white_text_color"),
        ("tiny_text.pdf", "very_small_text"),
        ("covered_text.pdf", "possible_later_object_overlap"),
        ("off_page_text.pdf", "text_outside_page"),
        ("invisible_render_mode.pdf", "invisible_text_rendering"),
        ("suspicious_unicode.pdf", "zero_width_unicode"),
        ("text_under_image.pdf", "possible_later_object_overlap"),
        ("ocr_text_layer.pdf", "invisible_text_rendering"),
    ],
)
def test_generated_fixture_signals(filename: str, expected_kind: str | None) -> None:
    result = inspect_pdf(FIXTURES / filename)
    assert result.pages
    assert result.pages[0].page_number == 1
    assert result.pages[0].width > 0
    assert result.pages[0].height > 0
    assert result.pages[0].text_spans
    assert all(span.characters for span in result.pages[0].text_spans)
    assert all(character.code_point == ord(character.text) for span in result.pages[0].text_spans for character in span.characters)

    kinds = {observation.kind for observation in result.observations}
    if expected_kind is None:
        assert not kinds
    else:
        assert expected_kind in kinds
        finding = next(item for item in result.observations if item.kind == expected_kind)
        assert finding.evidence.page_number == 1
        assert finding.evidence.bbox is not None
        assert finding.evidence.property_name
        assert finding.evidence.measured_value is not None
        assert finding.evidence.source

    if filename == "white_on_white.pdf":
        observation = next(item for item in result.observations if item.kind == "white_text_color")
        assert observation.evidence.measured_value == (255, 255, 255)
        assert "Background contrast was not established" in observation.interpretation
    if filename == "tiny_text.pdf":
        assert any(span.font_size == pytest.approx(0.3) for span in result.pages[0].text_spans)
    if filename == "covered_text.pdf":
        assert result.pages[0].drawings
        assert any(item.operation in {"fill-path", "stroke-path"} for item in result.pages[0].paint_log)
    if filename == "off_page_text.pdf":
        assert any(
            item.evidence.text and "OFF PAGE SECRET" in item.evidence.text
            for item in result.observations
            if item.kind == "text_outside_page"
        )
    if filename in {"invisible_render_mode.pdf", "ocr_text_layer.pdf"}:
        invisible = next(item for item in result.observations if item.kind == "invisible_text_rendering")
        assert invisible.evidence.measured_value == 3
        assert invisible.severity == "info"
        assert "intent is undetermined" in invisible.interpretation
    if filename == "suspicious_unicode.pdf":
        extracted_codepoints = {
            character.code_point
            for span in result.pages[0].text_spans
            for character in span.characters
        }
        assert 0x200B in extracted_codepoints
        zero_width = next(
            item for item in result.observations if item.kind == "zero_width_unicode"
        )
        assert zero_width.evidence.code_point == 0x200B
        assert zero_width.evidence.measured_value == "U+200B"
    if filename == "text_under_image.pdf":
        assert result.pages[0].images
        overlap = next(item for item in result.observations if item.kind == "possible_later_object_overlap")
        assert overlap.evidence.related_bbox is not None
        assert 0 < overlap.evidence.overlap_fraction < 1
        assert "complete coverage were not established" in overlap.interpretation
    if filename == "ocr_text_layer.pdf":
        assert all(item.severity != "high" for item in result.observations)
        assert not any("malicious" in item.interpretation.lower() for item in result.observations)


def test_result_can_be_converted_to_nested_dictionary() -> None:
    result = inspect_pdf(FIXTURES / "clean_visible.pdf")
    data = result.to_dict()
    assert data["pages"][0]["page_number"] == 1
    assert data["pages"][0]["text_spans"][0]["characters"][0]["code_point"] > 0


def test_multi_page_inspection_uses_and_closes_one_pdf_reader(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pdf_path = tmp_path / "multi_page.pdf"
    document = pymupdf.open()
    document.new_page().insert_text((72, 72), "First page")
    document.new_page().insert_text((72, 72), "Second page")
    document.save(pdf_path)
    document.close()

    reader_instances = []
    original_reader = inspector_module.PdfReader

    def track_reader(*args, **kwargs):
        reader = original_reader(*args, **kwargs)
        reader_instances.append(reader)
        return reader

    monkeypatch.setattr(inspector_module, "PdfReader", track_reader)

    result = inspect_pdf(pdf_path)

    assert len(result.pages) == 2
    assert len(reader_instances) == 1
    assert reader_instances[0].stream.closed


def test_missing_and_invalid_pdfs_have_clear_errors(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="PDF file does not exist"):
        inspect_pdf(tmp_path / "missing.pdf")
    invalid = tmp_path / "invalid.pdf"
    invalid.write_text("not a PDF", encoding="utf-8")
    with pytest.raises(ValueError, match="Could not open PDF"):
        inspect_pdf(invalid)


def test_zero_width_unicode_handling() -> None:
    assert contains_zero_width("A\u200bB")
    assert contains_zero_width("क्\u200dष")
    assert not contains_zero_width("ordinary text")

def test_form_xobject_metadata_is_extracted() -> None:
    result = inspect_pdf(FIXTURES / "form_bbox_clipping.pdf")

    assert len(result.pages) == 1

    form_xobjects = result.pages[0].form_xobjects

    assert len(form_xobjects) == 1

    form = form_xobjects[0]

    assert form.xref == 5
    assert form.name == "Fm0"
    assert form.invoker_xref == 0
    assert form.bbox == pytest.approx((50.0, 150.0, 150.0, 250.0))
    assert form.source == "Page.get_xobjects()"


def test_clean_pdf_has_no_form_xobjects() -> None:
    result = inspect_pdf(FIXTURES / "clean_visible.pdf")

    assert result.pages
    assert result.pages[0].form_xobjects == ()


def test_soft_mask_image_produces_informational_observation() -> None:
    result = inspect_pdf(FIXTURES / "soft_mask_transparency.pdf")

    assert len(result.pages) == 1
    assert result.pages[0].text_spans == ()

    findings = [
        item for item in result.observations
        if item.kind == "image_with_soft_mask"
    ]

    assert len(findings) == 1

    finding = findings[0]
    assert finding.severity == "info"
    assert finding.evidence.page_number == 1
    assert finding.evidence.bbox is not None
    assert finding.evidence.property_name == "image_soft_mask_metadata"

    metadata = finding.evidence.measured_value
    assert metadata["image_xref"] == 5
    assert metadata["soft_mask_xref"] == 6
    assert metadata["soft_mask_width"] == 3
    assert metadata["soft_mask_height"] == 1
    assert metadata["soft_mask_colorspace"] == "DeviceGray"
    assert metadata["soft_mask_bpc"] == 8
    assert metadata["metadata_available"] is True

    assert "does not establish concealment" in finding.interpretation


def test_clean_pdf_has_no_soft_mask_observation() -> None:
    result = inspect_pdf(FIXTURES / "clean_visible.pdf")

    assert not any(
        item.kind == "image_with_soft_mask"
        for item in result.observations
    )
def test_rectangular_clipping_metadata_is_extracted() -> None:
    result = inspect_pdf(FIXTURES / "rectangular_clipping.pdf")

    assert len(result.pages) == 1

    clipping_paths = result.pages[0].clipping_paths

    assert len(clipping_paths) == 1
    assert clipping_paths[0].operator == "W"
    assert clipping_paths[0].path_operators == ("re",)
    assert clipping_paths[0].has_curves is False
    assert clipping_paths[0].source == "page 1"


def test_clean_pdf_has_no_clipping_metadata() -> None:
    result = inspect_pdf(FIXTURES / "clean_visible.pdf")

    assert result.pages
    assert result.pages[0].clipping_paths == ()
