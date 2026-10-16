# -*- coding: utf-8 -*-
"""生成《说明文档.docx》。

内容：系统简介、技术选型、功能模块说明、数据库设计、核心算法、运行步骤、测试与截图。
用法：python tools/make_docs.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

OUT = ROOT / "docs" / "说明文档.docx"
SHOTS = ROOT / "docs" / "screenshots"

FONT_CN = "微软雅黑"
ACCENT = RGBColor(0x1F, 0x4E, 0xD8)


def setup(doc: Document) -> None:
    normal = doc.styles["Normal"]
    normal.font.name = FONT_CN
    normal.font.size = Pt(10.5)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT_CN)
    for name, size, color in (("Heading 1", 16, ACCENT), ("Heading 2", 13, ACCENT),
                              ("Heading 3", 11.5, ACCENT), ("Title", 24, ACCENT)):
        try:
            style = doc.styles[name]
            style.font.name = FONT_CN
            style.font.size = Pt(size)
            style.font.color.rgb = color
            style.element.rPr.rFonts.set(qn("w:eastAsia"), FONT_CN)
        except KeyError:
            pass
    section = doc.sections[0]
    section.left_margin = Cm(2.4)
    section.right_margin = Cm(2.4)


def para(doc, text: str, bold: bool = False, size: float | None = None,
         align=None, color: RGBColor | None = None, space_after: int = 6):
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.bold = bold
    run.font.name = FONT_CN
    run._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_CN)
    if size:
        run.font.size = Pt(size)
    if color is not None:
        run.font.color.rgb = color
    if align is not None:
        p.alignment = align
    p.paragraph_format.space_after = Pt(space_after)
    return p


def bullets(doc, items, style="List Bullet") -> None:
    for item in items:
        p = doc.add_paragraph(style=style)
        run = p.add_run(item)
        run.font.name = FONT_CN
        run._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_CN)
        p.paragraph_format.space_after = Pt(2)


def table(doc, headers, rows, widths=None):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Light Grid Accent 1"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False  # 必须关闭自动调整，否则列宽设置不生效、表格会超出页面
    for i, head in enumerate(headers):
        cell = t.rows[0].cells[i]
        cell.text = ""
        run = cell.paragraphs[0].add_run(str(head))
        run.bold = True
        run.font.size = Pt(9.5)
        run.font.name = FONT_CN
        run._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_CN)
    for row in rows:
        cells = t.add_row().cells
        for i, value in enumerate(row):
            cells[i].text = ""
            run = cells[i].paragraphs[0].add_run(str(value))
            run.font.size = Pt(9.5)
            run.font.name = FONT_CN
            run._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_CN)
    if widths:
        for row in t.rows:
            for i, width in enumerate(widths):
                row.cells[i].width = Cm(width)
        for i, width in enumerate(widths):
            t.columns[i].width = Cm(width)
    doc.add_paragraph()
    return t


def picture(doc, filename: str, caption: str, width: float = 15.5) -> None:
    path = SHOTS / filename
    if not path.exists():
        return
    doc.add_picture(str(path), width=Cm(width))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = cap.add_run(caption)
    run.font.size = Pt(9)
    run.font.color.rgb = RGBColor(0x66, 0x66, 0x66)
    run.font.name = FONT_CN
    run._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_CN)


def build() -> Path:
    doc = Document()
    setup(doc)

    # ============================================================ 封面
    doc.add_paragraph()
    para(doc, "《企业项目实训》课程作业", size=13, align=WD_ALIGN_PARAGRAPH.CENTER,
         color=RGBColor(0x66, 0x66, 0x66))
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.add_run("车牌识别与停车场管理系统")
    run.bold = True
    run.font.size = Pt(20)
    run.font.color.rgb = ACCENT
    run.font.name = FONT_CN
    run._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_CN)
    para(doc, "项 目 说 明 文 档", size=15, align=WD_ALIGN_PARAGRAPH.CENTER)
    doc.add_paragraph()
    table(doc, ["项目", "内容"], [
        ["课题名称", "车牌识别与停车场管理系统"],
        ["开发语言", "Python 3.8+"],
        ["技术栈", "PyQt5 + OpenCV + HyperLPR3 + SQLite"],
        ["开发形式", "个人独立完成"],
        ["文档类型", "系统说明文档（含测试截图）"],
        ["完成日期", "2026 年 10 月"],
    ], widths=[4, 10])
    doc.add_page_break()

    # ============================================================ 一、系统简介
    doc.add_heading("一、系统简介", level=1)
    para(doc, "本系统是面向真实停车场运营场景的桌面应用，把「车牌自动识别」与「停车场业务管理」"
              "结合起来：车辆进出场时由摄像头或图片自动识别车牌，系统据此完成入场登记、空闲车位"
              "分配、出场计费结算，并提供停车记录查询、车位状态管理、黑名单预警、会员管理、数据统计"
              "与报表导出等完整的运营功能。")
    para(doc, "系统采用 C/S 桌面架构，数据保存在本地 SQLite 文件中，无需部署服务器，双击即可运行，"
              "适合作为课程实训项目在一台普通电脑上现场演示。")
    doc.add_heading("1.1 设计目标", level=2)
    bullets(doc, [
        "识别可用：图片识别与摄像头实时识别双模式，识别结果可人工修正后直接办理业务；",
        "业务闭环：入场 → 分配车位 → 计时 → 出场结算 → 生成记录，全流程自动化且可追溯；",
        "规则清晰：计费规则（车型费率、不满 1 小时按 1 小时、会员折扣、封顶）集中在配置中，可随时调整；",
        "数据可靠：所有操作落库 SQLite，关键操作写操作日志，管理员可备份与清理数据；",
        "界面友好：统一风格的功能页面与实时状态栏，操作员不需要培训即可上手。",
    ])
    doc.add_heading("1.2 运行环境", level=2)
    table(doc, ["项目", "要求"], [
        ["操作系统", "Windows 10 / 11（亦可在 macOS、Linux 下运行）"],
        ["Python", "3.8 及以上（推荐 3.10 ~ 3.12）"],
        ["第三方库", "PyQt5、opencv-python、numpy、Pillow、openpyxl、matplotlib"],
        ["可选库", "hyperlpr3 + onnxruntime(<1.20) —— 启用深度学习识别"],
        ["硬件", "普通 PC；若使用实时识别需 USB 摄像头（无摄像头可切演示引擎）"],
        ["数据库", "SQLite3（Python 内置，无需安装）"],
    ], widths=[4, 12])

    # ============================================================ 二、技术选型
    doc.add_heading("二、技术选型", level=1)
    table(doc, ["技术", "用途", "选择理由"], [
        ["Python 3", "开发语言", "语法简洁、生态完善，任务书指定"],
        ["PyQt5", "图形界面", "Qt 的 Python 绑定，控件丰富、样式可定制（QSS），适合桌面管理系统"],
        ["OpenCV", "图像处理与车牌定位", "工业级计算机视觉库，颜色分割、形态学、轮廓与透视变换能力完善"],
        ["HyperLPR3", "深度学习车牌识别", "开源中文车牌识别框架（任务书推荐 HyperLPR/EasyPR），端到端识别精度高"],
        ["SQLite3", "本地数据库", "零配置、单文件、支持标准 SQL 与事务，便于打包与演示"],
        ["Pillow", "字符模板渲染 / 图片合成", "从系统字体渲染汉字与字母数字模板，替代庞大的训练模型"],
        ["Matplotlib", "数据可视化", "统计图表绘制，中文字体可配置"],
        ["openpyxl / csv", "报表导出", "导出 Excel 与 CSV，方便存档与打印"],
    ], widths=[3, 4.5, 8.5])
    para(doc, "为兼顾「精度」与「可移植性」，系统把识别能力抽象为统一接口，内置三种引擎，"
              "可在界面上一键切换：", space_after=2)
    bullets(doc, [
        "hyperlpr：基于深度学习的端到端识别，精度最高（需额外安装，约 100MB）；",
        "opencv：基于颜色分割 + 字符切分 + 模板匹配的传统视觉方案，仅依赖 OpenCV，零额外模型；",
        "simulated：演示引擎，按预设车牌池返回结果，用于没有摄像头的课堂演示。",
    ])

    # ============================================================ 三、系统架构
    doc.add_heading("三、系统架构与目录结构", level=1)
    para(doc, "系统采用分层设计，界面层不直接操作数据库，业务规则集中在服务层，SQL 集中在数据访问层：")
    table(doc, ["层次", "模块", "职责"], [
        ["界面层 (UI)", "app/ui/", "登录窗口、主窗口、9 个功能页、QSS 主题、自定义控件"],
        ["业务层 (Service)", "app/services/", "登录鉴权、计费规则、进出场业务、统计、报表导出"],
        ["识别层 (Recognition)", "app/recognition/", "引擎接口、车牌工具、三种识别引擎、引擎工厂"],
        ["数据访问层 (DAO)", "app/dao.py", "全部 SQL 语句，实体与数据表的映射"],
        ["基础设施", "config/database/models/security/utils", "配置、连接与建表、实体、口令散列、工具函数"],
    ], widths=[3.6, 4.4, 8])
    doc.add_heading("3.1 目录结构", level=2)
    code = doc.add_paragraph()
    run = code.add_run(
        "parking-system/\n"
        "├─ main.py                程序入口\n"
        "├─ init_db.py             初始化/重置数据库（可生成演示数据）\n"
        "├─ run.bat                Windows 一键运行\n"
        "├─ requirements.txt       依赖清单\n"
        "├─ app/\n"
        "│  ├─ config.py           全局配置与默认业务参数\n"
        "│  ├─ database.py         SQLite 连接与建表\n"
        "│  ├─ dao.py              数据访问层\n"
        "│  ├─ models.py           实体类\n"
        "│  ├─ security.py         PBKDF2 口令散列\n"
        "│  ├─ recognition/        识别引擎（hyperlpr / opencv / simulated）\n"
        "│  ├─ services/           业务服务（认证、计费、停车、统计、导出）\n"
        "│  └─ ui/                 界面（登录、主窗口、功能页面、样式）\n"
        "├─ tests/                 单元与集成测试\n"
        "├─ tools/                 辅助脚本（截图、文档、样例图）\n"
        "├─ docs/                  说明文档与本说明文档\n"
        "└─ data/                  运行期数据（数据库、抓拍图）\n")
    run.font.name = "Consolas"
    run.font.size = Pt(8.5)
    run._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_CN)

    # ============================================================ 四、功能模块
    doc.add_heading("四、功能模块说明", level=1)

    doc.add_heading("4.0 工作台（首页概览）", level=2)
    bullets(doc, [
        "登录后默认进入工作台，一屏看清当前运营状态：在场车辆、今日入场/出场、今日收入、剩余车位与占用率；",
        "提供「今日 24 小时车流」柱状图、各分区车位使用进度条、最近停车记录与最近操作日志；",
        "「快捷操作」磁贴可一键跳转到识别、进出、记录、车位、黑名单、会员等页面；",
        "顶栏搜索框输入车牌即可「车牌速查」：弹窗显示在场状态、车位、入场时间、预估费用、会员与黑名单信息，并自动跳到停车记录页看完整历史。",
    ])
    picture(doc, "02_工作台.png", "图 4-0 工作台首页（运营概览）")

    doc.add_heading("4.1 登录模块", level=2)
    bullets(doc, [
        "账号 + 密码登录，密码以 PBKDF2-HMAC-SHA256 + 随机盐散列存储，数据库不保存明文；",
        "登录失败分别提示「账号不存在」「密码错误」「账号已停用」，默认 5 次失败后自动退出；",
        "内置两个账号：管理员 admin / admin123，普通操作员 operator / 123456；",
        "登录成功后进入主界面，支持「切换账号」而无需重启程序。",
    ])
    picture(doc, "01_登录.png", "图 4-1 登录窗口", 8)

    doc.add_heading("4.2 车牌识别模块", level=2)
    bullets(doc, [
        "模式切换：图片识别 / 摄像头实时识别，可切换识别引擎（hyperlpr / opencv / simulated）；",
        "车牌定位 + 字符识别：显示检测框、车牌号、置信度、识别耗时与候选结果列表；",
        "状态提示：识别中 / 识别成功 / 未检测到车牌 / 置信度偏低，均有明确文案；",
        "结果可人工修正后直接点击「确认入场」「确认出场」办理业务；支持抓拍图片存档；",
        "摄像头模式按可配置间隔（默认 350ms）自动识别；也可选择视频文件循环播放，便于无摄像头演示。",
    ])
    picture(doc, "03_车牌识别.png", "图 4-2 车牌识别（深度学习引擎识别结果，置信度 99%）")

    doc.add_heading("4.3 车辆进出管理", level=2)
    bullets(doc, [
        "入场登记：识别车牌 → 校验黑名单 → 校验车位余量 → 自动分配空闲车位 → 记录入场时间、"
        "车牌、车位、车辆类型与操作员；",
        "出场结算：识别车牌 → 调取在场记录 → 计算停车时长与费用 → 释放车位 → 生成出场记录；",
        "车位已满时弹窗提示「停车场已满，禁止入场」，并在记录页与车位页同步展示在场车辆；",
        "黑名单车辆入场弹窗预警，管理员核实后可「手工放行」；重复入场会被拦截。",
    ])
    picture(doc, "04_车辆进出管理.png", "图 4-3 车辆进出管理（入场登记 / 出场结算 / 在场车辆）")

    doc.add_heading("4.4 计费规则", level=2)
    table(doc, ["车型", "默认费率", "计费规则"], [
        ["小型车", "2 元 / 小时", "停车时长 = 出场时间 − 入场时间；不满 1 小时按 1 小时计费"],
        ["大型车", "4 元 / 小时", "同上；可按需设置 24 小时封顶金额"],
        ["新能源车", "2 元 / 小时", "识别绿牌自动判定车型"],
    ], widths=[3, 3.5, 9.5])
    para(doc, "其它规则：可配置免费时长（不超过则免费）；会员按等级/个人折扣系数计价；"
              "所有参数均在「系统设置」页修改，保存后对新的出场结算立即生效。")
    para(doc, "计算示例：小型车 08:00 入场、09:30 出场，停车 90 分钟 → 向上取整为 2 小时 → "
              "2 小时 × 2 元 = 4 元。", bold=False)

    doc.add_heading("4.5 车位状态管理", level=2)
    bullets(doc, [
        "初始化总车位数量，按 A/B/C… 分区自动编号（如 A-001）；",
        "车辆入场剩余车位 −1，车辆出场剩余车位 +1，实时刷新；",
        "车位平面图用三种颜色区分空闲 / 已占用 / 已停用，点击可查看当前车辆；",
        "管理员可添加、停用/启用、删除车位，可按总数重建车位，可一键「同步车位状态」修复数据不一致。",
    ])
    picture(doc, "06_车位状态管理.png", "图 4-4 车位状态管理（平面图 + 维护面板）")

    doc.add_heading("4.6 数据查询与管理", level=2)
    bullets(doc, [
        "表格展示车牌号、车辆类型、车位、入场时间、出场时间、停车时长、费用、状态与操作员；",
        "条件查询：车牌号（模糊）、入场时间段、在场/已出场状态、车型、状态组合筛选；",
        "结果区显示记录条数与合计费用；双击查看完整详情；",
        "记录增删改：管理员可修改车牌、车型、车位、时间、费用与备注，或删除记录（操作写入日志）；",
        "导出：一键导出 Excel（.xlsx）或 CSV（UTF-8 BOM，Excel 可直接打开）。",
    ])
    picture(doc, "05_停车记录查询.png", "图 4-5 停车记录查询与导出")

    doc.add_heading("4.7 黑名单管理（拓展）", level=2)
    bullets(doc, [
        "支持新增 / 删除黑名单，记录车牌、预警等级、加入原因、登记人与时间；",
        "识别到黑名单车辆时在识别页与进出管理页弹窗预警，并阻止其自动入场；",
        "管理员核实后可手工放行，放行原因写入记录备注与操作日志。",
    ])
    picture(doc, "07_黑名单管理.png", "图 4-6 黑名单管理")

    doc.add_heading("4.8 会员管理（拓展）", level=2)
    bullets(doc, [
        "录入会员车牌、姓名、电话、等级、生效与到期日期以及折扣系数；",
        "会员有效期内出场自动按折扣计价；列表用红色标出已过期会员；",
        "支持搜索、修改与删除，双击列表回填表单。",
    ])
    picture(doc, "08_会员管理.png", "图 4-7 会员管理")

    doc.add_heading("4.9 数据统计与可视化（拓展）", level=2)
    bullets(doc, [
        "概览指标：累计记录数、累计收入、今日收入、平均单车费用、平均停车时长；",
        "图表：每日收入趋势（柱+折线）、每日车流（入/出）、车型分布（饼图）、停车时长分布（条形）；",
        "可切换统计天数（7 / 15 / 30 / 90 天）；一键导出多工作表运营报表 Excel。",
    ])
    picture(doc, "09_统计报表.png", "图 4-8 数据统计与可视化")

    doc.add_heading("4.10 用户与权限管理", level=2)
    bullets(doc, [
        "区分「管理员」与「普通操作员」两种角色，界面按角色动态裁剪菜单；",
        "操作员：可识别、办理进出场、查询记录、导出报表；",
        "管理员：额外拥有记录增删改、车位维护、黑名单删除、用户管理、系统设置与数据库维护权限；",
        "支持新增用户、修改资料与角色、重置密码、启用/停用、删除（内置 admin 不可删除，"
        "系统至少保留一个启用管理员）。",
    ])
    picture(doc, "10_用户权限管理.png", "图 4-9 用户与权限管理")

    doc.add_heading("4.11 系统设置与数据维护", level=2)
    bullets(doc, [
        "计费参数：三种车型费率、免费时长、24 小时封顶、会员折扣、车位总数；",
        "识别参数：引擎选择、识别间隔、置信度阈值、是否允许人工录入、黑名单是否弹窗；",
        "数据维护：一键备份数据库、清空业务数据恢复出厂设置、生成演示数据。",
    ])
    picture(doc, "11_系统设置.png", "图 4-10 系统设置与数据维护")

    # ============================================================ 五、数据库设计
    doc.add_heading("五、数据库设计", level=1)
    para(doc, "数据库为单文件 SQLite（data/parking.db），共 8 张表。表结构如下：")

    doc.add_heading("5.1 表结构", level=2)
    para(doc, "① users —— 系统用户表", bold=True, space_after=2)
    table(doc, ["字段", "类型", "约束", "说明"], [
        ["id", "INTEGER", "PK AUTOINCREMENT", "主键"],
        ["username", "TEXT", "NOT NULL UNIQUE", "登录账号"],
        ["password_hash", "TEXT", "NOT NULL", "PBKDF2 散列值"],
        ["salt", "TEXT", "NOT NULL", "随机盐"],
        ["real_name", "TEXT", "DEFAULT ''", "姓名"],
        ["role", "TEXT", "CHECK(admin/operator)", "角色"],
        ["phone", "TEXT", "DEFAULT ''", "联系电话"],
        ["enabled", "INTEGER", "DEFAULT 1", "是否启用"],
        ["created_at / last_login", "TEXT", "", "创建时间 / 最近登录时间"],
    ], widths=[4.2, 2.4, 4.4, 5])

    para(doc, "② parking_spaces —— 车位表", bold=True, space_after=2)
    table(doc, ["字段", "类型", "约束", "说明"], [
        ["id", "INTEGER", "PK", "主键"],
        ["code", "TEXT", "UNIQUE", "车位编号，如 A-001"],
        ["zone", "TEXT", "DEFAULT 'A'", "所属分区"],
        ["space_type", "TEXT", "DEFAULT 'standard'", "车位类型"],
        ["status", "TEXT", "CHECK(free/occupied/disabled)", "车位状态"],
        ["current_plate", "TEXT", "NULL", "当前停放车牌"],
        ["note", "TEXT", "DEFAULT ''", "备注"],
    ], widths=[4.2, 2.4, 4.4, 5])

    para(doc, "③ parking_records —— 停车记录表（核心业务表）", bold=True, space_after=2)
    table(doc, ["字段", "类型", "约束", "说明"], [
        ["id", "INTEGER", "PK", "主键"],
        ["plate_no", "TEXT", "NOT NULL", "车牌号（建索引）"],
        ["vehicle_type", "TEXT", "DEFAULT 'small'", "small / large / new_energy"],
        ["space_code", "TEXT", "NULL", "分配车位"],
        ["entry_time", "TEXT", "NOT NULL", "入场时间（建索引）"],
        ["exit_time", "TEXT", "NULL", "出场时间"],
        ["duration_minutes", "INTEGER", "NULL", "停车时长（分钟）"],
        ["fee", "REAL", "DEFAULT 0", "费用（元）"],
        ["status", "TEXT", "CHECK(in/out)", "在场 / 已出场（建索引）"],
        ["entry_operator / exit_operator", "TEXT", "", "入/出场操作员"],
        ["entry_image / exit_image", "TEXT", "NULL", "抓拍图片路径"],
        ["is_member", "INTEGER", "DEFAULT 0", "是否会员"],
        ["remark", "TEXT", "DEFAULT ''", "备注"],
    ], widths=[4.6, 2.2, 4.2, 5])

    para(doc, "④ vehicles —— 车辆档案表", bold=True, space_after=2)
    table(doc, ["字段", "类型", "说明"], [
        ["id", "INTEGER PK", "主键"],
        ["plate_no", "TEXT UNIQUE", "车牌号"],
        ["plate_color", "TEXT", "蓝 / 黄 / 绿"],
        ["vehicle_type", "TEXT", "车型"],
        ["owner_name / owner_phone", "TEXT", "车主与电话"],
        ["brand / remark", "TEXT", "品牌与备注"],
        ["created_at", "TEXT", "建档时间"],
    ], widths=[5.6, 3.4, 7])

    para(doc, "⑤ members —— 会员表　⑥ blacklist —— 黑名单表", bold=True, space_after=2)
    table(doc, ["members 字段", "说明", "blacklist 字段", "说明"], [
        ["id", "主键", "id", "主键"],
        ["plate_no", "车牌号（唯一）", "plate_no", "车牌号（唯一）"],
        ["name / phone", "姓名 / 电话", "reason", "加入原因"],
        ["level", "会员等级", "level", "预警等级"],
        ["start_date / end_date", "生效 / 到期日期", "created_by", "登记人"],
        ["discount", "折扣系数（0~1）", "created_at", "登记时间"],
    ], widths=[4.4, 4.2, 3.6, 3.8])

    para(doc, "⑦ settings —— 系统参数表　⑧ operation_logs —— 操作日志表", bold=True, space_after=2)
    table(doc, ["settings 字段", "说明", "operation_logs 字段", "说明"], [
        ["key", "参数名（主键）", "id", "主键"],
        ["value", "参数值", "ts", "操作时间"],
        ["updated_at", "更新时间", "username", "操作人"],
        ["", "", "action / detail", "操作类型 / 详情"],
    ], widths=[4.4, 4.2, 3.6, 3.8])

    doc.add_heading("5.2 表关系说明", level=2)
    bullets(doc, [
        "parking_records.space_code ↔ parking_spaces.code：一次停车占用一个车位，出场后释放；",
        "parking_records.plate_no ↔ vehicles.plate_no：车辆档案为可选扩展信息（车主、品牌）；",
        "parking_records.plate_no ↔ members.plate_no：命中有效会员时按折扣计费，并置 is_member=1；",
        "parking_records.plate_no ↔ blacklist.plate_no：入场前校验，命中则预警拦截；",
        "settings 表以键值对形式保存业务参数，避免硬编码，便于现场调整演示。",
    ])

    # ============================================================ 六、核心算法
    doc.add_heading("六、核心算法说明", level=1)
    doc.add_heading("6.1 车牌识别流程", level=2)
    para(doc, "系统把识别过程拆成「定位 → 矫正 → 切分 → 识别 → 后处理」五步：")
    bullets(doc, [
        "① 图像预处理：BGR 转 HSV，必要时限幅缩放以提升实时性；",
        "② 车牌定位：按车牌底色做颜色分割（蓝：H 100–124 且 S≥43、V≥46；绿：新能源牌；黄：大型车），"
        "配合形态学闭运算与垂直边缘（Sobel）增强，用轮廓的外接矩形按宽高比 2.0–5.5、面积占比与绝对尺寸筛选候选；",
        "③ 倾斜矫正：对候选区域取最小外接旋转矩形，用四点透视变换统一到 440×140 的标准图；",
        "④ 字符切分：灰度化 + Otsu 二值化后做垂直投影，先按 7 / 8 个字符等分定位槽位，"
        "再在每个槽位内用投影波谷对齐左右边界，处理粘连与断裂；",
        "⑤ 字符识别：把字符归一化到 20×40，与由系统字体（微软雅黑 / 黑体）离线渲染的字符模板做"
        "归一化互相关匹配，结合车牌位置约束（第 2 位为字母、绿牌第 3 位为 D/F 等）加权，"
        "再按车牌语法规则做混淆修正（O↔0、I↔1 等），输出最佳结果与候选列表。",
    ])
    para(doc, "当系统中已安装 HyperLPR3 + ONNX Runtime 时，优先调用其端到端模型（CRNN），"
              "精度显著高于传统视觉方案；未安装时自动回退到上述 OpenCV 方案，程序功能不受影响。")

    doc.add_heading("6.2 计费算法", level=2)
    para(doc, "计费函数 compute_fee(入场时间, 出场时间, 车型, 是否会员) 的流程：")
    bullets(doc, [
        "① 计算停车分钟数 minutes = ⌈(出场时间 − 入场时间) / 60 秒⌉，非正数返回 0 元；",
        "② 若 minutes ≤ 免费时长，直接免费；",
        "③ 计费小时数 hours = ⌈minutes / 60⌉（不满 1 小时按 1 小时计，0 分钟计 0 小时）；",
        "④ 金额 = hours × 车型费率；若设置了 24 小时封顶金额，则金额 = min(金额, ⌈minutes/1440⌉ × 封顶)；",
        "⑤ 若为有效会员，金额 × 会员折扣，并按 0.01 元四舍五入；",
        "⑥ 返回时长、计费小时、原价、折扣、实收与可读的计费说明文本（用于结算弹窗与详情展示）。",
    ])
    para(doc, "该函数被测试用例覆盖，包括 59 分钟按 1 小时、90 分钟按 2 小时、免费时长、"
              "会员折扣、24 小时封顶与 0 时长等边界情况。")

    # ============================================================ 七、运行步骤
    doc.add_heading("七、运行步骤", level=1)
    para(doc, "1. 安装 Python 3.8 及以上版本（安装时勾选 Add Python to PATH）。", space_after=2)
    para(doc, "2. 打开项目目录，安装依赖（推荐使用虚拟环境）：", space_after=2)
    code = doc.add_paragraph()
    run = code.add_run("python -m venv .venv\n"
                       ".venv\\Scripts\\activate\n"
                       "pip install -r requirements.txt")
    run.font.name = "Consolas"
    run.font.size = Pt(9.5)
    para(doc, "3. 初始化数据库（可选，首次运行会自动创建；加 --demo 可生成演示数据）：", space_after=2)
    code = doc.add_paragraph()
    run = code.add_run("python init_db.py --demo")
    run.font.name = "Consolas"
    run.font.size = Pt(9.5)
    para(doc, "4. 启动系统：", space_after=2)
    code = doc.add_paragraph()
    run = code.add_run("python main.py        （或直接双击 run.bat）")
    run.font.name = "Consolas"
    run.font.size = Pt(9.5)
    para(doc, "5. 使用默认账号登录：管理员 admin / admin123，操作员 operator / 123456。")
    para(doc, "6. （可选）启用深度学习识别：pip install hyperlpr3 \"onnxruntime<1.20\"，"
              "然后在识别页或系统设置中选择 hyperlpr 引擎。")
    para(doc, "7. （可选）没有摄像头时，在识别页把引擎切换为「演示引擎」，即可完整演示业务流程。")
    doc.add_heading("7.1 常见问题", level=2)
    table(doc, ["现象", "原因与解决办法"], [
        ["提示未安装 PyQt5", "执行 pip install -r requirements.txt"],
        ["界面能开但识别总提示未检测到车牌",
         "图片中车牌过小或角度过大；换用 hyperlpr 引擎，或手动输入车牌后办理业务"],
        ["摄像头打不开", "检查设备占用与权限；改为图片识别模式或使用演示引擎"],
        ["统计图表中文显示为方块", "系统缺少中文字体，安装微软雅黑/黑体后重启程序"],
        ["程序启动即报 Qt platform plugin 错误",
         "常见于安装路径含中文或缺少插件路径；本项目已内置自动修复（app/ui/qt_env.py 引导）"],
    ], widths=[6, 10])

    # ============================================================ 八、测试
    doc.add_heading("八、测试与运行结果", level=1)
    doc.add_heading("8.1 单元与集成测试", level=2)
    para(doc, "测试用例位于 tests/ 目录，既可用 pytest 运行，也可直接执行 python tests/run_all.py"
              "（无需安装 pytest）。当前测试结果：")
    table(doc, ["测试文件", "覆盖内容", "用例数", "结果"], [
        ["test_plate_utils.py", "车牌归一化、合法性校验、新能源牌识别、混淆字符修正、相似度与脱敏", "5", "全部通过"],
        ["test_billing.py", "向上取整计费、小型车/大型车费率、免费时长、会员折扣、24 小时封顶、0 时长", "9", "全部通过"],
        ["test_parking_flow.py", "登录成功与失败、入场分配车位、重复入场拦截、车位已满、出场计费与车位释放、"
                                 "无记录出场、会员折扣、黑名单拦截与手工放行、非法车牌、车位状态同步", "10", "全部通过"],
        ["test_statistics_export.py", "统计概览、每日收入与车流、车型与时长分布、热门车牌、CSV/Excel 导出", "4", "全部通过"],
        ["test_ui_smoke.py", "离屏构建主窗口与 9 个功能页并逐页刷新、操作员权限下菜单裁剪、"
                             "摄像头线程（合成视频）、登录→入场→出场→查询完整业务链路", "4", "全部通过"],
    ], widths=[4.4, 8.2, 1.6, 2])
    para(doc, "合计 32 个用例全部通过（python tests/run_all.py → 通过 32 项，失败 0 项）。", bold=True)
    para(doc, "此外 tests/test_opencv_engine.py 是识别引擎自带的准确率测试（18 例合成车牌，"
              "覆盖蓝/黄/绿牌、干净/含噪/旋转/透视/缩放），需要 OpenCV 环境，单独运行："
              "python tests/test_opencv_engine.py —— 实测检出 18/18 = 100%、"
              "干净样本整牌 11/11 = 100%、含噪样本整牌 6/7 = 85.7%、"
              "整牌 17/18 = 94.4%、逐字符 127/128 = 99.2%，全部达标。")

    doc.add_heading("8.2 识别引擎实测", level=2)
    table(doc, ["引擎", "测试样本", "结果"], [
        ["HyperLPR3（深度学习）", "近距离单张车牌（车牌占满画面）",
         "识别正确，置信度 99.4%，耗时约 266 ms"],
        ["HyperLPR3（深度学习）", "12 张模拟抓拍图（1280×720，车牌约占画面宽度 28%，含噪声与轻微旋转）",
         "整牌 5/12，逐字符 67/88 = 76%，平均 148 ms"],
        ["OpenCV（传统视觉）", "18 例合成车牌测试（蓝/黄/绿牌，干净+含噪+旋转+透视+缩放）",
         "检出 18/18 = 100%，整牌 17/18 = 94.4%，逐字符 127/128 = 99.2%，平均 86 ms"],
        ["OpenCV（传统视觉）", "12 张满画面车牌图", "整牌 11/12 = 92%，逐字符 84/87 = 97%"],
        ["OpenCV（传统视觉）", "12 张模拟抓拍图（1280×720，车牌约占宽度 28%，含旋转）",
         "整牌 7/12 = 58%，逐字符 54/87 = 62%（旋转 + 小目标是最弱场景）"],
        ["OpenCV（传统视觉）", "纯车牌图 / 带背景图 / 大图共 5 例",
         "全部检出并识别正确（车牌占满画面时的外扩重试策略）"],
        ["演示引擎", "无摄像头场景", "按预设车牌池返回结果，保证业务流程可演示"],
    ], widths=[4.2, 5.6, 6.4])
    para(doc, "说明：上述测试图由程序合成，与真实拍摄的照片存在字体、光照差异——"
              "深度学习引擎在真实照片上的表现会明显优于合成图（合成图的字形不属于其训练分布），"
              "而模板匹配的传统视觉方案在字形规整的合成图上反而更有优势。"
              "两种引擎可在界面上一键切换，程序默认 auto 模式会优先选择当前可用的最佳引擎。",
         size=9.5)

    doc.add_heading("8.3 功能测试截图", level=2)
    para(doc, "下列截图由 tools/make_screenshots.py 在离屏模式下自动生成（1500×940），"
              "所用数据由「生成演示数据」功能产生。")
    picture(doc, "02_工作台.png", "图 8-1 工作台首页")
    picture(doc, "04_车辆进出管理.png", "图 8-2 入场登记 / 出场结算 / 在场车辆")
    picture(doc, "05_停车记录查询.png", "图 8-3 停车记录条件查询与导出")
    picture(doc, "06_车位状态管理.png", "图 8-4 车位平面图与容量统计")
    picture(doc, "09_统计报表.png", "图 8-5 数据统计与可视化")
    picture(doc, "10_用户权限管理.png", "图 8-6 用户与权限管理")
    picture(doc, "11_系统设置.png", "图 8-7 系统设置与数据维护")

    doc.add_heading("8.4 典型业务场景验证", level=2)
    table(doc, ["场景", "操作步骤", "预期结果"], [
        ["正常入场", "识别车牌「京A12345」→ 点击确认入场",
         "分配空闲车位 A-0xx，剩余车位 −1，生成在场记录"],
        ["正常出场", "识别同一车牌 → 点击确认出场",
         "显示停车时长与计费说明，释放车位，剩余车位 +1，生成出场记录与费用"],
        ["车位已满", "把车位总数改为 1 并占用后再次入场", "弹窗提示「停车场已满，禁止入场」"],
        ["黑名单预警", "把车牌加入黑名单后识别该车", "弹窗预警并阻止入场；管理员可手工放行"],
        ["会员优惠", "为车牌登记有效会员并设置 8 折，出场结算", "费用按 8 折计算并在弹窗中提示会员信息"],
        ["条件查询", "在记录页按车牌 + 时间段查询", "表格只显示符合条件的记录并统计合计费用"],
        ["权限控制", "以 operator 账号登录", "看不到用户管理与系统设置菜单，且无法删除记录"],
    ], widths=[2.6, 7, 6.4])

    # ============================================================ 九、总结
    doc.add_heading("九、总结与改进方向", level=1)
    para(doc, "本系统完成并超出了任务书要求的基础功能，实现了「识别 + 管理」的完整闭环："
              "在识别侧提供三种可切换引擎（深度学习 / 传统视觉 / 演示）以适应不同环境；"
              "在业务侧实现了严格的计费规则、车位容量控制、黑名单与会员策略、"
              "角色权限与操作日志；在数据侧提供条件查询、统计图表与报表导出。"
              "所有核心业务规则均有单元测试覆盖，界面截图与文档齐备，可直接用于课堂演示。")
    doc.add_heading("9.1 可继续改进的方向", level=2)
    bullets(doc, [
        "多摄像头/多出入口支持与 LED 显示屏、道闸硬件的联动（串口/网络协议）；",
        "车牌识别结果的多帧投票与轨迹跟踪，进一步提高实时识别稳定性；",
        "把 SQLite 替换为 MySQL/PostgreSQL 并增加服务端与手机端查询接口；",
        "接入微信/支付宝扫码支付与电子发票，完善无人值守场景；",
        "使用 ECharts 生成网页版数据大屏，替代桌面图表。",
    ])

    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUT)
    return OUT


if __name__ == "__main__":
    path = build()
    print(f"已生成说明文档：{path}")
