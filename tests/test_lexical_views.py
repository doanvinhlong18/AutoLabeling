import unicodedata

import pytest

from entity_matching.lexical.views import VIEW_VERSION, accent_folded_view, match_expression


def test_view_version_is_the_locked_experiment_version():
    assert VIEW_VERSION == "catalog_lexical_views.v1"


@pytest.mark.parametrize(
    ("preserving", "folded"),
    [
        ("ống nhựa pvc 20mm", "ong nhua pvc 20mm"),
        ("đường kính 25 mm", "duong kinh 25 mm"),
        ("Đèn LED 9W", "Den LED 9W"),
        ("ưu tiên ơ ă â ê ô", "uu tien o a a e o"),
        ("xi măng pc40 bao 50kg", "xi mang pc40 bao 50kg"),
        ("hộp 10x20 cm model ab-1234", "hop 10x20 cm model ab-1234"),
        ("", ""),
    ],
)
def test_folding_removes_marks_but_keeps_digits_models_and_packs(preserving, folded):
    assert accent_folded_view(preserving) == folded


def test_composed_and_decomposed_inputs_fold_identically_to_nfc():
    composed = unicodedata.normalize("NFC", "ống nhựa đặc biệt")
    decomposed = unicodedata.normalize("NFD", composed)

    assert composed != decomposed
    assert accent_folded_view(composed) == accent_folded_view(decomposed)
    result = accent_folded_view(decomposed)
    assert result == unicodedata.normalize("NFC", result)
    assert result == "ong nhua dac biet"


def test_folding_is_idempotent_and_leaves_unaccented_text_unchanged():
    text = "ong nhua pvc 20mm"

    assert accent_folded_view(text) == text
    once = accent_folded_view("ống nhựa đặc biệt")
    assert accent_folded_view(once) == once


def test_folding_does_not_touch_non_latin_scripts():
    assert accent_folded_view("日本 ống") == "日本 ong"


def test_match_expression_quotes_deduplicates_and_keeps_order():
    assert match_expression("ống nhựa ống 20mm") == '"ống" OR "nhựa" OR "20mm"'


def test_match_expression_splits_on_punctuation_and_underscores():
    assert match_expression("ab-1234_x/y") == '"ab" OR "1234" OR "x" OR "y"'


@pytest.mark.parametrize("text", ["", "   ", "-- __ //"])
def test_match_expression_is_empty_without_tokens(text):
    assert match_expression(text) == ""
