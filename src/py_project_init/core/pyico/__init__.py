"""Integrated pyIco core image processing, recoloring, and SVG loading utilities."""

from py_project_init.core.pyico.processor import (
    ALL_ICO_SIZES,
    PRESET_FAVICON,
    PRESET_MINIMAL,
    PRESET_WINDOWS,
    BgRemovalMode,
    CropMode,
    IconConfig,
    ShapeMask,
    export_ico,
    generate_icon_sizes,
    process_master_image,
)
from py_project_init.core.pyico.recolor import RecolorRule
from py_project_init.core.pyico.svg_loader import (
    SvgRenderError,
    is_svg_markup,
    is_svg_path,
    read_svg_text,
    render_svg_to_image,
)

__all__ = [
    "ALL_ICO_SIZES",
    "BgRemovalMode",
    "CropMode",
    "IconConfig",
    "PRESET_FAVICON",
    "PRESET_MINIMAL",
    "PRESET_WINDOWS",
    "RecolorRule",
    "ShapeMask",
    "SvgRenderError",
    "export_ico",
    "generate_icon_sizes",
    "is_svg_markup",
    "is_svg_path",
    "process_master_image",
    "read_svg_text",
    "render_svg_to_image",
]
