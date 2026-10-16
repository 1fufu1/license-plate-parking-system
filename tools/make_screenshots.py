"""离屏渲染，自动生成各功能页面截图（用于说明文档）。

用法：
    python tools/make_screenshots.py
输出目录：docs/screenshots/
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# offscreen 平台默认找不到系统字体（表现为界面文字全部不显示），显式指定字体目录
if os.environ.get("QT_QPA_PLATFORM") == "offscreen" and os.name == "nt":
    _fonts = Path("C:/Windows/Fonts")
    if _fonts.is_dir():
        os.environ.setdefault("QT_QPA_FONTDIR", str(_fonts))

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

OUT_DIR = ROOT / "docs" / "screenshots"
DEMO_DB = ROOT / "data" / "screenshot_demo.db"


def make_sample_plate(plate: str, new_energy: bool = False) -> "object":
    """用 PIL 合成一张车牌图片（蓝底白字 / 绿底黑字），返回 BGR ndarray。"""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont

    width, height = 460, 150
    bg = (30, 200, 90) if new_energy else (26, 68, 190)
    fg = (0, 0, 0) if new_energy else (255, 255, 255)
    image = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(image)
    draw.rectangle([2, 2, width - 3, height - 3], outline=(255, 255, 255), width=3)

    font = None
    for name in ("msyhbd.ttc", "msyh.ttc", "simhei.ttf"):
        path = Path("C:/Windows/Fonts") / name
        if path.exists():
            font = ImageFont.truetype(str(path), 92)
            break
    if font is None:  # pragma: no cover
        font = ImageFont.load_default()
    draw.text((width / 2, height / 2 + 4), plate, font=font, fill=fg, anchor="mm")

    canvas = Image.new("RGB", (1280, 720), (34, 40, 52))
    draw2 = ImageDraw.Draw(canvas)
    draw2.ellipse([180, 60, 1100, 660], fill=(48, 56, 72))
    canvas.paste(image, (410, 430))
    import cv2

    return cv2.cvtColor(np.array(canvas), cv2.COLOR_RGB2BGR)


def process(app, times: int = 12) -> None:
    for _ in range(times):
        app.processEvents()
        time.sleep(0.05)


def main() -> int:
    from app.ui.qt_env import ensure_qt_plugins

    ensure_qt_plugins()
    from PyQt5.QtWidgets import QApplication

    from app.database import Database
    from app.demo_data import generate_demo_data
    from app.ui.context import AppContext
    from app.ui.login_dialog import LoginDialog
    from app.ui.main_window import MainWindow

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if DEMO_DB.exists():
        DEMO_DB.unlink()
    db = Database(DEMO_DB)
    db.init_schema()
    generate_demo_data(db, days=20, per_day=9)
    db.set_setting("recognize_engine", "hyperlpr")

    app = QApplication(sys.argv)
    from main import load_stylesheet
    from PyQt5.QtGui import QFont

    app.setFont(QFont("Microsoft YaHei UI", 9))
    app.setStyleSheet(load_stylesheet())

    context = AppContext.create(db)

    # ---- 登录界面
    dialog = LoginDialog(context)
    dialog.show()
    process(app)
    dialog.grab().save(str(OUT_DIR / "01_登录.png"))
    dialog.close()

    context.auth.login("admin", "admin123")
    context.operator_name = "系统管理员"

    window = MainWindow(context)
    window.resize(1500, 940)
    window.show()
    process(app, 20)

    names = {
        "dashboard": "02_工作台",
        "recognition": "03_车牌识别",
        "inout": "04_车辆进出管理",
        "records": "05_停车记录查询",
        "space": "06_车位状态管理",
        "blacklist": "07_黑名单管理",
        "member": "08_会员管理",
        "statistics": "09_统计报表",
        "users": "10_用户权限管理",
        "settings": "11_系统设置",
    }

    # 识别页：先放一张合成车牌并真实识别一次，让截图有识别结果
    page = window.pages.get("recognition")
    try:
        image = make_sample_plate("京A88888")
        result = context.engine.recognize(image, draw=True)
        page.current_image = image
        page.video.show_frame(result.annotated if result.annotated is not None else image)
        page._render_result(result)
        print("识别页样例结果：", result.plate_no, round(result.confidence, 3), result.engine)
    except Exception as exc:  # pragma: no cover
        print("识别页样例生成失败：", exc)

    for key, filename in names.items():
        if key not in window.pages:
            continue
        window.switch_page(key)
        process(app, 14)
        window.grab().save(str(OUT_DIR / f"{filename}.png"))
        print("已保存", filename)

    # 识别页单独补一张“含识别结果”的（switch_page 会刷新页面状态）
    window.switch_page("recognition")
    try:
        image = make_sample_plate("京A88888")
        result = context.engine.recognize(image, draw=True)
        page.video.show_frame(result.annotated if result.annotated is not None else image)
        page._render_result(result)
    except Exception:
        pass
    process(app, 14)
    window.grab().save(str(OUT_DIR / "03_车牌识别.png"))
    print("已保存 03_车牌识别（含识别结果）")

    # 删除首页占位说明
    readme = OUT_DIR / "README.md"
    readme.write_text(
        "# 界面截图\n\n由 tools/make_screenshots.py 自动生成（离屏渲染）。\n",
        encoding="utf-8")
    print("完成，输出目录：", OUT_DIR)
    db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
