# writing-draft 提交说明

为“根据研究材料撰写科研论文初稿”提供一个离线、可复算、证据可追溯的写作流水线：先把材料抽成带定位符的证据卡，再写带标记的草稿，最后由编译器生成干净稿件与契约结果。本文所有数字均来自自造样例的自测；自造样例，不代表官方评分。

## 好任务

- 题目：challenge-308a6fdc，A Skill for Writing Scientific Papers from Research Materials（基于研究材料撰写科研论文）。
- 这是高频且可检查的问题：评测要求稿件里的每个数字、引用都能回到材料，缺口要显式声明，输出还要满足任意形状的 `output_contract`。
- 常见失败都可被机械核对：模板填充导致数字漂移与无来源数字、摘要与正文不一致、样本量前后矛盾、编造或张冠李戴的引用、遗漏必需章节、契约字段留空、掩盖材料冲突。

## 好作品

核心四步（两个脚本入口 `scripts/paperdraft.py`）：

1. `inspect`：识别 `case_id`、`output_contract`（JSON schema / 字典 / 列表三种形状）、任务要求的章节、材料与参考文献概况。
2. `cards`：把材料抽成证据卡 E001…，每条带 `json_path` 字符区间或文件段落/行定位符。包含数字（单位、统计量 p/n/±SD/fold、≥3 位整数）、段落、表格行、图注、参考文献；参考文献自动列出缺失字段。
3. `build`：草稿用 `[E###]` 标证据、`[@key]` 标引用、`[[GAP: ...]]` 标缺口。编译器按首次出现编号（或 author-year）渲染引用、按需生成 References、清理标记与多余空格，并复核数字、摘要-正文一致性、样本量、缩写、引用匹配、声明-证据一致性、材料冲突，最后按 `notes.json`→字段名自动映射→空值+不确定性 的顺序填写契约字段，并给出 status 建议与变更记录。
4. `check` / `verify`：`check` 对 `result.json` 做契约完整性、数值溯源与残留标记复核并在 high 级别问题时退出码 1；`verify` 在临时目录重建并逐字节比对产物，保证确定性。

规则要点：数值用 Decimal 精确比对（仅当草稿保留至少一位小数时允许四舍五入）；单位归一（mL/ml、℃/°C、µ/μ）但不换算；`MATERIAL_CONFLICT` 用“数字前 4 个 token + 单位”的窗口键（表格行加首列前缀）检测同语境数值冲突；比对前掩蔽 DOI、URL、代码、`[GAP]`、引用编号与图表号。双语章节、作者-年份制、文件材料（md/txt/csv/tsv/json 与 `--extra`）、缺失/空字段/空材料/空契约均有覆盖与降级路径。

文件：`SKILL.md`、`references/workflow.md`、`references/checks.md`、`scripts/pd_io.py` `pd_extract.py` `pd_check.py` `pd_build.py` `pd_demo.py` `paperdraft.py`、`assets/sample_case.json` `sample_notes.json` `sample_draft.md`、`agents/openai.yaml`、`GITHUB_URL.txt`、`LICENSE.txt`。

## 好效果

自造样例，不代表官方评分。样例 `assets/sample_case.json` 为虚构案例 `synthetic-writing-case-01`（胡桃壳生物炭与硝态氮滞留实验），全部数据与文献均为虚构（DOI 以 `10.0000/` 开头），仅用于自测。

演示命令（在本仓库根目录运行）：`python -B -X utf8 skills/writing-draft/scripts/paperdraft.py demo <输出目录>`

测试命令：`python -B -X utf8 -m unittest discover -s tests -p test_writing_draft_skill.py -v`，22 个用例全部通过（覆盖抽取、匹配、构建、契约校验、演示对照、边界与打包检查）。

同一虚构材料上的对照（脚本 `evaluate` 计算）：

| 指标 | 朴素模板填充 | 证据映射流水线 |
| --- | --- | --- |
| 自报状态 | complete | partial |
| 无来源数字 | 4 | 0 |
| 摘要中无正文支撑的数字 | 3 | 0 |
| 样本量前后不一致 | 1 | 0 |
| 缺失必需章节 | 1 | 0 |
| 未解析或未匹配引用 | 1 | 0 |
| 材料冲突（检出/写入缺口） | 1 / 0 | 1 / 1 |
| 稿件内显式 `[GAP:]` 标记 | 0 | 4 |
| 契约字段非空 | 5/7 | 7/7 |
| 可溯源事实句 | 0/10（0.0） | 21/21（1.0） |

流水线产物：7 个章节齐全，7 条 gaps（含 1 条由材料冲突自动生成），21 条逐句证据映射；检查结果 high 0、medium 1、low 2，仅剩 `REFERENCE_FIELD_MISSING` 2 条（样例中 R2 缺 DOI、R4 缺年份）与 `MATERIAL_CONFLICT` 1 条（E009 的 41.8% 与 E045 的 42.3%）。朴素稿在 `check` 下退出码为 1。

## 已知限制

- 抽取与冲突检测基于正则、单位和上下文窗口启发式，不是语义理解；改写表述、跨段落或不同单位的冲突可能漏检。
- 单位只归一字符串、不做换算；数值相同但单位不同记为 `UNIT_MISMATCH`。
- author-year 引用匹配采用“姓氏 + 年份”启发式，非规范格式可能被判为未匹配。
- 仅扫描 md/txt/markdown/csv/tsv/json 文本材料，不解析 PDF、图片、Excel 或压缩包，不生成图表，不联网。
- 契约字段自动映射基于字段名关键词规则；特殊命名需在 `notes.json` 中显式指定。
