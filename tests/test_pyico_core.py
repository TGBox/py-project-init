"""Unit tests for the integrated pyIco core modules and generated icon path helpers."""

from __future__ import annotations

import gzip
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from py_project_init.core import icon_utils
from py_project_init.core.pyico import svg_loader
from py_project_init.core.pyico.processor import (
    PRESET_FAVICON,
    PRESET_WINDOWS,
    IconConfig,
    apply_stroke,
    create_shape_mask,
    detect_corner_color,
    export_ico,
    fit_to_square,
    generate_icon_sizes,
    parse_hex_color,
    process_master_image,
    remove_background,
    trim_transparent,
)
from py_project_init.core.pyico.recolor import RecolorRule, recolor_regions
from py_project_init.core.pyico.svg_loader import (
    SvgRenderError,
    is_svg_markup,
    is_svg_path,
    load_image_file,
    load_svg_file,
    render_svg_to_image,
)

RED = (220, 30, 30)
GREEN = (20, 180, 90)
BLUE = (30, 60, 220)
WHITE = (255, 255, 255)

SIMPLE_SQUARE_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
    '<rect x="10" y="10" width="80" height="80" fill="#2563EB"/>'
    "</svg>"
)

WIDE_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100">'
    '<rect width="200" height="100" fill="#10B981"/>'
    "</svg>"
)

CURRENT_COLOR_MULTICOLOR_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
    '<rect x="0" y="0" width="50" height="100" fill="currentColor"/>'
    '<rect x="50" y="0" width="50" height="100" fill="#0000FF"/>'
    "</svg>"
)


def _create_logo_with_interior_white() -> Image.Image:
    img = Image.new("RGBA", (120, 120), (255, 255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle((25, 25, 95, 95), fill=(20, 40, 80, 255))
    draw.rectangle((45, 45, 75, 75), fill=(255, 255, 255, 255))
    return img


def _two_red_squares() -> Image.Image:
    img = Image.new("RGBA", (100, 60), (*WHITE, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle((10, 10, 40, 50), fill=(*RED, 255))
    draw.rectangle((60, 10, 90, 50), fill=(*RED, 255))
    return img


def test_parse_hex_color() -> None:
    assert parse_hex_color("#1E293B") == (30, 41, 59, 255)
    assert parse_hex_color("ff00aa80") == (255, 0, 170, 128)
    with pytest.raises(ValueError):
        parse_hex_color("#12345")


def test_detect_corner_color() -> None:
    img = Image.new("RGB", (64, 64), (10, 200, 30))
    draw = ImageDraw.Draw(img)
    draw.rectangle((16, 16, 48, 48), fill=(250, 10, 10))
    assert detect_corner_color(img) == (10, 200, 30)


def test_remove_background_contiguous_preserves_interior_color() -> None:
    img = _create_logo_with_interior_white()
    cleaned = remove_background(img, mode="corners", tolerance=20, contiguous=True)
    assert cleaned.getpixel((0, 0))[3] == 0
    assert cleaned.getpixel((30, 30))[3] == 255
    assert cleaned.getpixel((60, 60))[3] == 255


def test_remove_background_global_removes_interior_color() -> None:
    img = _create_logo_with_interior_white()
    cleaned = remove_background(
        img,
        mode="color",
        target_color=(255, 255, 255),
        tolerance=20,
        contiguous=False,
    )
    assert cleaned.getpixel((0, 0))[3] == 0
    assert cleaned.getpixel((60, 60))[3] == 0
    assert cleaned.getpixel((30, 30))[3] == 255


def test_trim_transparent() -> None:
    img = Image.new("RGBA", (100, 80), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rectangle((20, 10, 59, 49), fill=(255, 0, 0, 255))
    assert trim_transparent(img).size == (40, 40)

    empty = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    assert trim_transparent(empty).size == (32, 32)


def test_fit_to_square_fit_and_fill() -> None:
    rect = Image.new("RGBA", (200, 100), (255, 0, 0, 255))

    fitted = fit_to_square(rect, canvas_size=100, crop_mode="fit", padding_percent=0)
    assert fitted.size == (100, 100)
    assert fitted.getpixel((50, 5))[3] == 0
    assert fitted.getpixel((50, 50))[3] == 255

    filled = fit_to_square(rect, canvas_size=100, crop_mode="fill", padding_percent=0)
    assert filled.size == (100, 100)
    assert filled.getpixel((50, 5))[3] == 255


@pytest.mark.parametrize("shape", ["rounded", "squircle", "circle"])
def test_create_shape_mask_cuts_corners_and_keeps_center(shape: str) -> None:
    mask = create_shape_mask(128, shape=shape, corner_radius_percent=25)  # type: ignore[arg-type]
    assert mask.size == (128, 128)
    assert mask.getpixel((0, 0)) == 0
    assert mask.getpixel((64, 64)) == 255


def test_apply_stroke_expands_alpha_halo() -> None:
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rectangle((24, 24, 40, 40), fill=(0, 0, 0, 255))

    stroked = apply_stroke(img, stroke_width_px=3, stroke_color=(255, 255, 255, 255))
    assert stroked.getpixel((22, 32))[3] > 0
    assert stroked.getpixel((22, 32))[:3] == (255, 255, 255)
    assert stroked.getpixel((32, 32))[:3] == (0, 0, 0)


def test_process_master_image_and_export_ico(tmp_path: Path) -> None:
    img = _create_logo_with_interior_white()
    config = IconConfig(
        bg_removal_mode="corners",
        bg_tolerance=25,
        auto_trim=True,
        padding_percent=10,
        shape_mask="squircle",
        backplate_enabled=True,
        backplate_color=(15, 23, 42, 255),
        stroke_enabled=True,
        stroke_width_percent=2.5,
        stroke_color=(255, 255, 255, 255),
        sizes=PRESET_WINDOWS,
    )

    master = process_master_image(img, config, master_size=512)
    assert master.size == (512, 512)
    assert master.getpixel((0, 0))[3] == 0

    frames = generate_icon_sizes(master, PRESET_FAVICON, crisp_small=True)
    assert list(frames.keys()) == [16, 32, 48]

    output_ico = tmp_path / "app.ico"
    export_ico(img, output_ico, config)
    assert output_ico.is_file()

    with Image.open(output_ico) as ico:
        embedded_sizes = sorted(ico.info.get("sizes", set()))
        assert embedded_sizes == [(s, s) for s in PRESET_WINDOWS]


def test_recolor_contiguous_and_global() -> None:
    rule = RecolorRule(RED, BLUE, contiguous=True, seed=(0.25, 0.5))
    result_contig = recolor_regions(_two_red_squares(), [rule])
    assert result_contig.getpixel((25, 30)) == (*BLUE, 255)
    assert result_contig.getpixel((75, 30)) == (*RED, 255)
    assert result_contig.getpixel((50, 30)) == (*WHITE, 255)

    result_global = recolor_regions(_two_red_squares(), [RecolorRule(RED, BLUE)])
    assert result_global.getpixel((25, 30)) == (*BLUE, 255)
    assert result_global.getpixel((75, 30)) == (*BLUE, 255)
    assert result_global.getpixel((50, 30)) == (*WHITE, 255)


def test_recolor_shading_alpha_swap_and_bg_removal() -> None:
    img = Image.new("RGBA", (20, 20), (100, 100, 100, 128))
    img.putpixel((5, 5), (110, 110, 110, 64))
    shaded = recolor_regions(img, [RecolorRule((100, 100, 100), (50, 150, 100))])
    assert shaded.getpixel((0, 0)) == (50, 150, 100, 128)
    assert shaded.getpixel((5, 5)) == (60, 160, 110, 64)

    swap_img = Image.new("RGBA", (40, 20), (*RED, 255))
    ImageDraw.Draw(swap_img).rectangle((20, 0, 39, 19), fill=(*BLUE, 255))
    swapped = recolor_regions(swap_img, [RecolorRule(RED, BLUE), RecolorRule(BLUE, RED)])
    assert swapped.getpixel((5, 10)) == (*BLUE, 255)
    assert swapped.getpixel((35, 10)) == (*RED, 255)

    config = IconConfig(
        bg_removal_mode="color",
        bg_target_color=WHITE,
        recolor_rules=(RecolorRule(RED, WHITE),),
        padding_percent=0,
        auto_trim=False,
        crop_mode="fill",
    )
    bg_img = Image.new("RGBA", (60, 60), (*WHITE, 255))
    ImageDraw.Draw(bg_img).rectangle((15, 15, 44, 44), fill=(*RED, 255))
    master = process_master_image(bg_img, config, master_size=60)
    assert master.getpixel((30, 30)) == (*WHITE, 255)
    assert master.getpixel((2, 2))[3] == 0


def test_svg_loader_formats_color_fallback_and_xxe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert is_svg_path(Path("logo.svg"))
    assert is_svg_path(Path("LOGO.SVGZ"))
    assert not is_svg_path(Path("logo.png"))

    assert is_svg_markup(SIMPLE_SQUARE_SVG)
    assert not is_svg_markup("<div>hello</div>")

    wide = render_svg_to_image(WIDE_SVG, max_size=512)
    assert wide.size == (512, 256)
    assert wide.getpixel((256, 128))[:3] == (16, 185, 129)

    cc = render_svg_to_image(CURRENT_COLOR_MULTICOLOR_SVG, max_size=100, color=(255, 0, 0, 255))
    assert cc.getpixel((25, 50))[:3] == (255, 0, 0)
    assert cc.getpixel((75, 50))[:3] == (0, 0, 255)

    tinted = render_svg_to_image(SIMPLE_SQUARE_SVG, max_size=100, color=(255, 255, 255, 255))
    assert tinted.getpixel((2, 2))[3] == 0
    assert tinted.getpixel((50, 50)) == (255, 255, 255, 255)

    svg_path = tmp_path / "icon.svg"
    svg_path.write_text(SIMPLE_SQUARE_SVG, encoding="utf-8")
    svgz_path = tmp_path / "icon.svgz"
    svgz_path.write_bytes(gzip.compress(SIMPLE_SQUARE_SVG.encode("utf-8")))
    assert load_svg_file(svg_path, max_size=128).size == (128, 128)
    assert load_image_file(svgz_path, svg_max_size=128).size == (128, 128)

    # Verify QtSvg fallback when resvg raises an error
    def _boom(*_args, **_kwargs):
        raise RuntimeError("simulated resvg failure")

    monkeypatch.setattr(svg_loader, "_render_with_resvg", _boom)
    fallback = render_svg_to_image(SIMPLE_SQUARE_SVG, max_size=128)
    assert fallback.size == (128, 128)
    assert fallback.getpixel((64, 64))[3] == 255

    # Reject XXE entity declarations and corrupt SVGZ
    xxe_svg = (
        '<!DOCTYPE svg [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
        '<svg xmlns="http://www.w3.org/2000/svg"><text>&xxe;</text></svg>'
    )
    with pytest.raises(SvgRenderError):
        render_svg_to_image(xxe_svg)

    bad_svgz = tmp_path / "broken.svgz"
    bad_svgz.write_bytes(b"\x1f\x8bnot-valid-gzip")
    with pytest.raises(SvgRenderError):
        load_svg_file(bad_svgz)


def test_generated_icons_dir_and_path_sanitizing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(icon_utils.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "LocalApp"))
    assert icon_utils.get_generated_icons_dir() == (
        tmp_path / "LocalApp" / "PyProjectInit" / "generated_icons"
    )

    monkeypatch.setenv("LOCALAPPDATA", "")
    assert icon_utils.get_generated_icons_dir() == (
        Path.home() / ".py-project-init" / "generated_icons"
    )

    out_dir = tmp_path / "icons"
    first = icon_utils.build_generated_icon_path(
        "My Cool App!!.png",
        output_dir=out_dir,
        timestamp="20261226_120000",
    )
    assert first == out_dir / "My_Cool_App_20261226_120000.ico"

    out_dir.mkdir(parents=True, exist_ok=True)
    first.write_bytes(b"placeholder")
    second = icon_utils.build_generated_icon_path(
        "My Cool App!!.png",
        output_dir=out_dir,
        timestamp="20261226_120000",
    )
    assert second == out_dir / "My_Cool_App_20261226_120000_2.ico"

    fallback_name = icon_utils.build_generated_icon_path(
        "!!!",
        output_dir=out_dir,
        timestamp="20261226_120000",
    )
    assert fallback_name == out_dir / "icon_20261226_120000.ico"
