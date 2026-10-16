"""车牌识别与停车场管理系统 —— 程序入口。

运行：
    python main.py
"""
from __future__ import annotations

import sys
import traceback
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))


def load_stylesheet() -> str:
    qss = BASE_DIR / "app" / "ui" / "style.qss"
    if qss.exists():
        return qss.read_text(encoding="utf-8")
    return ""


def main() -> int:
    try:
        import PyQt5  # noqa: F401
    except ImportError as exc:
        print("未安装 PyQt5，请先执行：pip install -r requirements.txt")
        print(f"详细错误：{exc}")
        input("按回车键退出…")
        return 1

    # 必须在创建 QApplication 之前设置 Qt 插件路径（兼容含中文的安装目录）
    from app.ui.qt_env import ensure_qt_plugins

    ensure_qt_plugins()

    from PyQt5.QtCore import Qt
    from PyQt5.QtGui import QFont, QIcon
    from PyQt5.QtWidgets import QApplication, QDialog

    from app.config import APP_NAME, APP_VERSION, ORG_NAME, app_icon_path
    from app.database import get_db
    from app.ui.context import AppContext
    from app.ui.login_dialog import LoginDialog
    from app.ui.main_window import MainWindow

    if hasattr(Qt, "AA_EnableHighDpiScaling"):
        QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    if hasattr(Qt, "AA_UseHighDpiPixmaps"):
        QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(ORG_NAME)
    app.setFont(QFont("Microsoft YaHei UI", 9))
    icon_path = app_icon_path()
    if icon_path and icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))
    app.setStyleSheet(load_stylesheet())

    db = get_db()
    context = AppContext.create(db)

    # 支持「登录 → 主界面 → 切换账号 → 再登录」循环
    try:
        while True:
            dialog = LoginDialog(context)
            if dialog.exec_() != QDialog.Accepted:
                return 0
            window = MainWindow(context)
            window.show()
            app.exec_()
            if not getattr(window, "relogin_requested", False):
                return 0
            context.auth.logout()
    finally:
        # 退出时把 WAL 合并回主库并关闭连接
        db.close()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:  # pragma: no cover
        traceback.print_exc()
        input("程序发生异常，按回车键退出…")
        raise SystemExit(1)
