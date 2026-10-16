"""车牌识别页面：图片识别 / 摄像头实时识别 + 一键入场出场。"""
from __future__ import annotations

import datetime as _dt
from pathlib import Path
from typing import Optional

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QImage, QPixmap
from PyQt5.QtWidgets import (
    QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QRadioButton, QSizePolicy, QVBoxLayout, QWidget, QButtonGroup,
)

from ...config import DATA_DIR, VEHICLE_TYPES
from ...dao import BlacklistDAO
from ...recognition.base import RecognitionResult
from ...recognition.factory import available_engines, get_engine
from ...recognition.plate_utils import is_valid_plate, normalize_plate
from ...services.parking import (
    BlacklistHitError, DuplicateEntryError, ParkingError, ParkingFullError,
    VehicleNotInParkError,
)
from ...utils import money, now_str
from ..video_view import VideoView
from ..widgets import Card, DataTable, ask_confirm, hint, section_title, show_error, show_info, show_warning
from ..workers import CameraWorker, RecognizeWorker

SNAPSHOT_DIR = DATA_DIR / "snapshots"
SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)


class RecognitionPage(QWidget):
    """识别页面（直接继承 QWidget，自行组织布局）。"""

    title = "车牌识别"

    def __init__(self, window, parent=None) -> None:
        super().__init__(parent)
        self.window = window
        self.db = window.db
        self.parking = window.parking
        self.context = window.context
        self.camera: Optional[CameraWorker] = None
        self.worker: Optional[RecognizeWorker] = None
        self.current_result: Optional[RecognitionResult] = None
        self.current_image = None
        self.current_source_name = ""
        self._build()

    # ================================================================ 布局
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

        header = QHBoxLayout()
        left = QVBoxLayout()
        left.setSpacing(2)
        title = QLabel("车牌识别")
        title.setObjectName("PageTitle")
        left.addWidget(title)
        sub = QLabel("支持图片识别与摄像头实时识别，识别结果可直接办理入场/出场")
        sub.setObjectName("PageSubtitle")
        left.addWidget(sub)
        header.addLayout(left)
        header.addStretch(1)

        self.engine_combo = QComboBox()
        self.engine_combo.setMinimumWidth(230)
        for key, display, ok, note in available_engines():
            self.engine_combo.addItem(f"{display}{'' if ok else '（不可用）'}", key)
            self.engine_combo.setItemData(self.engine_combo.count() - 1, note, Qt.ToolTipRole)
        header.addWidget(QLabel("识别引擎："))
        header.addWidget(self.engine_combo)
        self.reload_button = QPushButton("重新加载引擎")
        self.reload_button.clicked.connect(self._reload_engine)
        header.addWidget(self.reload_button)
        root.addLayout(header)

        body = QHBoxLayout()
        body.setSpacing(12)
        body.addWidget(self._build_left(), 3)
        body.addWidget(self._build_right(), 2)
        root.addLayout(body, 1)

        self._sync_engine()

    # ---------------------------------------------------------------- 左：画面
    def _build_left(self) -> QWidget:
        card = Card(padding=14)
        bar = QHBoxLayout()
        self.mode_image = QRadioButton("图片识别")
        self.mode_camera = QRadioButton("摄像头实时识别")
        self.mode_image.setChecked(True)
        self.mode_image.toggled.connect(self._on_mode_changed)
        bar.addWidget(self.mode_image)
        bar.addWidget(self.mode_camera)
        bar.addStretch(1)
        self.source_combo = QComboBox()
        self.source_combo.setMinimumWidth(150)
        self.source_combo.addItem("摄像头 0", 0)
        self.source_combo.addItem("摄像头 1", 1)
        self.source_combo.addItem("摄像头 2", 2)
        self.source_combo.addItem("选择视频文件…", "file")
        bar.addWidget(QLabel("视频源："))
        bar.addWidget(self.source_combo)
        card.add_layout(bar)

        self.video = VideoView("请选择图片，或切换到摄像头实时识别")
        card.add(self.video)

        actions = QHBoxLayout()
        self.open_button = QPushButton("打开图片")
        self.open_button.setObjectName("Primary")
        self.open_button.clicked.connect(self.open_image)
        actions.addWidget(self.open_button)

        self.start_button = QPushButton("开始识别")
        self.start_button.setObjectName("Success")
        self.start_button.clicked.connect(self.start_camera)
        self.start_button.setEnabled(False)
        actions.addWidget(self.start_button)

        self.stop_button = QPushButton("停止")
        self.stop_button.setObjectName("Danger")
        self.stop_button.clicked.connect(self.stop_camera)
        self.stop_button.setEnabled(False)
        actions.addWidget(self.stop_button)

        self.recognize_button = QPushButton("重新识别")
        self.recognize_button.clicked.connect(lambda: self.recognize_current())
        actions.addWidget(self.recognize_button)

        self.save_button = QPushButton("保存抓拍")
        self.save_button.clicked.connect(self.save_snapshot)
        actions.addWidget(self.save_button)
        actions.addStretch(1)
        card.add_layout(actions)

        self.left_actions = actions
        card.add(hint("提示：摄像头模式下每 0.35 秒自动识别一次；图片模式下可重复点击「重新识别」。"
                      "无摄像头时可选择「演示引擎」走通完整业务流程。"))
        return card

    # ---------------------------------------------------------------- 右：结果
    def _build_right(self) -> QWidget:
        card = Card(padding=16)
        card.add(section_title("识别结果"))

        self.plate_label = QLabel("— — —")
        self.plate_label.setObjectName("PlateBig")
        self.plate_label.setProperty("state", "empty")
        self.plate_label.setAlignment(Qt.AlignCenter)
        self.plate_label.setMinimumHeight(76)
        card.add(self.plate_label)

        info = QHBoxLayout()
        self.status_label = QLabel("等待识别")
        self.status_label.setObjectName("Hint")
        info.addWidget(self.status_label)
        info.addStretch(1)
        card.add_layout(info)

        grid = QHBoxLayout()
        self.engine_label = QLabel("引擎：-")
        self.engine_label.setObjectName("Hint")
        self.confidence_label = QLabel("置信度：-")
        self.confidence_label.setObjectName("Hint")
        self.elapsed_label = QLabel("耗时：-")
        self.elapsed_label.setObjectName("Hint")
        grid.addWidget(self.engine_label)
        grid.addWidget(self.confidence_label)
        grid.addWidget(self.elapsed_label)
        grid.addStretch(1)
        card.add_layout(grid)

        card.add(section_title("候选结果"))
        self.candidate_table = DataTable(["车牌", "置信度"], stretch_last=True)
        self.candidate_table.setMinimumHeight(120)
        self.candidate_table.setMaximumHeight(150)
        card.add(self.candidate_table)

        card.add(section_title("业务操作"))
        form = QHBoxLayout()
        form.addWidget(QLabel("车牌号"))
        self.plate_input = QLineEdit()
        self.plate_input.setObjectName("PlateInput")
        self.plate_input.setPlaceholderText("可人工修正后办理")
        self.plate_input.setMaxLength(10)
        form.addWidget(self.plate_input, 1)
        card.add_layout(form)

        form2 = QHBoxLayout()
        form2.addWidget(QLabel("车辆类型"))
        self.type_combo = QComboBox()
        for key, label in VEHICLE_TYPES.items():
            self.type_combo.addItem(label, key)
        form2.addWidget(self.type_combo)
        form2.addStretch(1)
        card.add_layout(form2)

        buttons = QHBoxLayout()
        self.enter_button = QPushButton("确认入场")
        self.enter_button.setObjectName("Primary")
        self.enter_button.setMinimumHeight(36)
        self.enter_button.clicked.connect(self.do_enter)
        buttons.addWidget(self.enter_button)

        self.exit_button = QPushButton("确认出场")
        self.exit_button.setObjectName("Success")
        self.exit_button.setMinimumHeight(36)
        self.exit_button.clicked.connect(self.do_exit)
        buttons.addWidget(self.exit_button)
        card.add_layout(buttons)

        self.biz_hint = hint("")
        card.add(self.biz_hint)
        card.addStretch(1)

        self.capital_buttons = buttons
        return card

    # ================================================================ 引擎
    def _sync_engine(self) -> None:
        key = self.engine_combo.currentData()
        threshold = self.db.get_float("confidence_threshold", 0.6)
        self.context.engine = get_engine(key, threshold)
        self.engine_label.setText(f"引擎：{self.context.engine.display_name}")

    def _reload_engine(self) -> None:
        self._sync_engine()
        self.status_label.setText(f"已切换识别引擎：{self.context.engine.display_name}")

    def _on_mode_changed(self) -> None:
        image_mode = self.mode_image.isChecked()
        self.open_button.setEnabled(image_mode)
        self.start_button.setEnabled(not image_mode)
        self.source_combo.setEnabled(not image_mode)
        if image_mode:
            self.stop_camera()
            if self.current_image is None:
                self.video.show_message("请选择图片，或切换到摄像头实时识别")
        else:
            self.video.show_message("点击「开始识别」启动摄像头")

    # ================================================================ 图片识别
    def open_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择车牌图片", str(DATA_DIR),
            "图片文件 (*.jpg *.jpeg *.png *.bmp *.webp);;所有文件 (*.*)")
        if not path:
            return
        from ...imageio import imread

        image = imread(path)
        if image is None:
            show_error(self, "图片读取失败，请确认文件格式正确、路径可访问")
            return
        self.current_image = image
        self.current_source_name = Path(path).name
        self.video.show_frame(image)
        self.recognize_current()

    def recognize_current(self) -> None:
        if self.current_image is None:
            show_warning(self, "请先打开一张图片")
            return
        if not is_valid_plate(self.plate_input.text()) and not self.plate_input.text():
            pass
        self.status_label.setText("识别中…")
        self.worker = RecognizeWorker(self.context.engine, self.current_image)
        self.worker.done.connect(self._on_recognized)
        self.worker.start()

    def _on_recognized(self, result: RecognitionResult, annotated) -> None:
        self.current_result = result
        if annotated is not None:
            self.video.show_frame(annotated)
        elif self.current_image is not None:
            self.video.show_frame(self.current_image)
        self._render_result(result)

    # ================================================================ 摄像头
    def start_camera(self) -> None:
        source = self.source_combo.currentData()
        if source == "file":
            path, _ = QFileDialog.getOpenFileName(
                self, "选择视频文件", str(DATA_DIR),
                "视频文件 (*.mp4 *.avi *.mov *.mkv);;所有文件 (*.*)")
            if not path:
                return
            source = path
            self.current_source_name = Path(path).name
        interval = self.db.get_int("recognize_interval_ms", 350)
        self.camera = CameraWorker(self.context.engine, source, interval)
        self.camera.frame_ready.connect(self.video.show_frame)
        self.camera.result_ready.connect(self._on_camera_result)
        self.camera.failed.connect(self._on_camera_failed)
        self.camera.start()
        self.start_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self.status_label.setText("识别中…")

    def stop_camera(self) -> None:
        if self.camera is not None:
            self.camera.stop()
            self.camera = None
        self.start_button.setEnabled(self.mode_camera.isChecked())
        self.stop_button.setEnabled(False)

    def _on_camera_failed(self, message: str) -> None:
        self.status_label.setText(message)
        show_warning(self, message, "摄像头")
        self.stop_camera()

    def _on_camera_result(self, result: RecognitionResult) -> None:
        self.current_result = result
        self._render_result(result, from_camera=True)

    # ================================================================ 渲染
    def _render_result(self, result: RecognitionResult, from_camera: bool = False) -> None:
        plate = result.plate_no or ""
        if plate:
            self.plate_label.setText(plate)
            self.plate_label.setProperty("state", "ok")
            self.plate_input.setText(plate)
            try:
                from ...services.parking import classify_vehicle_type

                vtype = classify_vehicle_type(plate)
                index = self.type_combo.findData(vtype)
                if index >= 0:
                    self.type_combo.setCurrentIndex(index)
            except Exception:
                pass
        else:
            self.plate_label.setText("未识别到车牌")
            self.plate_label.setProperty("state", "warn")
        self.plate_label.style().unpolish(self.plate_label)
        self.plate_label.style().polish(self.plate_label)

        state = "识别成功" if plate else (result.message or "未检测到车牌")
        self.status_label.setText(state)
        self.status_label.setObjectName("StatusOk" if plate else "StatusWarn")
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)

        self.engine_label.setText(f"引擎：{result.engine or '-'}")
        self.confidence_label.setText(
            f"置信度：{result.confidence:.0%}" if plate else "置信度：-")
        self.elapsed_label.setText(f"耗时：{result.elapsed_ms:.0f} ms")

        rows = [[c[0], f"{c[1]:.1%}"] for c in (result.candidates or [])]
        if not rows and plate:
            rows = [[plate, f"{result.confidence:.1%}"]]
        self.candidate_table.set_rows(rows)

        self._update_biz_hint()

    def _update_biz_hint(self) -> None:
        plate = self.plate_input.text().strip()
        if not plate:
            self.biz_hint.setText("")
            return
        parts = []
        record = self.parking.plate_in_park(plate)
        if record:
            preview = self.parking.preview_fee(plate)
            text = f"'{plate}' 当前在场，入场时间 {record.entry_time}，车位 {record.space_code or '未分配'}"
            if preview:
                text += f"，预估费用 {money(preview.amount)}（{preview.duration_text}）"
            parts.append(text)
        else:
            counts = self.parking.capacity()
            parts.append(f"'{plate}' 不在场内，当前剩余车位 {counts['free']} / {counts['total']}")
        reason = self.parking.check_blacklist(plate)
        if reason:
            parts.append(f"⚠ 黑名单：{reason}")
        self.biz_hint.setText("；".join(parts))

    # ================================================================ 业务
    def _current_plate(self) -> str:
        plate = normalize_plate(self.plate_input.text())
        if not plate:
            show_warning(self, "请先识别或手动输入车牌号")
            return ""
        if not is_valid_plate(plate):
            if not ask_confirm(self, f"'{plate}' 不是标准的中国车牌格式，仍要继续吗？"):
                return ""
        return plate

    def do_enter(self) -> None:
        plate = self._current_plate()
        if not plate:
            return
        image_path = self.save_snapshot(silent=True)
        try:
            result = self.parking.enter(
                plate, vehicle_type=self.type_combo.currentData(),
                operator=self.context.operator_name, image_path=image_path)
        except BlacklistHitError as exc:
            if self.context.is_admin and ask_confirm(
                    self, f"{exc}\n\n是否由管理员手工放行？", "黑名单预警"):
                try:
                    result = self.parking.force_enter(
                        plate, operator=self.context.operator_name, reason="管理员手工放行")
                except ParkingError as inner:
                    show_error(self, str(inner))
                    return
            else:
                show_warning(self, str(exc), "黑名单预警")
                return
        except ParkingFullError as exc:
            show_warning(self, str(exc), "车位已满")
            return
        except DuplicateEntryError as exc:
            show_warning(self, str(exc))
            return
        except ParkingError as exc:
            show_error(self, str(exc))
            return

        self._update_biz_hint()
        self.window.refresh_status()
        self.window.notify_data_changed()
        show_info(
            self,
            f"入场登记成功\n\n车牌号：{result.record.plate_no}\n"
            f"车辆类型：{result.record.vehicle_type_label}\n"
            f"分配车位：{result.space.code if result.space else '未分配'}\n"
            f"入场时间：{result.record.entry_time}\n"
            f"{'会员：' + result.member.name if result.member else '非会员'}",
            "入场成功")

    def do_exit(self) -> None:
        plate = self._current_plate()
        if not plate:
            return
        image_path = self.save_snapshot(silent=True)
        try:
            result = self.parking.exit(
                plate, operator=self.context.operator_name, image_path=image_path)
        except VehicleNotInParkError as exc:
            show_warning(self, str(exc))
            return
        except ParkingError as exc:
            show_error(self, str(exc))
            return

        billing = result.billing
        self._update_biz_hint()
        self.window.refresh_status()
        self.window.notify_data_changed()
        show_info(
            self,
            f"出场结算完成\n\n车牌号：{result.record.plate_no}\n"
            f"入场时间：{result.record.entry_time}\n"
            f"出场时间：{result.record.exit_time}\n"
            f"停车时长：{billing.duration_text}（计 {billing.billed_hours} 小时）\n"
            f"计费说明：{billing.detail}\n"
            f"应收金额：{money(billing.amount)}"
            + (f"\n会员优惠：{result.member.name} {billing.discount * 10:.1f} 折"
               if result.member else ""),
            "出场结算")

    # ================================================================ 抓拍
    def save_snapshot(self, silent: bool = False) -> Optional[str]:
        pixmap = self.video.snapshot()
        if pixmap is None:
            if not silent:
                show_warning(self, "当前没有可保存的画面")
            return None
        plate = normalize_plate(self.plate_input.text()) or "未识别"
        stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        path = SNAPSHOT_DIR / f"{stamp}_{plate}.jpg"
        ok = pixmap.save(str(path), "JPG", 90)
        if ok:
            if not silent:
                show_info(self, f"抓拍已保存：\n{path}", "保存成功")
            return str(path)
        if not silent:
            show_error(self, "保存失败，请检查磁盘权限")
        return None

    # ================================================================ 生命周期
    def refresh(self) -> None:
        self._update_biz_hint()

    def close_camera(self) -> None:
        self.stop_camera()
