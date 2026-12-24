---
name: plugin-personal
description: "个人科研插件：从原始表格按行/列选取数值，解析数值与不确定度，把单位规范为统一写法，记录逐格出处（文件、数据行、列字母、表头、文件哈希与物理行号），生成可回查的比较表与出处报告；支持独立回读原表逐条核对、按条目输出“回原表”回查卡片，以及核对论文初稿中 [@条目] 引用与数值/单位/不确定度是否一致。纯 Python 标准库、离线、确定性。"
keywords: [plugin-personal, provenance, unit-normalization, value-ledger, source-table, citation-check, verify, offline, deterministic]
---

# plugin-personal

把自己的科研表格里“要用到的数值”变成一张**可回原表核对**的比较表：每个数值都带规范单位、原表写法、不确定度与逐格出处；写作或审稿时一条命令回到原表那一行；原表被改动或稿件数字写错时能被明确报出来。

全程纯 Python 标准库、离线、确定性（同一输入重复运行字节一致），无时间戳、无随机数。

## 何时使用

- 写综述/比较表/论文初稿时反复从原表抄数值，想要“单位统一、出处随行、写作时直接回查原处”。
- 审稿或自查稿件时，需要把正文里引用的每个数值定位回原始数据表的单元格。
- 原表有多个来源、多种单位写法（如 `mAh g-1` 与 `mA h g^-1`、单位写在表头括号里、JSON 表无物理行号），需要统一口径并保留原始拼写。
- 需要复核“我引用的数值和原表现在是否仍然一致”。

## 快速开始

```sh
S=/skills/weekly-skill
# 1) 用随包样例一键跑通：把样例复制到 DIR/input 并输出到 DIR/output
python3 -B "$S/scripts/plugin_personal.py" demo --out /tmp/pp-demo
# 2) 对自己的材料运行
python3 -B "$S/scripts/plugin_personal.py" run --case /input/case.json --out /app/output
# 3) 独立回读原表核对每个条目（默认按 ledger 所在目录及其上级找源表，也可显式给 --source-dir）
python3 -B "$S/scripts/plugin_personal.py" verify --ledger /app/output/ledger.json --source-dir /input
# 4) 写作/审稿时回到原表某一格
python3 -B "$S/scripts/plugin_personal.py" lookup --ledger /app/output/ledger.json --id E01 --source-dir /input
# 5) 用条目表核对稿件里的 [@条目] 引用
python3 -B "$S/scripts/plugin_personal.py" checktext --ledger /app/output/ledger.json --draft /input/draft.md
python3 -B "$S/scripts/plugin_personal.py" version
```

不带子命令且 `/input/case.json` 存在时，默认执行 `run --case /input/case.json --out /app/output`。脚本可从任意 cwd 调用（示例中的 `$S` 即插件安装目录；在仓库布局里是 `skills/plugin-personal`）。

退出码：`run` 0=complete，2=partial/needs_input（`result.json` 一定已写出）；`verify` 0=全部条目复核通过，2=存在不一致或源表缺失；`lookup` 0=找到且唯一，2=未找到/多条候选；`checktext` 0=稿件引用核对通过，2=发现不一致或未标注引用。

## 输入

`case.json`（UTF-8 JSON 对象）：

- `case_id`：案例标识，会原样写入 `result.json` 与 `ledger.json`。
- `source_root`：可选，源表路径相对 case 文件所在目录的基准子目录，默认 `.`。
- `sources`：列表 `[{"id": "s_cap", "path": "tables/capacity.csv"}]`，或 `{id: path}` 映射；`path` 必须是相对路径（绝对路径与 `..` 会被拒绝并记 `absolute_path_rejected`）。支持 4 类表：
  - CSV / TSV / 分号分隔文本（自动判别分隔符，支持带引号单元格与 UTF-8 BOM）；
  - Markdown 管道表（`| a | b |` 加分隔行）；
  - JSON 表：`{"columns": [...], "rows": [[...] 或 [{...}]}`、`{"header": [...], "data": [...]}` 或 `[ {..}, {..} ]`。
- `selections`：要取的单元格列表，每项 `{"id": "E01", "source": "s_cap", "row": 1 或 "row_key": {"Sample": "A"}, "column": "Capacity (mAh g-1)" 或 "C" 或 3, "label": "...", "quantity": "specific_capacity", "note": "..."}`；`column` 支持表头精确/忽略大小写匹配、列字母（`A`、`E`）或 1 起始序号（`3`/`#3`）；`row` 是 1 起始的**数据行**（不含表头）。
- `draft`：可选，相对 case 目录的稿件路径（Markdown/文本），用于引用核对。
- `untraced_allow`：可选，稿件里允许“未标注引用”的数字或“数值+单位”记号列表（如方法学固定条件 `60 °C`）。

## 输出（`--out` 目录）

- `ledger.json`：条目、单位规范结果、逐格 `provenance`、源表哈希与 `issues`。
- `compare.csv`、`compare.md`：证据比较表（ID、标签、数值±不确定度、规范单位、原表写法、原文单元格、出处、状态）。
- `provenance.md`：每个条目的出处对照，附原表上下文行（CSV/TSV/Markdown）或 JSON 位置说明。
- `draft_check.json`（提供 `draft` 时）：逐条引用判定与未标注引用清单。
- `result.json`：`case_id`、`status`（`complete`/`partial`/`needs_input`）、`summary`、`entries`、`sources`、`issues`、`draft_check`、`verification`、`checks`（V01–V10）、`metrics`、`naive_comparison`、`deliverables`、`uncertainty`、`limitations`。

## 规则要点

- **数值解析**：支持 `±`/`+/-` 不确定度、千分位、`e/E` 与 `×10^n` 科学计数法、Unicode 负号（`−`）；解析结果给出去尾零的精确十进制串（不经过浮点）。空单元、`n.d.`、范围值、不等式等记为 `unparsed` 并进入 `issues`，不猜测。
- **单位规范化**：只做同义写法归并到唯一规范符号（如 `mAh g-1`、`mA h g^-1`、`mAh/g` → `mAh/g`；`℃`/`degC` → `°C`；`μm`/`um` → `µm`），不做量纲换算或数值缩放。单元格本身无单位时采用表头括号里的单位（`unit_from=header`）；单元格与表头单位规范后不一致时记 `cell_header_unit_mismatch`；同一 `quantity` 出现不同规范单位时记 `unit_conflict`（不自动裁定）。
- **出处**：`provenance` 含 `source_id`、`file`、`sha256`（整文件）、`format`、`row`（数据行）、`row_line`/`row_start_line`（源文件物理行号，JSON 表为 null）、`column`（列字母）、`column_index`、`header`。
- **独立复核**：`verify` 重新读取源文件、比较文件哈希、按行列重取单元格、重新解析数值与单位；状态 `ok` / `source_modified_cell_ok`（哈希变但该格未变）/ `raw_mismatch` / `value_mismatch` / `cell_missing` / `source_missing` / `source_unreadable`。
- **稿件核对**：只检查显式 `[@条目ID]` 标记，查看紧跟其前的“数值 [± 不确定度] 单位”记号；判定 `ok`、`value_mismatch`、`unit_mismatch`、`unit_missing`、`uncertainty_mismatch`、`uncertainty_omitted`、`uncertainty_extra`、`missing_value_token`、`unknown_entry`；稿件里其余“数值+单位”记号列为 `untraced`（可用 `untraced_allow` 放行）。所有判定都是确定性规则，不做语义猜测。
- **状态**：`complete` = 至少 1 个源表、1 个条目且 V01–V10 全部通过；有未解析单元格、未解析选择、单位冲突、稿件问题或源表/稿件缺失时为 `partial`；case 不可读或无任何可用源表/条目时为 `needs_input`（仍写诚实的 `result.json`）。
- **隐私**：输出不含绝对路径、时间戳或个人信息；V10 对写出文件做隐私片段扫描。

## 自检 V01–V10

V01 源表可读且记录 sha256 · V02 独立回读单元格与记录一致 · V03 数值全部解析 · V04 同量规范单位一致（无冲突、无单元格/表头不一致）· V05 出处字段完整 · V06 `ledger.json` 与内存一致 · V07 `compare.csv`/`compare.md` 行与条目一致 · V08 `provenance.md` 覆盖全部条目 · V09 稿件引用核对（未提供稿件时视为不适用而通过；提供但不可读则失败）· V10 隐私与确定性（无绝对路径、无时间戳）。

## 目录结构

- `scripts/plugin_personal.py`：CLI 与管线编排；`pp_units.py` 单位与单元格解析；`pp_tables.py` 表格加载与行列定位；`pp_core.py` 台账构建、独立复核、回查卡片、稿件核对；`pp_check.py` V01–V10、指标、朴素对照与 Markdown/CSV 渲染。
- `references/rules.md`：解析、单位、出处、复核与稿件判定规则；`references/contract.md`：命令、字段、退出码与契约。
- `assets/`：自造虚构样例（`sample_case.json`、`draft.md`、`tables/capacity.csv`、`tables/retention.md`、`tables/samples.json`）与预期运行产物 `assets/expected_output/`。
- 仓库 `tests/test_plugin_personal_skill.py`：unittest 回归测试（全部为自造样例）。
- `README.md`：面向评委的使用说明与核对步骤；`SUBMISSION.md`：评分维度自审与实测数字。

## 已知限制

- 单位规范化不做量纲换算（`°C` 不换算为 `K`，`Ah/kg` 不折算为 `mAh/g`），跨单位冲突只标记 `unit_conflict`、不自动裁定。
- 范围值、不等式、括号负号、带脚注符号的单元格记为 `unparsed`，需人工处理。
- 稿件核对要求显式 `[@条目ID]` 标记与紧邻的“数值+单位”；未带单位或未紧邻标记的数字不做语义匹配。
- 不解析 PDF/Excel 二进制表格，不做 OCR，不调用任何模型或网络。
- 未在玻尔科学空间桌面客户端内实测安装（协议文档需登录，本作品按题面允许的 Skill 形态交付），验证以命令行等价入口完成；详见 `README.md`。
