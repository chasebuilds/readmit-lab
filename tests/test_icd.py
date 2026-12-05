import pytest

from readmit_lab.icd import first_match, is_valid_shape, matches_any, normalize_dx


@pytest.mark.parametrize("raw,want", [
    ("I21.09", "I2109"), (" i50.9 ", "I509"), ("J44.1", "J441"), ("", ""), (None, ""),
    ("z 51.11", "Z5111"), ("M17.11", "M1711"), ("e11.65", "E1165"),
])
def test_normalize(raw, want):
    assert normalize_dx(raw) == want


@pytest.mark.parametrize("code", ["I21", "I2109", "J441", "Z5111", "M1711", "S72001A", "A419",
                                  "E1165", "V00131A", "T360X1A"])
def test_valid_shapes(code):
    assert is_valid_shape(code)


@pytest.mark.parametrize("code", ["", "ZZZ", "12345", "I2", "I2109123", "U071", "i21", "I21.09",
                                  "21I", "II21", "I 21"])
def test_invalid_shapes(code):
    assert not is_valid_shape(code)


@pytest.mark.parametrize("code,prefixes,want", [
    ("I2109", ("I21", "I22"), True), ("I2109", ("I22",), False), ("I2109", (), False),
    ("", ("I21",), False), ("I2109", ("",), False), ("I2109", ["I2109"], True),
    ("I21", ("I2109",), False),
])
def test_matches_any(code, prefixes, want):
    assert matches_any(code, prefixes) is want


def test_first_match_uses_mapping_order():
    m = {"A": ("I2",), "B": ("I21",)}
    assert first_match("I2109", m) == "A"
    assert first_match("J441", m) is None
    assert first_match("", m) is None
