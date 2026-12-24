# plugin-personal — 使用说明（面向评委）

`plugin-personal` 是一个离线、确定性的个人科研插件（Skill 形态）：把原始数据表里“要用到的数值”抽取成一张**可回原表核对**的证据台账（`ledger.json` / `compare.csv` / `compare.md` / `provenance.md`），并可独立回读原表逐条复核（`verify`）、按条目回到原表单元格（`lookup`）、核对论文初稿中 `[@条目ID]` 引用与数值/单位/不确定度是否一致（`checktext`）。

## 测试状态与依赖（诚实说明）

- **未在玻尔科学空间桌面客户端内实测安装/触发**：题面给出的飞书插件协议文档需要登录才能访问，本环境无法读取，因此没有实现或臆造任何客户端协议接口；本作品按题面允许的“Skill”形态交付，验证全部通过**命令行等价入口**（`scripts/plugin_personal.py`）完成。若后续拿到协议文档，只需按文档声明入口命令映射到同一脚本即可。
- **依赖**：仅 Python 3.10+ 标准库（本机实测 Python 3.11），无第三方包、不联网、不调用模型；输出无时间戳、无随机数，确定性可复现。
- **可运行位置**：脚本可从任意当前目录调用（内部按脚本自身位置定位 `assets/` 与同目录模块）。沙箱安装布局为 `/skills/weekly-skill/`；仓库布局为 `skills/plugin-personal/`。
- **样例性质**：随包样例、预期产物、单元测试输入全部是**作者自造的合成虚构数据**（`case_id=plugin-personal-sample`，稿件首行标注 fictional synthetic sample），不代表任何真实实验或官方评分；没有第三方使用记录或推荐语。

## 入口

```sh
S=/skills/weekly-skill   # 仓库内为 skills/plugin-personal
python3 -B "$S/scripts/plugin_personal.py" demo     --out /tmp/pp-demo
python3 -B "$S/scripts/plugin_personal.py" run      --case /input/case.json --out /app/output
python3 -B "$S/scripts/plugin_personal.py" verify   --ledger /app/output/ledger.json --source-dir /input
python3 -B "$S/scripts/plugin_personal.py" lookup   --ledger /app/output/ledger.json --id E01 --source-dir /input
python3 -B "$S/scripts/plugin_personal.py" checktext --ledger /app/output/ledger.json --draft /input/draft.md
python3 -B "$S/scripts/plugin_personal.py" version
```

不带子命令且 `/input/case.json` 存在时默认执行 `run --case /input/case.json --out /app/output`。

退出码：`run` 0=complete，2=partial/needs_input（`result.json` 一定已写出，含异常兜底）；`verify` 0=全部条目独立复核通过，2=有不一致或源表缺失/不可读；`lookup` 0=唯一命中，2=未找到或需消歧；`checktext` 0=稿件引用核对通过，2=有数值/单位/不确定度不一致或未标注引用的“数值+单位”记号；`demo` 0=样例 complete 且复核通过。

## 3 分钟核对步骤（自造样例）

1. 一键演示：`python3 -B "$S/scripts/plugin_personal.py" demo --out /tmp/pp-demo`，退出码 0，打印：
   `demo status=complete entries=11 checks=10/10 verified=True draft_passed=True`。
   它把随包样例复制到 `/tmp/pp-demo/input/`（`case.json`、`draft.md`、`tables/*`）并输出到 `/tmp/pp-demo/output/`。
2. 产物逐字节对照：`/tmp/pp-demo/output/` 下 `ledger.json`、`compare.csv`、`compare.md`、`provenance.md`、`draft_check.json`、`result.json` 与随包 `assets/expected_output/` 同名文件**逐字节相同**（换目录、换机器运行结果不变；内容不含绝对路径与时间戳）。
3. 独立复核：`python3 -B "$S/scripts/plugin_personal.py" verify --ledger "$S/assets/expected_output/ledger.json"` → 退出码 0，打印 `verified=True entries=11 ok=11 failed=0 hash_ok=11 raw_ok=11 value_ok=11`；未给 `--source-dir` 时默认按 ledger 所在目录及其上级查找源表，随包布局下正好找到 `assets/tables/*`。
4. 篡改检测：把 `tables/capacity.csv` 复制一份，仅将 `312 ± 3` 改成 `300 ± 3`，`verify --ledger <ledger.json> --source-dir <改过的目录>` → 退出码 2：`E01: raw_mismatch`，同表其它条目为 `source_modified_cell_ok`（文件哈希变了但该格未变），其余来源表条目仍为 `ok`。
5. 回查卡片：设 `L="$S/assets/expected_output/ledger.json"`，`lookup --ledger "$L" --id E05` 打印原表行号/列字母/表头/原文单元格/上下文行与实时复核状态；`--id E11` 显示 `mA h g^-1` → `mAh/g` 与 `复核: ok`；`--id E07` 显示 JSON 表（无物理行号）；`--id E99` 退出码 2 “未找到”；`--id e0` 退出码 2 并列出候选 `E01`–`E09`（歧义不猜测）。
6. 稿件核对：`checktext --ledger "$S/assets/expected_output/ledger.json" --draft "$S/assets/draft.md"` → 退出码 0，`draft_passed=True citations=11 ok=11 problems=0 untraced=0`；把稿件里 `312 ± 3 mAh g-1` 改成 `399 ± 3 mAh g-1` 后重跑 → 退出码 2 并报 `line 5 E01 value_mismatch`。

## 样例实测结果（自造样例，非官方评分）

- `status=complete`，源表 3 个、条目 11 个，自检 V01–V10 全部通过（10/10），独立复核 11/11 `ok`，稿件引用 11/11 `ok`、0 问题、0 未标注引用。
- 原表单位写法 7 种（`%`、`C`、`MPa`、`mA h g^-1`、`mAh g-1`、`°C`、`µm`）归并为 6 种规范单位（`%`、`C`、`MPa`、`mAh/g`、`°C`、`µm`）；11 个条目中有 4 个条目的原写法与规范写法不同（已保留原写法）；11 个条目全部由表头括号提供单位（单元格本身不带单位），3 个条目带 `±` 不确定度。

| 指标（同一份台账内存统计） | 手工抄表基线 | plugin-personal |
| --- | --- | --- |
| 原表单位写法种数（未规范化） | 7 | 6（规范后） |
| 可回查原表单元格的条目 | 0 | 11 |
| 从表头括号恢复单位的条目 | 0（丢失 11 个） | 11 |
| 记录不确定度的条目 | 0 | 3 |
| 独立回读复核通过的条目 | 0 | 11 |
| 稿件中可核对/可发现错误的引用 | 0 / 否 | 11 / 是 |

`assets/expected_output/` 文件与字节数：`ledger.json` 12504、`compare.csv` 2686、`compare.md` 1655、`provenance.md` 4938、`draft_check.json` 4425、`result.json` 24899、`verify_report.json` 2612（`verify --ledger assets/expected_output/ledger.json --out assets/expected_output/verify_report.json` 的独立复核报告，`verified=true`）。

## 目录结构（skill 根目录）

- `SKILL.md`：frontmatter（`name: plugin-personal` + 中文 `description` + `keywords`）与使用规则。
- `README.md`：本文件；`SUBMISSION.md`：按评分维度的自审与实测数字。
- `references/rules.md`、`references/contract.md`：解析/单位/出处/复核/稿件判定规则与命令、字段、退出码契约。
- `scripts/plugin_personal.py`：CLI 与管线；`pp_units.py`：单位规范化与单元格数值解析；`pp_tables.py`：CSV/TSV/分号文本、Markdown 管道表、JSON 表加载与行列定位（含物理行号）；`pp_core.py`：台账构建、独立复核、回查卡片、稿件引用核对；`pp_check.py`：V01–V10 自检、指标、朴素基线对照、Markdown/CSV 渲染与隐私扫描。
- `assets/`：样例输入（`sample_case.json`、`draft.md`、`tables/capacity.csv`、`tables/retention.md`、`tables/samples.json`）与预期产物 `assets/expected_output/`。
- `agents/openai.yaml`、`GITHUB_URL.txt`、`LICENSE.txt`：元数据与 MIT 许可。
- 仓库 `tests/test_plugin_personal_skill.py`：unittest 回归测试（位于 skill 目录之外）。

## 输入要点

`case.json` 是 UTF-8 JSON 对象：`case_id`；可选 `source_root`（源表相对 case 目录的基准子目录）；`sources`（`[{"id","path"}]` 或 `{id: path}`，路径必须相对，绝对路径与 `..` 被拒绝）；`selections`（`id`、`source`、`row` 1 起始数据行或 `row_key` 精确匹配、`column` 表头/列字母/序号、可选 `label`/`quantity`/`note`）；可选 `draft` 与 `untraced_allow`。字段级细节见 `references/contract.md`。

## 回归测试

```sh
python3 -B -X utf8 -m unittest discover -s tests -p "test_plugin_personal_skill.py" -v
```

共 35 个用例，全部通过（`Ran 35 tests ... OK`）。覆盖：单位别名与 `parse_cell` 边界（科学计数法、千分位、Unicode 负号、范围值/不等式记 `unparsed`）、四类表格加载与物理行号、行列定位与歧义报错、样例全流程与逐字节确定性、预期产物字节一致、`verify` 回退/显式目录、源表篡改/台账篡改/缺文件/不可读源表、`lookup` 卡片与歧义、`checktext` 九种判定与 `--allow`、`demo` 复现、第二份材料（分号 CSV + list-of-dicts JSON + 未知单位保留）、表头/单元格单位冲突与同量单位冲突、未解析单元格、重复 ID 与坏选择、拒绝绝对路径/上跳路径/坏类型源、`needs_input` 路径、`source_root` 嵌套与 `--source-dir`、`--draft` 覆盖与缺失稿件、版本/帮助、SKILL.md frontmatter 与打包约束（扩展名白名单、大小、无 BOM、无 `__pycache__`）、脚本仅标准库与静态隐私扫描。

## 已知限制

- 单位规范化只做同义写法归并，不做量纲换算或数值缩放（`°C` 不转 `K`、`Ah/kg` 不折算 `mAh/g`）；同一 `quantity` 出现不同规范单位只标 `unit_conflict`，不自动裁定。
- 范围值、不等式、括号负号、带脚注的单元格记为 `unparsed` 并列出，不猜测数值。
- 稿件核对依赖显式 `[@条目ID]` 标记与紧邻其前的“数值 [± 不确定度] 单位”；未带单位或未紧邻标记的数字不做语义匹配，其余“数值+单位”记号列为 `untraced`，可用 `untraced_allow` 放行固定条件。
- 仅支持 CSV/TSV/分号分隔文本、Markdown 管道表、JSON 表；不解析 PDF/Excel 二进制，不做 OCR，不联网、不调用模型。
- 未在桌面客户端实测（见上）；`run` 返回 2 时请先读 `result.json` 的 `checks` 与 `uncertainty` 再决定是否人工处理。
