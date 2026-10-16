# 车牌识别与停车场管理系统

> 《企业项目实训》课程作业 —— 智能车牌识别 + 停车场综合管理系统
> 技术栈：Python 3 + PyQt5 + OpenCV + SQLite

## 一、功能一览

| 模块 | 说明 |
| --- | --- |
| 工作台首页 | 一屏概览：在场车辆、今日进出场、今日收入、车位占用率、今日 24 小时车流图、最近记录与操作日志，附快捷入口磁贴与顶栏车牌速查 |
| 登录模块 | 账号密码校验，区分**管理员 / 普通操作员**，失败给出提示，连续失败 5 次自动退出 |
| 车牌识别 | 图片识别 / 摄像头实时识别双模式；车牌定位 + 字符识别；识别状态提示（识别中 / 识别成功 / 未检测到车牌）；候选车牌与置信度展示 |
| 车辆进出 | 入场自动分配空闲车位并记录时间；出场自动调取入场数据、计算时长与费用并生成出场记录 |
| 计费规则 | 小型车 2 元/小时、大型车 4 元/小时、新能源车 2 元/小时；**不满 1 小时按 1 小时计费**；会员折扣、免费时长、24 小时封顶可在系统设置中调整 |
| 车位管理 | 车位平面图（空闲/占用/停用三色）、分区筛选、初始化与重建车位、容量校验（已满弹窗提示） |
| 数据查询 | 按车牌号、时间段、状态、车型组合查询；表格展示车牌、入场时间、出场时间、车位、费用；管理员可增删改 |
| 黑名单 | 新增/删除黑名单，识别到黑名单车辆弹窗预警并禁止入场，管理员可手工放行 |
| 会员管理 | 会员车牌录入、有效期管理、按等级折扣计费、过期提醒 |
| 统计与报表 | 收入趋势、车流分布、车型占比、时长分布（Matplotlib 图表）；导出 Excel / CSV 运营报表 |
| 系统设置 | 计费参数、识别参数、数据库备份、清空数据、生成演示数据 |

## 二、目录结构

```
车牌识别/
├─ main.py                  程序入口
├─ init_db.py               初始化 / 重置数据库（可生成演示数据）
├─ run.bat                  Windows 一键运行
├─ requirements.txt         依赖清单
├─ app/
│  ├─ config.py             全局配置与默认业务参数
│  ├─ database.py           SQLite 连接与建表
│  ├─ dao.py                数据访问层（全部 SQL）
│  ├─ models.py             实体类
│  ├─ security.py           口令散列（PBKDF2）
│  ├─ utils.py              时间与格式化工具
│  ├─ demo_data.py          演示数据生成
│  ├─ recognition/          车牌识别引擎
│  │  ├─ base.py            引擎接口与识别结果结构
│  │  ├─ plate_utils.py     车牌归一化 / 校验 / 混淆修正
│  │  ├─ hyperlpr_engine.py HyperLPR3 深度学习引擎（可选）
│  │  ├─ opencv_engine.py   OpenCV 传统视觉引擎
│  │  ├─ simulated_engine.py 演示引擎
│  │  └─ factory.py         引擎工厂（auto 自动选择）
│  ├─ services/             业务层：auth / billing / parking / statistics / export
│  └─ ui/                   界面层：登录、主窗口、九个功能页、QSS 主题
├─ tests/                   单元测试（不依赖 pytest 也可运行）
├─ tools/                   辅助脚本（截图、样例图）
├─ docs/                    说明文档
└─ data/                    运行期数据（数据库、抓拍图）
```

## 三、运行步骤

1. 安装 Python 3.8+（安装时勾选 *Add Python to PATH*）；
2. 在本目录执行：
   ```bash
   pip install -r requirements.txt
   ```
3. 初始化数据库（可选，首次运行自动创建）：
   ```bash
   python init_db.py --demo      # 带演示数据，便于查看统计图表
   ```
4. 启动程序：
   ```bash
   python main.py
   ```
   或双击 `run.bat`。

**默认账号**：管理员 `admin / admin123`，操作员 `operator / 123456`。

### 可选：启用深度学习识别（HyperLPR3）

```bash
pip install hyperlpr3 "onnxruntime<1.20"
```

安装后在「系统设置 → 识别引擎」选择 `hyperlpr` 或在识别页切换引擎；
未安装时程序会自动回退到 OpenCV 传统视觉引擎，功能不受影响。

> ⚠️ **必须使用 onnxruntime < 1.20**。实测 onnxruntime 1.31 在 PyQt5 进程内创建
> 推理会话时会直接崩溃（0xC0000005），1.19.2 正常。程序检测到过高版本会主动禁用该引擎
> 并在提示中给出修复命令，不会崩溃。

### 没有摄像头怎么办？

在识别页把「识别引擎」切换为 **演示引擎**，程序会按预设车牌池返回识别结果，
可以完整演示入场、出场、黑名单、计费与统计功能。

## 四、运行测试

```bash
python tests/run_all.py          # 无需 pytest
# 或者
pytest tests -q
```

测试覆盖：车牌归一化与校验、计费规则（不满 1 小时按 1 小时）、
入场/出场/满位/黑名单/会员折扣等业务流程、统计与报表导出。

## 五、数据库设计

| 表名 | 说明 | 关键字段 |
| --- | --- | --- |
| users | 系统用户 | username、password_hash、salt、role(admin/operator)、enabled |
| parking_spaces | 车位 | code、zone、status(free/occupied/disabled)、current_plate |
| vehicles | 车辆档案 | plate_no、vehicle_type、owner_name、owner_phone |
| parking_records | 停车记录 | plate_no、space_code、entry_time、exit_time、duration_minutes、fee、status |
| members | 会员 | plate_no、start_date、end_date、discount |
| blacklist | 黑名单 | plate_no、reason、level |
| settings | 系统参数 | key、value |
| operation_logs | 操作日志 | ts、username、action、detail |

## 六、辅助脚本

| 脚本 | 用途 |
| --- | --- |
| `python init_db.py --demo` | 初始化数据库并生成演示数据（便于查看统计图表） |
| `python tools/make_screenshots.py` | 离屏渲染自动生成 docs/screenshots 下的界面截图 |
| `python tools/make_docs.py` | 生成 docs/说明文档.docx（系统简介、技术选型、数据库设计、测试截图等） |
| `python tools/gen_assets.py` | 生成应用图标 app/resources/logo.png / logo.ico |
| `python tools/gen_plate_samples.py` | 生成合成车牌样例图到 app/resources/samples/，便于测试图片识别 |
| `python tools/demo_walkthrough.py` | 命令行演示：识别样例图 + 完整进出场计费 + 运营统计，不用开界面即可看效果 |
| `python tools/benchmark_engines.py --realistic` | 各识别引擎准确率对比测试 |

也可以在程序内使用「系统设置 → 数据维护 → 生成演示数据」一键造数据。

## 七、说明文档

完整的项目说明文档见 [docs/说明文档.docx](docs/说明文档.docx)，
包含系统简介、技术选型、功能模块说明、数据库设计、核心算法、运行步骤与测试截图。

## 八、界面预览

![登录](docs/screenshots/01_登录.png)
![工作台](docs/screenshots/02_工作台.png)
![车牌识别](docs/screenshots/03_车牌识别.png)
![车辆进出](docs/screenshots/04_车辆进出管理.png)
![停车记录](docs/screenshots/05_停车记录查询.png)
![统计报表](docs/screenshots/09_统计报表.png)
![车位管理](docs/screenshots/06_车位状态管理.png)

（截图由 `tools/make_screenshots.py` 自动生成）
