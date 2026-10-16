"""系统设置页面：计费参数、识别参数、数据维护。"""
from __future__ import annotations

import shutil
from pathlib import Path

from PyQt5.QtWidgets import (
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

from ...config import DATA_DIR, DB_PATH, SETTING_LABELS
from ...dao import SpaceDAO
from ...utils import to_float, to_int
from ..widgets import Card, ask_confirm, hint, section_title, show_error, show_info, show_warning

NUMERIC_KEYS = {
    "rate_small", "rate_large", "rate_new_energy", "free_minutes",
    "daily_cap_small", "daily_cap_large", "daily_cap_new_energy",
    "member_discount", "total_spaces", "zone_count",
    "recognize_interval_ms", "confidence_threshold",
}


class SettingsPage(QWidget):
    title = "系统设置"

    def __init__(self, window, parent=None) -> None:
        super().__init__(parent)
        self.window = window
        self.db = window.db
        self.context = window.context
        self.edits = {}
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

        head = QVBoxLayout()
        head.setSpacing(2)
        title = QLabel("系统设置")
        title.setObjectName("PageTitle")
        head.addWidget(title)
        sub = QLabel("计费规则、识别参数与数据维护（修改计费参数后立即对新的出场结算生效）")
        sub.setObjectName("PageSubtitle")
        head.addWidget(sub)
        root.addLayout(head)

        body = QHBoxLayout()
        body.setSpacing(12)

        fee_card = Card()
        fee_card.add(section_title("计费与车位参数"))
        fee_form = QFormLayout()
        fee_form.setSpacing(8)
        for key in ("rate_small", "rate_large", "rate_new_energy", "free_minutes",
                    "daily_cap_small", "daily_cap_large", "daily_cap_new_energy",
                    "member_discount", "total_spaces", "zone_count"):
            edit = QLineEdit()
            fee_form.addRow(SETTING_LABELS.get(key, key), edit)
            self.edits[key] = edit
        fee_card.add_layout(fee_form)
        fee_card.add(hint("计费规则：停车时长 = 出场时间 - 入场时间；不满 1 小时按 1 小时计费；"
                          "停车时长不超过免费时长时不计费。"))
        body.addWidget(fee_card, 1)

        rec_card = Card()
        rec_card.add(section_title("识别与业务参数"))
        rec_form = QFormLayout()
        rec_form.setSpacing(8)
        for key in ("recognize_engine", "recognize_interval_ms", "confidence_threshold",
                    "allow_manual_entry", "blacklist_alert"):
            edit = QLineEdit()
            rec_form.addRow(SETTING_LABELS.get(key, key), edit)
            self.edits[key] = edit
        rec_card.add_layout(rec_form)
        rec_card.add(hint("识别引擎可选 auto / hyperlpr / opencv / simulated；"
                          "confidence_threshold 为 0~1 的置信度阈值。"))
        body.addWidget(rec_card, 1)
        root.addLayout(body)

        buttons = QHBoxLayout()
        save_button = QPushButton("保存设置")
        save_button.setObjectName("Primary")
        save_button.setMinimumHeight(36)
        save_button.clicked.connect(self.save_settings)
        buttons.addWidget(save_button)

        reload_button = QPushButton("放弃修改")
        reload_button.clicked.connect(self.refresh)
        buttons.addWidget(reload_button)
        buttons.addStretch(1)
        root.addLayout(buttons)

        data_card = Card()
        data_card.add(section_title("数据维护"))
        data_card.add(hint(f"数据库文件：{DB_PATH}"))
        row = QHBoxLayout()
        backup = QPushButton("备份数据库")
        backup.clicked.connect(self.backup_database)
        row.addWidget(backup)

        reset_data = QPushButton("清空业务数据")
        reset_data.clicked.connect(self.reset_data)
        row.addWidget(reset_data)

        demo = QPushButton("生成演示数据")
        demo.clicked.connect(self.generate_demo)
        row.addWidget(demo)
        row.addStretch(1)
        data_card.add_layout(row)
        root.addWidget(data_card)
        root.addStretch(1)

    # ================================================================
    def refresh(self) -> None:
        settings = self.db.all_settings()
        for key, edit in self.edits.items():
            edit.setText(str(settings.get(key, "")))

    def save_settings(self) -> None:
        if not self.context.require_admin(self):
            return
        values = {}
        for key, edit in self.edits.items():
            text = edit.text().strip()
            if key in NUMERIC_KEYS:
                if text == "":
                    show_warning(self, f"「{SETTING_LABELS.get(key, key)}」不能为空")
                    return
                try:
                    number = float(text)
                except ValueError:
                    show_warning(self, f"「{SETTING_LABELS.get(key, key)}」必须是数字")
                    return
                if key == "member_discount" and not 0 < number <= 1:
                    show_warning(self, "会员折扣必须在 0~1 之间（0.8 表示 8 折）")
                    return
                if key == "confidence_threshold" and not 0 <= number <= 1:
                    show_warning(self, "置信度阈值必须在 0~1 之间")
                    return
                if key in ("zone_count", "total_spaces", "free_minutes",
                           "recognize_interval_ms") and number < 0:
                    show_warning(self, f"「{SETTING_LABELS.get(key, key)}」不能为负数")
                    return
            values[key] = text

        old_total = self.db.get_int("total_spaces", 60)
        for key, value in values.items():
            self.db.set_setting(key, value)
        self.db.log("修改设置", str(values), self.context.operator_name)

        new_total = to_int(values.get("total_spaces"), old_total)
        if new_total != old_total:
            occupied = SpaceDAO.counts(self.db)["occupied"]
            if occupied > 0:
                show_info(self, "设置已保存。\n注意：当前仍有车辆在场，车位总数将在车辆全部出场后"
                                "通过「车位管理 → 重建全部车位」生效。")
            elif ask_confirm(self, f"车位总数由 {old_total} 改为 {new_total}，是否立即重建车位？"):
                SpaceDAO.rebuild(new_total, self.db)
                self.window.refresh_status()
        self.window.reload_engine_from_settings()
        self.window.refresh_status()
        show_info(self, "设置已保存")

    # ================================================================
    def backup_database(self) -> None:
        from ...utils import now_str

        target = DATA_DIR / f"backup_{now_str().replace(':', '').replace(' ', '_')}.db"
        try:
            shutil.copy2(DB_PATH, target)
        except Exception as exc:
            show_error(self, f"备份失败：{exc}")
            return
        show_info(self, f"数据库已备份到：\n{target}", "备份成功")

    def reset_data(self) -> None:
        if not self.context.require_admin(self):
            return
        if not ask_confirm(self, "将清空全部车辆、记录、会员与黑名单数据，并恢复默认账号与车位。\n"
                                 "此操作不可恢复，确认继续吗？", "危险操作"):
            return
        self.db.reset()
        self.window.refresh_status()
        self.window.notify_data_changed()
        show_info(self, "业务数据已清空，已恢复默认账号、车位与参数")

    def generate_demo(self) -> None:
        if not self.context.require_admin(self):
            return
        try:
            from ...demo_data import generate_demo_data

            summary = generate_demo_data(self.db)
        except Exception as exc:
            show_error(self, f"生成演示数据失败：{exc}")
            return
        self.window.refresh_status()
        self.window.notify_data_changed()
        show_info(self, summary, "演示数据")
