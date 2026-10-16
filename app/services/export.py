"""报表导出：CSV（UTF-8 BOM，Excel 可直接打开）与 XLSX 多工作表报表。"""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Iterable, List, Optional, Sequence

from ..config import EXPORT_DIR, VEHICLE_TYPES
from ..dao import RecordDAO
from ..models import ParkingRecord
from ..utils import now_str
from .statistics import StatsService


def _stamp() -> str:
    return now_str().replace("-", "").replace(":", "").replace(" ", "_")


def default_path(prefix: str, suffix: str) -> Path:
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    return EXPORT_DIR / f"{prefix}_{_stamp()}.{suffix}"


def export_records_csv(records: Sequence[ParkingRecord], path: Optional[Path | str] = None) -> Path:
    out = Path(path) if path else default_path("停车记录", "csv")
    with open(out, "w", newline="", encoding="utf-8-sig") as fp:
        writer = csv.writer(fp)
        writer.writerow(["序号", "车牌号", "车辆类型", "车位", "入场时间", "出场时间",
                         "停车时长(分钟)", "费用(元)", "状态", "会员", "入场操作员", "出场操作员", "备注"])
        for index, rec in enumerate(records, 1):
            writer.writerow([
                index, rec.plate_no, rec.vehicle_type_label, rec.space_code or "",
                rec.entry_time, rec.exit_time or "",
                rec.duration_minutes if rec.duration_minutes is not None else "",
                f"{rec.fee:.2f}", rec.status_label, "是" if rec.is_member else "否",
                rec.entry_operator, rec.exit_operator, rec.remark,
            ])
    return out


def export_records_excel(records: Sequence[ParkingRecord],
                         path: Optional[Path | str] = None) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    out = Path(path) if path else default_path("停车记录", "xlsx")
    wb = Workbook()
    ws = wb.active
    ws.title = "停车记录"
    headers = ["序号", "车牌号", "车辆类型", "车位", "入场时间", "出场时间",
               "停车时长(分钟)", "费用(元)", "状态", "会员", "入场操作员", "出场操作员", "备注"]
    ws.append(headers)
    head_fill = PatternFill("solid", fgColor="1F6FEB")
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = head_fill
        cell.alignment = Alignment(horizontal="center")
    for index, rec in enumerate(records, 1):
        ws.append([
            index, rec.plate_no, rec.vehicle_type_label, rec.space_code or "",
            rec.entry_time, rec.exit_time or "",
            rec.duration_minutes if rec.duration_minutes is not None else "",
            round(rec.fee, 2), rec.status_label, "是" if rec.is_member else "否",
            rec.entry_operator, rec.exit_operator, rec.remark,
        ])
    widths = [6, 12, 10, 10, 20, 20, 14, 12, 8, 8, 12, 12, 18]
    for i, width in enumerate(widths, 1):
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = width
    ws.freeze_panes = "A2"
    wb.save(out)
    return out


def export_summary_report(db=None, path: Optional[Path | str] = None,
                          days: int = 7) -> Path:
    """导出含概览、日报表、车型分布的多工作表 Excel。"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    stats = StatsService(db)
    out = Path(path) if path else default_path("运营报表", "xlsx")
    wb = Workbook()
    head_fill = PatternFill("solid", fgColor="1F6FEB")
    head_font = Font(bold=True, color="FFFFFF")

    def write_header(ws, headers: Sequence[str]) -> None:
        ws.append(list(headers))
        for cell in ws[1]:
            cell.font = head_font
            cell.fill = head_fill
            cell.alignment = Alignment(horizontal="center")

    ws = wb.active
    ws.title = "运营概览"
    write_header(ws, ["指标", "数值"])
    summary = stats.summary()
    labels = {
        "space_total": "车位总数", "free": "空闲车位", "occupied": "已占用车位",
        "in_park": "当前在场车辆", "today_in": "今日入场车次", "today_out": "今日出场车次",
        "today_revenue": "今日收入(元)", "total_revenue": "累计收入(元)",
        "total_records": "累计停车记录", "avg_fee": "平均单车费用(元)",
        "avg_minutes": "平均停车时长(分钟)", "members": "会员数量",
        "blacklist": "黑名单车辆", "occupancy": "车位占用率(%)",
    }
    for key, label in labels.items():
        ws.append([label, summary.get(key, "")])
    ws.column_dimensions["A"].width = 24
    ws.column_dimensions["B"].width = 18

    ws2 = wb.create_sheet("每日收入")
    write_header(ws2, ["日期", "收入(元)", "出场车次"])
    for day, amount, count in stats.daily_revenue(days):
        ws2.append([day, amount, count])
    ws2.column_dimensions["A"].width = 14

    ws3 = wb.create_sheet("车型分布")
    write_header(ws3, ["车辆类型", "车次", "收入(元)"])
    revenue = stats.revenue_by_type()
    for name, count in stats.vehicle_type_distribution().items():
        ws3.append([name, count, revenue.get(name, 0.0)])
    ws3.column_dimensions["A"].width = 16

    ws4 = wb.create_sheet("热门车牌")
    write_header(ws4, ["车牌号", "停车次数", "累计费用(元)"])
    for plate, count, amount in stats.top_plates(20):
        ws4.append([plate, count, amount])
    ws4.column_dimensions["A"].width = 14

    wb.save(out)
    return out


def export_records(records: Sequence[ParkingRecord], path: Optional[Path | str] = None,
                   fmt: str = "xlsx") -> Path:
    if fmt.lower() == "csv":
        return export_records_csv(records, path)
    return export_records_excel(records, path)
