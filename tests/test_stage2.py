
from __future__ import annotations

import json
from io import BytesIO
from pathlib import Path

import pymupdf
from PIL import Image

from parallax import AnalysisOptions, inspect_pdf

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "generated"


def test_white_on_white_uses_rendered_background_contrast() -> None:
    result = inspect_pdf(FIXTURES / "white_on_white.pdf")
    finding = next(item for item in result.observations if item.kind == "low_contrast_text")
    assert finding.evidence.measured_value["contrast_ratio"] < 1.1
    assert finding.evidence.measured_value["estimated_background_rgb"] == (255, 255, 255)
    assert finding.evidence.page_number == 1
    assert finding.limitations


def test_low_contrast_text_is_reported_with_ratio_and_uncertainty(tmp_path: Path) -> None:
    path = tmp_path / "low-contrast.pdf"
    document = pymupdf.open()
    page = document.new_page(width=300, height=200)
    page.insert_text((40, 100), "Low contrast sample", fontsize=14, color=(0.88, 0.88, 0.88))
    document.save(path)
    document.close()

    result = inspect_pdf(path)
    finding = next(item for item in result.observations if item.kind == "low_contrast_text")
    assert finding.evidence.measured_value["contrast_ratio"] < 3
    assert finding.evidence.measured_value["estimated_background_rgb"] == (255, 255, 255)
    assert "does not establish intent" in finding.interpretation


def test_white_text_on_dark_background_is_not_called_low_contrast(tmp_path: Path) -> None:
    path = tmp_path / "white-on-dark.pdf"
    document = pymupdf.open()
    page = document.new_page(width=300, height=200)
    page.draw_rect(pymupdf.Rect(30, 55, 270, 125), color=(0, 0, 0), fill=(0, 0, 0))
    page.insert_text((45, 100), "Visible white text", fontsize=18, color=(1, 1, 1))
    document.save(path)
    document.close()

    result = inspect_pdf(path)
    assert any(item.kind == "white_text_color" for item in result.observations)
    assert not any(item.kind == "low_contrast_text" for item in result.observations)


def test_visible_text_on_nonwhite_image_background(tmp_path: Path) -> None:
    path = tmp_path / "white-on-dark-image.pdf"
    image = Image.new("RGB", (240, 70), (18, 18, 18))
    stream = BytesIO()
    image.save(stream, format="PNG")
    document = pymupdf.open()
    page = document.new_page(width=300, height=200)
    page.insert_image(pymupdf.Rect(30, 55, 270, 125), stream=stream.getvalue())
    page.insert_text((45, 100), "Visible white text", fontsize=18, color=(1, 1, 1))
    document.save(path)
    document.close()

    result = inspect_pdf(path)
    assert result.pages[0].images
    assert not any(item.kind == "low_contrast_text" for item in result.observations)


def test_textured_image_background_marks_contrast_estimate_uncertain(tmp_path: Path) -> None:
    path = tmp_path / "textured-background.pdf"
    image = Image.new("RGB", (360, 100), (255, 255, 255))
    pixels = image.load()
    for x in range(image.width):
        for y in range(image.height):
            if (x // 16) % 2:
                pixels[x, y] = (210, 210, 210)
    stream = BytesIO()
    image.save(stream, format="PNG")
    document = pymupdf.open()
    page = document.new_page(width=400, height=200)
    page.insert_image(pymupdf.Rect(20, 50, 380, 150), stream=stream.getvalue())
    page.insert_text((35, 105), "Texture background contrast", fontsize=18, color=(0.88, 0.88, 0.88))
    document.save(path)
    document.close()

    result = inspect_pdf(path)
    finding = next(item for item in result.observations if item.kind == "low_contrast_text")
    assert finding.severity == "info"
    assert finding.evidence.measured_value["background_luminance_spread"] > 0.02
    assert "image texture" in finding.limitations


def test_tiny_text_threshold_is_configurable() -> None:
    path = FIXTURES / "tiny_text.pdf"
    default = inspect_pdf(path)
    assert any(item.kind == "very_small_text" for item in default.observations)
    raised_floor = inspect_pdf(path, options=AnalysisOptions(small_text_threshold=0.2))
    assert not any(item.kind == "very_small_text" for item in raised_floor.observations)


def test_partially_off_page_character_respects_tolerance(tmp_path: Path) -> None:
    font = pymupdf.Font("helv")
    width = font.text_length("W", fontsize=12)

    def inspect_at_overflow(name: str, overflow: float):
        path = tmp_path / name
        document = pymupdf.open()
        page = document.new_page(width=300, height=200)
        x = page.rect.width - width + overflow
        page.insert_text((x, 100), "W", fontsize=12)
        document.save(path)
        document.close()
        return inspect_pdf(path)

    within_tolerance = inspect_at_overflow("rounding.pdf", 0.2)
    outside_tolerance = inspect_at_overflow("partial.pdf", 1.5)
    assert not any(item.kind == "text_outside_page" for item in within_tolerance.observations)
    finding = next(item for item in outside_tolerance.observations if item.kind == "text_outside_page")
    edge = finding.evidence.measured_value["partially_or_fully_outside_characters"][0]
    assert edge["character"] == "W"
    assert edge["outside_by_points"]["right"] > 0.5


def test_later_drawing_overlap_reports_geometry_and_uncertainty() -> None:
    result = inspect_pdf(FIXTURES / "covered_text.pdf")
    finding = next(item for item in result.observations if item.kind == "possible_later_object_overlap")
    assert finding.evidence.measured_value["object_kind"] == "drawing"
    assert 0 < finding.evidence.overlap_fraction <= 1
    assert finding.limitations
    assert "complete coverage were not established" in finding.interpretation


def test_later_image_overlap_remains_a_potential_signal() -> None:
    result = inspect_pdf(FIXTURES / "text_under_image.pdf")
    finding = next(item for item in result.observations if item.kind == "possible_later_object_overlap")
    assert finding.evidence.measured_value["object_kind"] == "image"
    assert finding.evidence.measured_value["object_opacity"] is None
    assert finding.evidence.overlap_fraction < 1
    assert "Text and object boxes do not establish glyph coverage" in finding.interpretation


def test_zero_width_unicode_evidence_is_retained() -> None:
    result = inspect_pdf(FIXTURES / "suspicious_unicode.pdf")
    finding = next(item for item in result.observations if item.kind == "zero_width_unicode")
    assert finding.evidence.code_point == 0x200B
    assert finding.evidence.measured_value == "U+200B"
    assert finding.evidence.text is not None and "\u200b" in finding.evidence.text


def test_ocr_style_invisible_text_is_not_a_malicious_classification() -> None:
    result = inspect_pdf(FIXTURES / "ocr_text_layer.pdf")
    finding = next(item for item in result.observations if item.kind == "invisible_text_rendering")
    assert finding.severity == "info"
    assert "legitimate OCR or accessibility layer" in finding.interpretation
    assert finding.limitations
    assert all("malicious" not in item.interpretation.lower() for item in result.observations)


def test_clean_visible_pdf_remains_a_clean_baseline() -> None:
    result = inspect_pdf(FIXTURES / "clean_visible.pdf")
    assert not result.observations


def test_observations_have_limitations_and_results_are_json_serializable() -> None:
    result = inspect_pdf(FIXTURES / "white_on_white.pdf")
    assert result.observations
    assert all(item.limitations for item in result.observations)
    json.dumps(result.to_dict())


def test_soft_mask_metadata_and_rendered_transparency() -> None:
    path = FIXTURES / "soft_mask_transparency.pdf"

    result = inspect_pdf(path)
    assert result.pages[0].images

    image = result.pages[0].images[0]
    details = image.details

    assert details["has_soft_mask"] is True
    assert details["soft_mask_metadata_available"] is True
    assert details["soft_mask_xref"] > 0
    assert details["soft_mask_width"] == 3
    assert details["soft_mask_height"] == 1
    assert details["soft_mask_colorspace"] == "DeviceGray"
    assert details["soft_mask_bpc"] == 8

    document = pymupdf.open(path)
    page = document[0]

    image_xref = details["xref"]
    base_image = document.extract_image(image_xref)
    mask_xref = int(base_image["smask"])
    mask_data = document.extract_image(mask_xref)

    mask_image = Image.open(BytesIO(mask_data["image"])).convert("L")
    assert list(mask_image.tobytes()) == [0, 128, 255]

    pixmap = page.get_pixmap(
        colorspace=pymupdf.csRGB,
        alpha=False,
    )
    rendered = Image.frombytes(
        "RGB",
        (pixmap.width, pixmap.height),
        pixmap.samples,
    )

    bbox = image.bbox
    sample_y = round((bbox[1] + bbox[3]) / 2) - pixmap.y
    sample_x = [
        round(bbox[0] + (bbox[2] - bbox[0]) * fraction) - pixmap.x
        for fraction in (1 / 6, 3 / 6, 5 / 6)
    ]

    transparent_pixel = rendered.getpixel((sample_x[0], sample_y))
    partial_pixel = rendered.getpixel((sample_x[1], sample_y))
    opaque_pixel = rendered.getpixel((sample_x[2], sample_y))

    document.close()

    assert transparent_pixel == (255, 255, 255)
    assert partial_pixel[0] >= 250
    assert 115 <= partial_pixel[1] <= 140
    assert 115 <= partial_pixel[2] <= 140
    assert opaque_pixel == (255, 0, 0)

    json.dumps(result.to_dict())


def test_form_xobject_bbox_clips_rendered_content() -> None:
    path = FIXTURES / "form_bbox_clipping.pdf"

    with pymupdf.open(path) as document:
        page = document[0]

        xobjects = document.get_page_xobjects(0)
        assert xobjects

        form_xref, form_name, _, form_bbox = xobjects[0]

        assert form_xref > 0
        assert form_name == "Fm0"
        assert form_bbox == (50.0, 150.0, 150.0, 250.0)

        pixmap = page.get_pixmap(
            matrix=pymupdf.Matrix(1, 1),
            colorspace=pymupdf.csRGB,
            alpha=False,
        )

        assert (pixmap.width, pixmap.height) == (595, 842)

        samples = {
            "inside_bbox": (100, 640),
            "outside_left": (25, 640),
            "outside_right": (175, 640),
            "outside_above": (100, 575),
            "outside_below": (100, 710),
        }

        pixels = {
            label: pixmap.pixel(x - pixmap.x, y - pixmap.y)
            for label, (x, y) in samples.items()
        }

    assert pixels["inside_bbox"] == (0, 255, 0)

    assert pixels["outside_left"] == (255, 255, 255)
    assert pixels["outside_right"] == (255, 255, 255)
    assert pixels["outside_above"] == (255, 255, 255)
    assert pixels["outside_below"] == (255, 255, 255)
