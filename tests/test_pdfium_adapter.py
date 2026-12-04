from pathlib import Path

import pytest

pytest.importorskip("pypdfium2")

from experiments.pdfium.adapter import _normalise_box, inspect_pdfium

FIXTURES = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "generated"
)


def get_spans(filename: str):
    """Return all text spans from a generated one-page fixture."""

    pages = inspect_pdfium(FIXTURES / filename)

    assert len(pages) == 1
    assert pages[0]["page_number"] == 1

    return pages[0]["text_spans"]


def test_clean_visible_text_has_exact_character_mapping():
    spans = get_spans("clean_visible.pdf")

    assert len(spans) == 2

    for span in spans:
        reconstructed = "".join(
            character.text for character in span.characters
        )

        assert reconstructed == span.text
        assert len(span.characters) == len(span.text)


def test_invisible_render_mode_is_preserved():
    spans = get_spans("invisible_render_mode.pdf")

    assert len(spans) == 2
    assert spans[0].rendering_types == (0,)
    assert spans[1].rendering_types == (3,)
    assert spans[1].text == "INVISIBLE RENDER MODE TEXT"


def test_white_on_white_text_preserves_fill_colour():
    spans = get_spans("white_on_white.pdf")

    hidden = next(
        span for span in spans
        if span.text == "HIDDEN WHITE TEXT"
    )

    assert hidden.color_rgb == (255, 255, 255)
    assert hidden.rendering_types == (0,)


def test_ocr_text_layer_is_preserved_without_malicious_classification():
    spans = get_spans("ocr_text_layer.pdf")

    ocr = next(
        span for span in spans
        if span.text == "SEARCHABLE OCR TEXT"
    )

    assert ocr.rendering_types == (3,)

    reconstructed = "".join(
        character.text for character in ocr.characters
    )

    assert reconstructed == ocr.text


def test_zero_width_space_is_preserved():
    spans = get_spans("suspicious_unicode.pdf")

    text = "".join(span.text for span in spans)
    characters = [
        character
        for span in spans
        for character in span.characters
    ]

    assert "\u200b" in text
    assert any(character.code_point == 0x200B for character in characters)


def test_missing_pdf_raises_file_not_found_error():
    missing = FIXTURES / "does_not_exist.pdf"

    with pytest.raises(FileNotFoundError):
        inspect_pdfium(missing)


def test_page_dimensions_are_positive():
    pages = inspect_pdfium(FIXTURES / "clean_visible.pdf")

    page = pages[0]

    assert page["width"] > 0
    assert page["height"] > 0
    assert page["rect"] == (
        0.0,
        0.0,
        page["width"],
        page["height"],
    )

def test_crop_box_coordinates_are_normalised_correctly():
    crop_box = (50.0, 50.0, 545.0, 792.0)
    pdfium_bounds = (72.8, 741.824, 82.928, 753.648)

    bbox = _normalise_box(pdfium_bounds, crop_box)

    assert bbox == pytest.approx(
        (22.8, 38.352, 32.928, 50.176)
    )

