from __future__ import annotations

import json
from pathlib import Path

from astrbot_plugin_xiangqi.main import XiangqiPlugin

PLUGIN_DIR = Path(__file__).resolve().parents[1]


def test_package_and_entrypoint() -> None:
    for name in (
        "metadata.yaml",
        "_conf_schema.json",
        "README.md",
        "main.py",
        "engine.py",
        "renderer.py",
    ):
        assert (PLUGIN_DIR / name).is_file()
    schema = json.loads((PLUGIN_DIR / "_conf_schema.json").read_text(encoding="utf-8"))
    assert schema["allow_draw_offer"]["default"] is True
    assert XiangqiPlugin.__name__ == "XiangqiPlugin"
