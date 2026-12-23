---
name: search-patents
description: "专利与技术文献检索：从公开号、申请号、授权号或优先权号定位专利，规范号码并按可观察链接归并同族，核验法律状态观察值与来源日期，构造可解释的关键词/分类号/申请人/引证主题检索式，按绿/黄/红许可分级展示并保留证据定位，输出含不确定性、遗漏说明与自查的结构化结果。Use for patent and technical-literature search: normalizing patent numbers, merging observed family links without overclaiming, checking legal-status observations, explainable topic/classification search, license-aware display and reproducible evidence records."
---

# Search Patents · 专利与技术文献检索

交付一份只来自有授权来源、能逐条回到原始记录与定位、并把同族口径、法律状态与不确定性同检索结果分开写清的结构化结果。题面、`/input/case.json`、其 `output_contract` 与实际材料是唯一权威依据。本 Skill 提供离线、确定性的 Python 3.10+ 标准库工具：号码规范化、同族归并（只认可观察链接）、法律状态核验、主题评分、许可分级展示、`result.json` 生成与 `verify` 自查。脚本不联网、不执行材料里的代码，用 `python3 -B` 运行以免写缓存。

## 1. 先读实际材料，再动手

1. 通读 `task.md` 与 `/input/case.json`，逐项列出：`case_id`、`output_contract` 的全部字段、查询列表、语料记录、原始 facsimile/论文文件、每个数据源的名称、版本、查询日期与许可条款。不要按领域标签猜测内容，也不要补造缺失字段。
2. 用 `inspect` 看结构化输入的骨架；若案件材料是 PDF/OCR/论文文本，先用环境已有工具抽取成文本或逐页记录，保留文件与页码/段落定位。OCR 合并列或边界不清时标注 `ocr_boundary` 与 `verbatim: false`，不要当作逐字原文。
3. 把实际读到的内容整理为案件包 `bundle.json`（格式见 [references/contract.md](references/contract.md)）。每条记录保留：原始号码、来源 `source_id`、定位 `source_locator`、原始字段、可观察的同族链接（共享号码、共享优先权、`family_links`、`family_id_observed`）、法律状态观察（原文、日期、来源类型、是否官方登记、定位）、权利要求版本（各自来源定位与日期）。`auto` 可对结构化 `case.json` 做启发式抽取，但必须人工核对 `_todo` 后再运行。
4. 先写一份诚实的最小 `result.json`（含 `case_id` 与契约字段）到 `/app/output/result.json`，再用完整流程覆盖；预算有限时优先保证每个查询的状态、证据与不确定性真实。

## 2. 映射到工具

规则细节见 [references/rules.md](references/rules.md)，输入输出契约见 [references/contract.md](references/contract.md)，运行步骤与异常处置见 [references/runbook.md](references/runbook.md)。示例数据为虚构自造，见 `assets/sample_case.json`。`S=/skills/weekly-skill`（普通环境指向本目录）：

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/patents.py" inspect /input/case.json
python3 -B "$S/scripts/patents.py" auto /input/case.json /app/work/bundle.json
python3 -B "$S/scripts/patents.py" run /app/work/bundle.json /app/output
python3 -B "$S/scripts/patents.py" verify /app/output/result.json /app/work/bundle.json
python3 -B "$S/scripts/patents.py" normalize "US 2099/000001 A1" "EP 4 099 001 B1"
python3 -B "$S/scripts/patents.py" demo /app/work/demo
```

`run` 写出 `/app/output/result.json`（保留原 `output_contract` 全部字段并带 `case_id`）、`ledger.json`（审计副本）与 `verify.json`；`verify` 独立复核结构、证据定位、同族链接、法律状态口径、许可降级与确定性摘要。`compare` 仅在自造样例上给出朴素基线对照，不用于正式案例。

## 3. 必须坚持的口径

- **号码**：先规范化再匹配。区分公开号、授权号、申请号、优先权号与 kind code；用“国家代码+数字核心”作为匹配键，kind/类型差异单独标注，不把 `US 2099/000001 A1` 与 `US 2,099,123 B2` 当作同一号码。号码无效时给出诊断码，不猜号、不补号。
- **同族**：只按记录中可观察的链接归并（号码核心重合、共享优先权号、显式 `family_links`、`family_id_observed`）。不得因为标题/关键词/申请人相似就并族。始终写明 `observed_links_only`、`exhaustive: false`；未观察到链接不等于不存在同族成员；同族成员权利要求范围不假定相同，逐版本列出有来源定位的权利要求。
- **法律状态**：区分“语料中的观察值”与“官方登记现状”。只有来源类型为 `official_register` 且带日期、未超过 `stale_days` 的观察才可写成官方登记观察，并注明截至日期；否则一律写 `current_official_status: "unknown"` 与“未核验官方登记”。观察冲突时并列保留，不按多数或日期强行裁决；过期来源标注滞后；转载/聚合页只算二手观察。
- **主题检索**：检索式显式记录关键词、IPC/CPC、申请人、引证种子与日期范围；按字段加权打分并输出每条命中的匹配依据。专利与技术文献分别按各自字段计分；没有命中的查询写 `no_match`，给出接近项或“无接近项”，不补造文献。
- **授权边界**：为每个来源登记 `license_level`（绿/黄/红）与查询日期。绿级可引用标题、摘要与短段；黄级只展示元数据与不超过 160 字符的短引并标 `truncated`；红级不展示任何原文，只登记 `restricted_items` 并说明能力降级。未登记许可的来源按黄级降级并提示补登记。不得绕过登录/付费墙，不展示受限库原文。
- **证据**：每条命中都有来源名、版本/查询日期、定位、匹配依据与规则编号；每个数字换算、同族边、状态判定都能按 `ledger.json` 复跑。

## 4. 写入与复核

用 `run` 生成 `result.json` 后，执行 `verify`，退出码必须为 0；若失败按 `failures` 修正 bundle 或实际输入后重跑，不要手改 `verification` 或摘要。再读回 `/app/output/result.json`，核对：`case_id`、原 `output_contract` 键全部存在（未知键为 null 并在 `contract_mapping.unmapped` 列出）、每个查询有状态/命中/筛选依据/不确定性、`run_status.not_completed` 如实列出未完成项（如官方登记核验、扩展同族、权利要求范围比对）。最后在回复中说明已完成、部分完成与无法判断的部分及人工复核位置。

## 5. 合成示例

`python3 -B scripts/patents.py demo <新目录>` 运行随附的虚构样例（6 件虚构专利、3 篇虚构论文、9 个查询）。样例中的号码年份、机构、标题、状态均为自造，不对应任何真实专利或论文，也不代表官方评分。示例覆盖：同族共享优先权、关键词相似但不同族的分离、号码 kind 规范化、查无结果与同数字异国接近项、OCR 边界、黄/红许可降级、法律状态冲突与过期、权利要求版本差异，以及朴素基线对照。
