import pytest

from app.documents.compare import find_disagreements


def found(ocr: str, vision: str) -> list[tuple[str, str]]:
    return [(d.found_by, d.text) for d in find_disagreements(ocr, vision)]


@pytest.mark.parametrize(
    ("ocr", "vision"),
    [
        ("Range:50km", "Range: 50 km"),
        ("Maximumdetectionrange", "Maximum detection range"),
        ("1,250.75 m", "1250.75 m"),
        ("−40 °C", "-40 °C"),
        ("7 m/s²", "7 m/s^2"),
        ("9.3–9.5 GHz", "9.3-9.5 GHz"),
        ("Radar\n50 km", "50 km\nRADAR"),
        ("Unit [unreadable]", "Unit"),
    ],
)
def test_layout_differences_are_not_disagreements(ocr, vision):
    assert found(ocr, vision) == []


@pytest.mark.parametrize(
    ("ocr", "vision", "expected"),
    [
        ("33.30 km", "38.30 km", [("ocr", "33.30 km"), ("vision", "38.30 km")]),
        ("3.10", "3.1", [("ocr", "3.10"), ("vision", "3.1")]),
        ("50 km", "50 m", [("ocr", "50 km"), ("vision", "50 m")]),
        ("40 C", "-40 C", [("ocr", "40 C"), ("vision", "-40 C")]),
        ("5, 5", "5", [("ocr", "5")]),
        ("", "95%", [("vision", "95 %")]),
        ("Radar Alpha", "Radar Alfa", [("ocr", "Alpha"), ("vision", "Alfa")]),
    ],
)
def test_real_differences_are_reported(ocr, vision, expected):
    assert found(ocr, vision) == expected
