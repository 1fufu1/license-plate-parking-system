"""界面冒烟测试：离屏构建主窗口与全部功能页并刷新，确保界面不报错。

未安装 PyQt5 时自动跳过（不会导致测试失败）。
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _prepare_app():
    """准备离屏 Qt 环境，返回 (app, 是否可用)。"""
    try:
        import PyQt5  # noqa: F401
    except ImportError:
        return None, False
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if os.environ.get("QT_QPA_PLATFORM") == "offscreen" and os.name == "nt":
        fonts = Path("C:/Windows/Fonts")
        if fonts.is_dir():
            os.environ.setdefault("QT_QPA_FONTDIR", str(fonts))
    from app.ui.qt_env import ensure_qt_plugins

    ensure_qt_plugins()
    from PyQt5.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv[:1])
    return app, True


def _pump(app, times: int = 3) -> None:
    for _ in range(times):
        app.processEvents()


def test_main_window_and_pages_build():
    app, ok = _prepare_app()
    if not ok:
        print("      （跳过：未安装 PyQt5）")
        return

    from app.database import Database
    from app.demo_data import generate_demo_data
    from app.ui.context import AppContext
    from app.ui.main_window import MainWindow

    tmp = Path(tempfile.mkdtemp(prefix="parking_ui_")) / "ui.db"
    db = Database(tmp)
    db.init_schema()
    generate_demo_data(db, days=3, per_day=4, seed=11)

    context = AppContext.create(db)
    context.auth.login("admin", "admin123")
    context.operator_name = "测试管理员"

    window = MainWindow(context)
    window.resize(1280, 800)
    window.show()
    _pump(app, 5)

    assert set(window.pages) >= {"recognition", "inout", "records", "space", "blacklist",
                                "member", "statistics", "users", "settings"}
    for key in list(window.pages):
        window.switch_page(key)
        _pump(app, 3)
    window.close()
    print(f"      已构建并刷新 {len(window.pages)} 个功能页")


def test_permission_hides_admin_pages():
    app, ok = _prepare_app()
    if not ok:
        print("      （跳过：未安装 PyQt5）")
        return

    from app.database import Database
    from app.ui.context import AppContext
    from app.ui.main_window import MainWindow

    tmp = Path(tempfile.mkdtemp(prefix="parking_ui_op_")) / "ui.db"
    db = Database(tmp)
    db.init_schema()
    context = AppContext.create(db)
    context.auth.login("operator", "123456")
    window = MainWindow(context)
    _pump(app, 3)
    assert "users" not in window.pages and "settings" not in window.pages
    assert "recognition" in window.pages and "records" in window.pages
    window.close()
    print("      操作员账号下已正确隐藏管理员菜单")


def test_camera_worker_with_video_file():
    """用合成视频文件验证摄像头线程（无真实摄像头也能验证该代码路径）。"""
    app, ok = _prepare_app()
    if not ok:
        print("      （跳过：未安装 PyQt5）")
        return
    try:
        import cv2
        import numpy as np
    except ImportError:
        print("      （跳过：未安装 opencv-python）")
        return

    from PyQt5.QtCore import QTimer

    from app.recognition.factory import get_engine
    from app.ui.workers import CameraWorker

    tmp = Path(tempfile.mkdtemp(prefix="parking_cam_"))
    video = tmp / "gate.avi"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"MJPG"), 20, (640, 360))
    if not writer.isOpened():
        print("      （跳过：当前环境不支持 MJPG 视频写入）")
        return
    for _ in range(80):
        frame = np.full((360, 640, 3), 35, dtype=np.uint8)
        cv2.rectangle(frame, (180, 250), (460, 330), (190, 60, 20), -1)
        writer.write(frame)
    writer.release()

    worker = CameraWorker(get_engine("simulated", 0.6), source=str(video), interval_ms=120)
    frames, results, errors = [], [], []
    worker.frame_ready.connect(lambda _f: frames.append(1))
    worker.result_ready.connect(lambda r: results.append(r))
    worker.failed.connect(lambda m: errors.append(m))
    worker.start()
    QTimer.singleShot(2500, lambda: (worker.stop(), app.quit()))
    app.exec_()

    assert not errors, f"摄像头线程报错：{errors}"
    assert len(frames) > 10, f"采集帧数过少：{len(frames)}"
    assert len(results) >= 2, f"识别结果过少：{len(results)}"
    assert results[-1].plate_no, "识别结果车牌为空"
    print(f"      采集 {len(frames)} 帧，产生 {len(results)} 次识别结果")


def test_services_end_to_end():
    """不依赖界面：登录 → 入场 → 出场 → 查询 的完整链路。"""
    from app.dao import RecordDAO, SpaceDAO
    from app.database import Database
    from app.services.auth import AuthService
    from app.services.parking import ParkingService

    tmp = Path(tempfile.mkdtemp(prefix="parking_e2e_")) / "e2e.db"
    db = Database(tmp)
    db.init_schema()
    SpaceDAO.rebuild(5, db)
    auth = AuthService(db)
    user = auth.login("admin", "admin123")
    service = ParkingService(db)

    entry = service.enter("京A12345", operator=user.username,
                          entry_time="2026-05-01 09:00:00")
    assert entry.space is not None
    assert SpaceDAO.counts(db)["occupied"] == 1

    exit_result = service.exit("京A12345", operator=user.username,
                               exit_time="2026-05-01 11:30:00")
    assert exit_result.billing.minutes == 150
    assert exit_result.billing.billed_hours == 3
    assert exit_result.billing.amount == 6.0
    assert SpaceDAO.counts(db)["occupied"] == 0

    records = RecordDAO.list_records(plate="京A12345", db=db)
    assert len(records) == 1 and records[0].status == "out" and records[0].fee == 6.0
    print("      完整业务链路验证通过（150 分钟 → 3 小时 → 6.00 元）")


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from _runner import collect

    failed = 0
    for name, fn in collect(sys.modules[__name__]):
        try:
            fn()
            print(f"[PASS] {name}")
        except Exception as exc:
            failed += 1
            import traceback

            traceback.print_exc()
            print(f"[FAIL] {name}: {exc}")
    raise SystemExit(1 if failed else 0)
