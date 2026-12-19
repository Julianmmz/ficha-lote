import pytest

from app.soil import texture_class


@pytest.mark.parametrize(
    "clay,sand,silt,expected",
    [
        (27, 15, 58, "Franco arcillo limoso"),
        (20, 40, 40, "Franco"),
        (5, 90, 5, "Arenoso"),
        (10, 65, 25, "Franco arenoso"),
        (15, 20, 65, "Franco limoso"),
        (50, 20, 30, "Arcilloso"),
        (30, 35, 35, "Franco arcilloso"),
    ],
)
def test_texture_class(clay, sand, silt, expected):
    assert texture_class(clay, sand, silt) == expected
