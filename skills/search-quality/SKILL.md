---
name: search-quality
description: "文献研究质量评价：对给定科研问题与候选文献做可追溯检索、筛选、排序和量表驱动质量评价，逐条输出维度-判断-证据-等级、偏倚领域判定与遗漏说明，证据不足时弃权。Use for traceable literature screening, rubric-based quality appraisal, sentence-level evidence anchoring, risk-of-bias domains, abstention when evidence is missing, and structured result.json delivery."
---

# Search Quality · 可追溯文献检索与质量评价

把一次文献调研做成可复核的账本：候选如何排序与取舍、每个维度判断对应哪一句原文、哪些内容因证据不足而弃权、哪些文献或字段缺失。优先遵守本次 `/input/case.json`、`/input/task.md` 与 `output_contract` 的实际要求；材料是唯一事实依据，不补造文献、元数据、全文或引用。以下脚本只依赖 Python 3.10+ 标准库，离线、确定性、UTF-8。

## 1. 先读真实输入

1. 打开 `/input/task.md`、`/input/case.json`，列出其中每个键：`case_id`、研究问题/检索范围、候选文献或文档列表、纳入/排除标准、`output_contract` 要求的字段、资源目录（如 `/input/` 下的文本或 PDF）。
2. 读 `environment/resources.yaml`（若存在）确认可用工具。PDF/图片先用环境自带工具转文本；本 Skill 只解析文本。若全文不可得，保留 `abstract_only` / `metadata_only` / `restricted` 事实，不猜测正文。
3. 识别候选结构：`candidates`、`records`、`documents`、`papers` 等列表；若只有一个目录，脚本会按文件名扫描 `.txt` / `.md` 并标注来源。
4. 先跑 `inspect` 看脚本实际读到了什么，再跑 `run`。尽早把如实结果写到 `/app/output/result.json`，再逐步补充。

## 2. 映射到工具

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/sq_cli.py" inspect /input/case.json
python3 -B "$S/scripts/sq_cli.py" run /input/case.json /app/work/sq-out --input-dir /input
python3 -B "$S/scripts/sq_cli.py" verify /input/case.json /app/work/sq-out/result.json
python3 -B "$S/scripts/sq_cli.py" baseline /input/case.json /app/work/sq-baseline --input-dir /input
python3 -B "$S/scripts/sq_cli.py" demo /app/work/sq-demo
```

普通环境把 `S` 指向本 Skill 目录。`run` 产出：`result.json`（主交付，含全部契约字段与 `case_id`）、`screening.json`、`evaluations.json`、`verify.json`。把 `result.json` 复制或适配为 `/app/output/result.json`。

- `sq_io.py`：容错读取 JSON/文本（BOM、换行）、候选归一化、按 `# Section`、`[[page N]]`、`[p.N]` 等标记切块。
- `sq_rules.py`：文献类型识别，通用检查点加 RCT/队列/病例对照/横断面/系统评价/质性/诊断试验特有检查点，阈值与弃权规则。
- `sq_locate.py`：句子级证据定位，返回原文引句、block/page/section、句号与哈希。
- `sq_search.py`：查询词抽取、字段加权排序、去重、年限与排除标准过滤、遗漏与冲突说明、朴素基线。
- `sq_eval.py`：逐检查点判定、偏倚领域汇总、总体等级聚合、弃权与不确定性。
- `sq_verify.py`：独立复算并核对引句是否真在来源位置、等级是否与阈值一致、契约字段与计数是否齐全。
- `sq_cli.py`：命令入口与契约字段回填。

## 3. 评价流程

1. **检索与筛选**：脚本从研究问题抽取英文词与中文二元组，对标题(4)、关键词(3)、摘要(2)、正文(1)加权匹配；按 DOI/标题去重并保留信息更全的记录；超年限、命中排除词、无重叠、缺元数据分别给出原因码，全部进入 `omissions`，不悄悄丢弃。
2. **类型与适用量表**：优先采用输入声明的设计类型，否则按标题/摘要/正文线索判定，仍不确定记为 `unclear` 并只跑通用量表。
3. **逐检查点判断**（[量表](references/rubric.md)）：在全文块中按证据优先顺序匹配。有正向证据且无风险线索为 `reported / low_concern`；有风险线索为 `reported_with_concern`，若线索标记 `high:` 则 `high_concern`；全文可读但完全没有报告为 `not_reported / unclear`；只有摘要或元数据时一律 `insufficient_evidence / insufficient` 并弃权，不推定为合格或不合格。
4. **偏倚领域**：按选择、实施与检测、失访、报告、资助、其他归并各领域最差等级，区分 `明确存在` / `可能存在` / `未见迹象` / `证据不足`。
5. **总体等级**：按 [规则表与阈值](references/rubric.md) 由各检查点计数加权得出，并在 `overall.rule_trace` 写出每一步理由；无全文或无可用检查点时直接 `insufficient_evidence`。
6. **遗漏、冲突与异常**：重复记录、同一标识对应不同标题/年份、缺摘要/年份/来源、受限全文、二进制源未解析、空候选集，都写入对应字段并影响 `status`，绝不伪造。

## 4. 输出契约

以 `/input/case.json` 的 `output_contract` 为准（[字段映射与示例](references/contract.md)）。`result.json` 固定包含：`case_id`、`status` 与 `status_detail`、`query`、`candidates`（含元数据、来源、排序、纳入/排除与理由）、`evaluations`（维度—判断—证据—等级、偏倚领域、总体等级与阈值轨迹）、`evidence_index`（所有证据锚点扁平索引）、`omissions`、`conflicts`、`uncertainty`、`run_meta`、`contract_fill`。

- 原契约的每个字段名都会出现在顶层；能对应到本流程的填入实际内容，不能对应的写 `{"status": "not_produced", "reason": ...}`，不编造。
- 若隐藏案例的契约字段语义不同，先保留脚本结果，再按 `task.md` 用你自己的推理补充字段，并同步更新 `contract_fill` 与 `uncertainty`；不得删除原字段或改动 `case_id`。
- 状态取值：`complete`、`partial`、`empty_no_candidates`、`failed_input`（脚本对坏输入返回非零码与可读诊断，此时手写如实说明的最小结果并保留 `case_id`）。

## 5. 自查与收尾

1. 运行 `verify`，确认 `ok` 为真：每个引句能在所标文档、页码/章节、块内原文找到；`quote_sha256` 一致；等级与计数可按阈值复算；`candidates` 与 `evaluations` 的 `doc_id` 都来自输入。
2. 抽查至少一条低等级、一条弃权和一条排除记录，人工按 `block_id/page/section` 回到原文核对。
3. 复读最终 `/app/output/result.json`，核对 `case_id`、必需字段、JSON 合法性、UTF-8 无 BOM 与计数一致。
4. 在交付说明中区分：已完成、因缺证据弃权、因材料缺失未完成三部分。

## 6. 限制。

- 不联网：不能声称实时覆盖、查新或最新发表状态；排序只基于输入文本的词面匹配，不等价于系统检索。
- 仅处理文本：PDF 需先由环境工具转文本；扫描件、图表数值、补充材料可能缺失，一律记录为证据缺口。
- 量表为通用检查点集合，不替代同行评审、临床/政策决策或领域专用工具（如 Cochrane RoB 2、GRADE）的正式评分。
- 规则匹配基于词面线索，同义词或复杂表述可能漏检；`not_reported` 表示在已提供全文里未找到线索，不证明作者未做；有全文时请结合原文判断并修正检查点。
- 本包中 `assets/case_demo.json` 为虚构合成样例，所有数字只用于自测，不代表任何官方案例或评分。
