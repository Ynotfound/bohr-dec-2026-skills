# plugin-personal — 提交说明

- slug: `plugin-personal`
- challenge id: `challenge-cc48cba0`
- 题目方向：个人科研插件——改进自己的科研工作流程（证据保留的取数台账与回查）

## 好任务

科研写作与审稿中最费时、最容易出错的环节之一，是把原始数据表里的数值搬进比较表/初稿并保持可回查：单位写法前后不一（`mAh g-1`、`mA h g^-1`、`mAh/g` 混用，单位藏在表头括号里），`±` 不确定度常被抄漏，数值离开原表后说不清出自哪个文件哪一行哪一列；原表被合作者改动、或稿件里数字写错/单位写错时，靠肉眼很难发现。`plugin-personal` 把这一步做成离线、确定性、可自检的 Skill：输入 `case.json`（源表 + 逐格选择 + 可选稿件），输出逐格带出处的 `ledger.json` 与 `compare.csv`/`compare.md`/`provenance.md`、稿件引用检查 `draft_check.json` 与总结果 `result.json`；事后一条 `verify` 命令独立回读原表逐条复核，一条 `lookup` 命令回到原表单元格，一条 `checktext` 命令核对稿件里 `[@条目ID]` 引用与数值/单位/不确定度是否一致。

## 好作品

- **结构**：`SKILL.md`（严格 YAML frontmatter：`name: plugin-personal`、引号包裹的中文 `description`、`keywords`）+ `references/rules.md`（解析/单位/出处/复核/稿件判定规则与边界）+ `references/contract.md`（命令、字段、退出码契约）+ `scripts/` 五个纯标准库脚本（`pp_units.py` 单位别名归一与精确十进制解析；`pp_tables.py` 四类表格加载、物理行号与行列定位；`pp_core.py` 台账构建、独立复核、回查卡片、稿件引用核对；`pp_check.py` V01–V10 自检、指标、朴素基线与渲染；`plugin_personal.py` CLI）+ `assets/` 自造合成样例与 `assets/expected_output/` 预期产物 + `README.md` / `SUBMISSION.md` / `GITHUB_URL.txt` / `LICENSE.txt` / `agents/openai.yaml`。
- **数值与单位保真**：`Decimal` 精确十进制（去尾零），不经浮点；支持 `±`/`+/-`、千分位、`e/E` 与 `×10^n`、Unicode 负号；单位只做同义写法归并（`mAh g-1`/`mA h g^-1`/`mAh/g` → `mAh/g`，`℃`/`degC` → `°C`，`μm`/`um` → `µm`，`mA cm-2` → `mA/cm²`，`M` → `mol/L` 等），不做量纲换算；单元格无单位时取表头括号单位（`unit_from=header`）并保留原写法 `unit_raw`；单元格与表头单位冲突记 `cell_header_unit_mismatch`，同量不同规范单位记 `unit_conflict` 而不自动裁定；未知单位原样保留并进入 `uncertainty`；范围值/不等式/空单元/`n.d.` 记 `unparsed`，不猜测。
- **逐格出处与独立复核**：每个条目带 `source_id`、`file`、`sha256`、`format`、`row`、`row_line`/`row_start_line`（CSV/TSV/Markdown 为物理行号，JSON 为 null）、列字母、`column_index`、`header` 与原文单元格；`verify` 重新读文件、比哈希、按行列重取单元格、重新解析数值与单位，区分 `ok` / `source_modified_cell_ok`（文件变了但该格未变）/ `raw_mismatch` / `value_mismatch` / `cell_missing` / `source_missing` / `source_unreadable`，默认按 ledger 目录及上级查找源表，也可显式 `--source-dir`（支持 `source_root` 基准子目录）。
- **稿件引用核对**：只认显式 `[@条目ID]` 标记与紧邻其前的“数值 [± 不确定度] 单位”记号，判定 `ok`、`value_mismatch`、`unit_mismatch`、`unit_missing`、`uncertainty_mismatch`、`uncertainty_omitted`、`uncertainty_extra`、`missing_value_token`、`unknown_entry`；稿件中其余“数值+单位”记号列为 `untraced`，`untraced_allow` 可放行方法学固定条件；不做语义猜测。
- **自检与诚实降级**：V01–V10（源表与哈希、独立回读一致、数值解析、单位一致性、出处完整、`ledger.json` 往返一致、比较表行一致、`provenance.md` 覆盖、稿件引用、隐私与确定性扫描）；`run` 状态 `complete`/`partial`/`needs_input`，重复条目 ID 自动改名为 `-2` 并记 `duplicate_entry_id`，绝对路径/`..` 源路径拒绝并记 `absolute_path_rejected`，坏输入（缺 case、非法 JSON、非对象、空源表、坏源/坏选择）永不崩溃且一定写出诚实的 `result.json`。
- **输入稳健**：CSV/TSV/分号分隔（自动判别分隔符，支持引号单元格与多行单元格）、Markdown 管道表（处理 `\|` 转义）、JSON 表（`columns`+`rows` 列表或字典、`header`+`data`、list-of-dicts）；`row` 1 起始数据行或 `row_key` 精确匹配；`column` 支持表头（忽略大小写）、列字母、1 起始序号或 `#n`；`sources` 支持列表或 `{id: path}` 映射。

## 好效果

以下数字全部来自随包**自造合成脱敏样例**的实际自测运行与回归测试，**自造样例，不代表官方评分**。

- **单元测试**：`tests/test_plugin_personal_skill.py` 35 个用例全部通过（0 fail / 0 error，约 10–17 秒），覆盖：单位别名与 `parse_cell` 边界（`3.1×10^2 Wh/kg`→`310`、`1.2e-3 M`→`0.0012 mol/L`、`10-20 nm`/`<0.1 nm`/`(312)`/`n.d.` 记 `unparsed`、空单元）、四类表格加载与物理行号（含多行引号单元格、`\|` 转义、空/坏 JSON/二进制报错）、列字母（A/Z/AA）与行列定位歧义报错、样例全流程与跨目录逐字节确定性、预期产物字节一致（含无 `--source-dir` 回退生成的 `verify_report.json`）、样例条目出处细节（E01 第 2 行 E 列、E03 Unicode 负号 `−20`、E07 JSON 值 `1.20`→`1.2` 且 `row_line=null`、E11 `mA h g^-1`→`mAh/g`）、`verify` 篡改检测（改源表格 → `raw_mismatch` + `source_modified_cell_ok`；改台账值/原文/行号 → `value_mismatch`/`raw_mismatch`/`cell_missing`；删/毁源表 → `source_missing`/`source_unreadable`）、坏 ledger 与坏输入 CLI、`lookup` 文本/JSON 卡片与 `E99`/`e0` 歧义、`checktext` 九种判定与 `untraced`/`allow`、`demo` 复现预期产物、第二份材料（分号 CSV + list-of-dicts JSON + 未知单位 `mS cm-1` 原样保留 + 无稿件）、表头/单元格单位冲突与 `unit_conflict`、未解析单元格 `partial`、重复 ID/坏选择、拒绝绝对路径/`..`/Windows 盘符/UNC/坏类型源、`needs_input` 四种路径、`source_root` 嵌套与显式 `--source-dir`、`--draft` 覆盖与缺失稿件、`version`/帮助/缺参、SKILL.md frontmatter 与打包约束、脚本仅标准库与静态隐私扫描。
- **样例演示**：`status=complete`，3 个源表、11 个条目（`E01`–`E11`），V01–V10 全部通过（10/10），独立复核 11/11 `ok`，稿件引用 11/11 `ok`、0 问题、0 未标注引用；原表单位写法 7 种（`%`、`C`、`MPa`、`mA h g^-1`、`mAh g-1`、`°C`、`µm`）归并为 6 种规范单位，4 个条目原写法与规范写法不同且保留原写法，11 个条目单位来自表头括号，3 个条目带不确定度（`312 ± 3`、`287 ± 4`、`341 ± 5`）。
- **对照朴素基线（同一份台账内存统计）**：手工抄表：单位写法 7 种、可回查条目 0、表头单位条目 0（丢失 11）、不确定度 0、复核通过 0、稿件可核对 0 且无法发现不一致；本方法：规范单位 6 种、可回查 11、从表头恢复 11、不确定度 3、复核通过 11、可核对引用 11 且可发现数值/单位/不确定度不一致。
- **预期产物字节数**（`assets/expected_output/`）：`ledger.json` 12504、`compare.csv` 2686、`compare.md` 1655、`provenance.md` 4938、`draft_check.json` 4425、`result.json` 24899、`verify_report.json` 2612；复现：`python3 -B /skills/weekly-skill/scripts/plugin_personal.py demo --out /tmp/pp-demo`。
- **包体**：skill 目录全部为文本文件（UTF-8 无 BOM、无 `__pycache__`/二进制），共 25 个文件，远低于 50 文件 / 2MB 限制（实测总字节由导出脚本日志打印）。

## 已知限制与诚实说明

- **未在桌面客户端实测**：题面给出的飞书插件协议文档需要登录，本环境无法访问；本作品未实现也未编造任何客户端协议接口，按题面允许的 Skill 形态交付，全部验证通过命令行等价入口完成。如需接入客户端，需要按真实协议文档补充入口映射后再测。
- **“实际使用”仅作者自测**：所有运行均为作者在自造合成脱敏样例、边界构造样例与单元测试上的自测；**没有真实第三方用户、真实实验数据或真实使用记录/推荐语**，不把自测包装为外部采用证据；面向“好效果—实际使用/实际改善”的维度只能提供可复现的自测证据与对照基线。
- 单位只归并同义写法、不做量纲换算或数值缩放；跨单位冲突与 `unparsed` 单元格交人工裁定。
- 稿件核对要求显式 `[@条目ID]` 标记与紧邻的“数值+单位”；不解析 PDF/Excel 二进制，不做 OCR，不联网、不调用模型。
