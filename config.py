from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

APP_NAME = "AI Token Calendar"
APP_VERSION = "1.0.3"
IS_WINDOWS = sys.platform == "win32"
IS_MACOS = sys.platform == "darwin"
IS_FROZEN = bool(getattr(sys, "frozen", False))

if IS_FROZEN:
    APP_DIR = Path(sys.executable).resolve().parent
    RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
else:
    APP_DIR = Path(__file__).resolve().parent
    RESOURCE_DIR = APP_DIR

_LEGACY_CONFIG_FILE = APP_DIR / "config.json"


def _resolve_config_file() -> Path:
    if IS_WINDOWS:
        appdata = os.environ.get("APPDATA")
        cfg_dir = Path(appdata) / "AITokenCalendar" if appdata else Path.home() / ".config" / "ai-token-calendar"
    elif IS_MACOS:
        cfg_dir = Path.home() / "Library" / "Application Support" / "AITokenCalendar"
    else:
        cfg_dir = Path.home() / ".config" / "ai-token-calendar"
    return cfg_dir / "config.json"


CONFIG_FILE = _resolve_config_file()

# 三档组件尺寸预设（默认大号，适配 2K/4K 大屏右上角）
SIZE_PRESETS: Dict[str, Tuple[str, int, int]] = {
    "standard": ("标准 (680 × 230)", 680, 230),
    "large": ("大号 · 默认 (820 × 278)", 820, 278),
    "xlarge": ("特大号 (960 × 324)", 960, 324),
}

# 亮色基础面板（100% 纯透明，适配暖杏浅色壁纸）
_LIGHT_BASE: Dict[str, Any] = {
    "is_dark": False,
    "card_bg_rgba": (0, 0, 0, 1),  # 视觉 100% 纯透明，仅捕获鼠标事件
    "card_border_rgba": None,
    "text_primary": "#29130f",
    "text_secondary": "#4a2620",
    "text_muted": "#703d33",
    "divider_rgba": (138, 71, 82, 72),
    "tab_border_rgba": (138, 71, 82, 76),
    "tab_hover_rgba": (138, 71, 82, 32),
    "empty_cell_rgba": (116, 66, 54, 32),
    "ring_track_rgba": (100, 52, 50, 40),
    "hover_border": "#29130f",
    "ring_colors": {
        "gem_5h": "#0ea5e9",  # 晴空蓝（5时较亮）
        "gem_wk": "#1d4ed8",  # 深湛蓝（周更深）
        "cla_5h": "#f97316",  # 亮暖橘（5时较亮）
        "cla_wk": "#b83214",  # 深赤橘（周更深）
        "gpt_5h": "#ec4899",  # 樱花粉（5时较亮）
        "gpt_wk": "#9d174d",  # 深玫红（周更深）
    },
    "model_heat_scales": {
        "gem": ["#7dd3fc", "#0ea5e9", "#0369a1", "#0c4a6e"],
        "cla": ["#fdba74", "#f97316", "#c2410c", "#9a3412"],
        "gpt": ["#f59ec4", "#ec5b99", "#d12472", "#8f134b"],
    },
    "model_tab_bg": {
        "gem": "#0369a1",
        "cla": "#c2410c",
        "gpt": "#9d174d",
    },
}

# 暗色基础面板（半透暗夜圆角底板隔绝底层文字干扰 + 亮白锐利字 + 发光热力阶梯）
_DARK_BASE: Dict[str, Any] = {
    "is_dark": True,
    "card_bg_rgba": (17, 15, 29, 224),
    "card_border_rgba": (167, 139, 250, 78),
    "text_primary": "#f8fafc",
    "text_secondary": "#e2e8f0",
    "text_muted": "#94a3b8",
    "divider_rgba": (226, 232, 240, 42),
    "tab_border_rgba": (226, 232, 240, 52),
    "tab_hover_rgba": (255, 255, 255, 28),
    "empty_cell_rgba": (255, 255, 255, 22),
    "ring_track_rgba": (255, 255, 255, 36),
    "hover_border": "#ffffff",
    "ring_colors": {
        "gem_5h": "#38bdf8",  # 亮晴空蓝（5时较亮）
        "gem_wk": "#2563eb",  # 浓郁湛蓝（周更深）
        "cla_5h": "#fb923c",  # 亮暖橘（5时较亮）
        "cla_wk": "#dc2626",  # 深赤橘红（周更深）
        "gpt_5h": "#f472b6",  # 亮樱花粉（5时较亮）
        "gpt_wk": "#be185d",  # 深玫瑰红（周更深）
    },
    # 暗色热力图：低量深沉 -> 高量明亮发光
    "model_heat_scales": {
        "gem": ["#0c4a6e", "#0284c7", "#38bdf8", "#bae6fd"],
        "cla": ["#7c2d12", "#c2410c", "#fb923c", "#fed7aa"],
        "gpt": ["#831843", "#be185d", "#f472b6", "#fbcfe8"],
    },
    "model_tab_bg": {
        "gem": "#0284c7",
        "cla": "#ea580c",
        "gpt": "#db2777",
    },
}

# 默认主题（用户选定的默认配色）
DEFAULT_THEME = "light_iris"

# 统一主题注册表：命名规范（亮）某某主题 / （暗）某某主题
THEMES: Dict[str, Dict[str, Any]] = {
    "light_iris": {
        **_LIGHT_BASE,
        "name": "（亮）梦幻鸢尾紫 · 默认",
        "all_scale": ["#c4b5fd", "#8b5cf6", "#6d28d9", "#4c1d95"],
        "all_tab_bg": "#5b21b6",
    },
    "light_lilac": {
        **_LIGHT_BASE,
        "name": "（亮）香芋丁香紫",
        "all_scale": ["#e2a8f7", "#bd5be8", "#9122c4", "#5e1282"],
        "all_tab_bg": "#7e22ce",
    },
    "light_nebula": {
        **_LIGHT_BASE,
        "name": "（亮）蓝调星云紫",
        "all_scale": ["#b4bdfc", "#7478f2", "#4f46c9", "#312687"],
        "all_tab_bg": "#4338ca",
    },
    "light_matcha": {
        **_LIGHT_BASE,
        "name": "（亮）清新森系绿",
        "text_primary": "#11261b",
        "text_secondary": "#1f4230",
        "text_muted": "#3f6953",
        "divider_rgba": (45, 106, 79, 72),
        "tab_border_rgba": (45, 106, 79, 78),
        "tab_hover_rgba": (45, 106, 79, 32),
        "empty_cell_rgba": (45, 106, 79, 30),
        "ring_track_rgba": (36, 84, 62, 40),
        "hover_border": "#11261b",
        "all_scale": ["#86efac", "#22c55e", "#15803d", "#14532d"],
        "all_tab_bg": "#15803d",
    },
    "light_ocean": {
        **_LIGHT_BASE,
        "name": "（亮）晴空海洋蓝",
        "text_primary": "#0f2036",
        "text_secondary": "#1e3a5f",
        "text_muted": "#466487",
        "divider_rgba": (37, 99, 175, 72),
        "tab_border_rgba": (37, 99, 175, 78),
        "tab_hover_rgba": (37, 99, 175, 32),
        "empty_cell_rgba": (37, 99, 175, 28),
        "ring_track_rgba": (30, 64, 120, 40),
        "hover_border": "#0f2036",
        "all_scale": ["#93c5fd", "#3b82f6", "#1d4ed8", "#1e3a8a"],
        "all_tab_bg": "#1d4ed8",
    },
    "light_teal": {
        **_LIGHT_BASE,
        "name": "（亮）薄荷青碧",
        "text_primary": "#0d2624",
        "text_secondary": "#1b4340",
        "text_muted": "#426e6a",
        "divider_rgba": (15, 118, 110, 72),
        "tab_border_rgba": (15, 118, 110, 78),
        "tab_hover_rgba": (15, 118, 110, 32),
        "empty_cell_rgba": (15, 118, 110, 28),
        "ring_track_rgba": (19, 78, 74, 40),
        "hover_border": "#0d2624",
        "all_scale": ["#5eead4", "#14b8a6", "#0f766e", "#134e4a"],
        "all_tab_bg": "#0f766e",
    },
    "light_sakura": {
        **_LIGHT_BASE,
        "name": "（亮）绯樱玫瑰粉",
        "text_primary": "#361121",
        "text_secondary": "#592038",
        "text_muted": "#82435c",
        "divider_rgba": (190, 24, 93, 68),
        "tab_border_rgba": (190, 24, 93, 76),
        "tab_hover_rgba": (190, 24, 93, 30),
        "empty_cell_rgba": (157, 23, 77, 28),
        "ring_track_rgba": (131, 24, 67, 38),
        "hover_border": "#361121",
        "all_scale": ["#f9a8d4", "#ec4899", "#be185d", "#831843"],
        "all_tab_bg": "#be185d",
    },
    "light_amber": {
        **_LIGHT_BASE,
        "name": "（亮）落日琥珀橙",
        "text_primary": "#2e180a",
        "text_secondary": "#522c13",
        "text_muted": "#7c4a27",
        "divider_rgba": (180, 83, 9, 72),
        "tab_border_rgba": (180, 83, 9, 78),
        "tab_hover_rgba": (180, 83, 9, 30),
        "empty_cell_rgba": (146, 64, 14, 30),
        "ring_track_rgba": (120, 53, 15, 40),
        "hover_border": "#2e180a",
        "all_scale": ["#fcd34d", "#f59e0b", "#d97706", "#92400e"],
        "all_tab_bg": "#b45309",
    },
    "light_coral": {
        **_LIGHT_BASE,
        "name": "（亮）朱砂赤陶红",
        "text_primary": "#361116",
        "text_secondary": "#5c1f28",
        "text_muted": "#87414b",
        "divider_rgba": (190, 18, 60, 68),
        "tab_border_rgba": (190, 18, 60, 76),
        "tab_hover_rgba": (190, 18, 60, 30),
        "empty_cell_rgba": (159, 18, 57, 28),
        "ring_track_rgba": (136, 19, 55, 38),
        "hover_border": "#361116",
        "all_scale": ["#fca5a5", "#f43f5e", "#be123c", "#881337"],
        "all_tab_bg": "#be123c",
    },
    "light_ink": {
        **_LIGHT_BASE,
        "name": "（亮）极简水墨灰",
        "text_primary": "#0f172a",
        "text_secondary": "#334155",
        "text_muted": "#64748b",
        "divider_rgba": (71, 85, 105, 72),
        "tab_border_rgba": (71, 85, 105, 78),
        "tab_hover_rgba": (71, 85, 105, 30),
        "empty_cell_rgba": (71, 85, 105, 30),
        "ring_track_rgba": (51, 65, 85, 42),
        "hover_border": "#0f172a",
        "all_scale": ["#cbd5e1", "#64748b", "#334155", "#0f172a"],
        "all_tab_bg": "#1e293b",
    },
    "dark_starlight": {
        **_DARK_BASE,
        "name": "（暗）星夜紫韵",
        "card_bg_rgba": (18, 15, 31, 224),
        "card_border_rgba": (167, 139, 250, 82),
        "all_scale": ["#4c1d95", "#7c3aed", "#a78bfa", "#ddd6fe"],
        "all_tab_bg": "#7c3aed",
    },
    "dark_cyber": {
        **_DARK_BASE,
        "name": "（暗）赛博霓虹",
        "card_bg_rgba": (11, 17, 32, 226),
        "card_border_rgba": (56, 189, 248, 86),
        "all_scale": ["#1e3a8a", "#4f46e5", "#38bdf8", "#a5f3fc"],
        "all_tab_bg": "#4f46e5",
    },
    "dark_ghost": {
        **_DARK_BASE,
        "name": "（暗）极简暗透",
        "card_bg_rgba": (14, 14, 22, 142),
        "card_border_rgba": (255, 255, 255, 42),
        "all_scale": ["#581c87", "#9333ea", "#d8b4fe", "#f5d0fe"],
        "all_tab_bg": "#9333ea",
    },
    "dark_emerald": {
        **_DARK_BASE,
        "name": "（暗）黑金翡翠绿",
        "card_bg_rgba": (11, 22, 18, 226),
        "card_border_rgba": (52, 211, 153, 84),
        "all_scale": ["#065f46", "#10b981", "#34d399", "#a7f3d0"],
        "all_tab_bg": "#059669",
    },
    "dark_aurora": {
        **_DARK_BASE,
        "name": "（暗）极光青蓝",
        "card_bg_rgba": (9, 21, 28, 226),
        "card_border_rgba": (45, 212, 191, 84),
        "all_scale": ["#115e59", "#0d9488", "#2dd4bf", "#99f6e4"],
        "all_tab_bg": "#0d9488",
    },
    "dark_amber": {
        **_DARK_BASE,
        "name": "（暗）黑金熔岩橙",
        "card_bg_rgba": (24, 17, 12, 228),
        "card_border_rgba": (251, 191, 36, 86),
        "all_scale": ["#78350f", "#d97706", "#fbbf24", "#fef08a"],
        "all_tab_bg": "#d97706",
    },
    "dark_crimson": {
        **_DARK_BASE,
        "name": "（暗）暗夜绯红",
        "card_bg_rgba": (26, 13, 19, 226),
        "card_border_rgba": (251, 113, 133, 84),
        "all_scale": ["#881337", "#e11d48", "#fb7185", "#fecdd3"],
        "all_tab_bg": "#e11d48",
    },
    "dark_obsidian": {
        **_DARK_BASE,
        "name": "（暗）曜石霜白",
        "card_bg_rgba": (15, 17, 21, 228),
        "card_border_rgba": (226, 232, 240, 72),
        "all_scale": ["#334155", "#64748b", "#cbd5e1", "#f8fafc"],
        "all_tab_bg": "#475569",
    },
}

# 兼容旧配置键名迁移
_LEGACY_THEME_MAP = {
    "iris": "light_iris",
    "lilac": "light_lilac",
    "nebula": "light_nebula",
}

TABS = [
    ("all", "全部"),
    ("gem", "Gemini"),
    ("cla", "Claude"),
    ("gpt", "ChatGPT"),
]


@dataclass
class WidgetConfig:
    x: Optional[int] = None
    y: Optional[int] = None
    size_preset: str = "large"  # standard | large | xlarge
    width: int = 820
    height: int = 278
    active_tab: str = "all"
    theme: str = "light_iris"
    opacity: int = 100  # 整体不透明度百分比（25~100）
    always_on_top: bool = False
    locked: bool = False
    click_through: bool = False  # 整窗鼠标点击穿透（仍保留悬停详情浮窗）
    local_refresh_sec: int = 5
    quota_refresh_sec: int = 45


def load_config() -> WidgetConfig:
    source_file = CONFIG_FILE
    if not source_file.exists() and _LEGACY_CONFIG_FILE.exists():
        source_file = _LEGACY_CONFIG_FILE
    if not source_file.exists():
        return WidgetConfig()
    try:
        raw = json.loads(source_file.read_text(encoding="utf-8"))
        cfg = WidgetConfig()
        for key in asdict(cfg).keys():
            if key in raw:
                setattr(cfg, key, raw[key])

        if "always_on_top" not in raw and "window_layer" in raw:
            cfg.always_on_top = raw["window_layer"] == "top"

        # 迁移旧版 purple_tone -> theme
        if "theme" not in raw and "purple_tone" in raw:
            cfg.theme = _LEGACY_THEME_MAP.get(raw["purple_tone"], DEFAULT_THEME)
        elif cfg.theme in _LEGACY_THEME_MAP:
            cfg.theme = _LEGACY_THEME_MAP[cfg.theme]

        if cfg.theme not in THEMES:
            cfg.theme = DEFAULT_THEME
        if cfg.size_preset not in SIZE_PRESETS:
            cfg.size_preset = "large"
        if cfg.active_tab not in {"all", "gem", "cla", "gpt"}:
            cfg.active_tab = "all"
        # 将旧版慢速默认刷新周期(30/180)自动升级为实时刷新周期(5/45)
        if raw.get("local_refresh_sec") == 30 and raw.get("quota_refresh_sec") == 180:
            cfg.local_refresh_sec = 5
            cfg.quota_refresh_sec = 45
        cfg.always_on_top = bool(cfg.always_on_top)
        cfg.locked = bool(cfg.locked)
        cfg.click_through = bool(cfg.click_through)
        cfg.opacity = max(25, min(100, int(cfg.opacity)))
        cfg.local_refresh_sec = max(3, min(60, int(cfg.local_refresh_sec)))
        cfg.quota_refresh_sec = max(20, min(600, int(cfg.quota_refresh_sec)))
        cfg.width = max(560, min(1200, int(cfg.width)))
        cfg.height = max(210, min(460, int(cfg.height)))
        if source_file == _LEGACY_CONFIG_FILE and not CONFIG_FILE.exists():
            save_config(cfg)
        return cfg
    except Exception:
        return WidgetConfig()


def save_config(cfg: WidgetConfig) -> None:
    tmp_file: Optional[Path] = None
    try:
        CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(asdict(cfg), ensure_ascii=False, indent=2)
        tmp_file = CONFIG_FILE.with_suffix(f".json.{os.getpid()}.tmp")
        tmp_file.write_text(payload, encoding="utf-8")
        os.replace(tmp_file, CONFIG_FILE)
    except Exception:
        if tmp_file is not None:
            try:
                tmp_file.unlink(missing_ok=True)
            except Exception:
                pass
