import pytest

from app.pipeline.icons import ICON_NAMES, ICONS_DIR, icon_path, match_icon, resolve_icon


def test_icon_catalogue():
    assert len(ICON_NAMES) >= 35
    assert all(icon_path(name).is_file() for name in ICON_NAMES)
    assert (ICONS_DIR / "LICENSE-tabler.txt").read_text().lstrip().startswith("MIT")
    assert resolve_icon(" Letter ") == "envelope"
    assert resolve_icon("spaceship") is None
    assert icon_path("../boat") is None


def test_match_icon_whole_word_in_reading_order():
    assert match_icon("Email reaches a mail server") == "envelope"
    assert match_icon("A leaf in sunlight") == "leaf"
    assert match_icon("abstract algebra") is None


@pytest.mark.render
def test_icon_svg_loads_in_manim():
    from manim import SVGMobject

    assert SVGMobject(str(icon_path("envelope"))).width > 0
