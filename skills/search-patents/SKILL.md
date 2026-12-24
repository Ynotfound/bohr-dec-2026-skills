---
name: search-patents
description: "专利与技术文献检索：从公开号、申请号、授权号或优先权号定位专利，规范号码并按可观察链接归并同族，核验法律状态观察值与来源日期，构造可解释的关键词/分类号/申请人/引证主题检索式，按绿/黄/红许可分级展示并保留证据定位，输出含不确定性、遗漏说明与自查的结构化结果。Use for patent and technical-literature search: normalizing patent numbers, merging observed family links without overclaiming, checking legal-status observations, explainable topic/classification search, license-aware display and reproducible evidence records."
---

# Search Patents · 专利与技术文献检索

交付一份只来自有授权来源、能逐条回到原始记录与定位、并把同族口径、法律状态与不确定性同检索结果分开写清的结构化结果。题面、`/input/case.json`、其 `output_contract` 与实际材料是唯一权威依据。本 Skill 提供离线、确定性的 Python 3.10+ 标准库工具：号码规范化、同族归并（只认可观察链接）、法律状态核验、主题评分、许可分级展示、`result.json` 生成与 `verify` 自查。脚本不联网、不执行材料里的代码，用 `python3 -B` 运行以免写缓存。

## 0. 版本、依赖、安装与使用条件

- **版本**：`search-patents 1.2`（`result.json.pipeline = "search-patents/1.2"`；主要规则码 `NUM-PARSE`、`SCORE-V1`、`FIELD-MAP-1`、`PDF-TEXT`、`ACCESS-ERROR`、`LICENSE-BOUNDARY`、`C1–C10`；1.0→1.1→1.2 变更见 `SUBMISSION.md`）。
- **依赖**：仅 Python 3.10+ 标准库（`json`/`re`/`os`/`sys`/`unicodedata`/`hashlib`/`datetime`/`copy`/`zlib` 等），无第三方包、无网络访问、不调用外部命令（PDF 文本层抽取亦为纯标准库实现）、不写缓存（用 `python3 -B`）。
- **安装方式**：无需安装或构建。把整个技能目录（`SKILL.md`、`scripts/`、`assets/`、`references/`、`agents/`）原样放到 `/skills/weekly-skill`（或任意目录并设 `S=<该目录>`），保持相对路径不变即可运行；若环境只有 `python` 命令，把命令中的 `python3` 换成 `python`。
- **路径清单**：`scripts/patents.py`（唯一 CLI 入口）、`scripts/sp_pipeline.py`/`sp_numbers.py`/`sp_family.py`/`sp_legal.py`/`sp_search.py`/`sp_verify.py`/`sp_compare.py`/`sp_pdf.py`（可独立复用的模块；`sp_pdf.py` 离线抽取 PDF 文本层与页/行定位）、`assets/sample_case.json`（自造样例 bundle）、`assets/query_templates.json`（检索式模板、字段别名、复核码与检查项，机器可读）、`references/*.md`（规则、契约、运行手册、自查清单）、`agents/openai.yaml`（平台元数据）、`LICENSE.txt` 与 `GITHUB_URL.txt`（许可与公开链接）。
- **来源与使用条件**：本目录代码、文档、模板与样例均为本作品原创（MIT，见 `LICENSE.txt`），不携带任何商业数据库内容；`assets/sample_case.json` 与 `demo` 为虚构自造数据，不对应真实专利、论文或法律状态，也不代表官方评分。适用于按题面与 `/input/case.json` 给定语料的检索、同族归并、法律状态观察、授权边界记录与可复核结果生成；输入须为使用者有权读取的文本或结构化材料，不得用于绕过登录/付费墙或抓取受限库；不构成侵权判定、自由实施分析、专利价值评估或法律意见，正式法律状态须另行核对官方登记。

## 1. 先读实际材料，再动手

1. 通读 `task.md` 与 `/input/case.json`，逐项列出：`case_id`、`output_contract` 的全部字段、查询列表、语料记录、原始 facsimile/论文文件、每个数据源的名称、版本、查询日期与许可条款（字段可展示范围、留存期限、企业保密要求）。不要按领域标签猜测内容，也不要补造缺失字段。
2. 用 `inspect` 看结构化输入的骨架与 `file_reference_details`（被引用本地材料是否存在、类型与 PDF 文本层摘要）；PDF 可用 `patents.py pdf <file.pdf> [<out.txt>] [--page N]` 离线抽取文本层并生成 `文件名#pN-Ln` 定位，`auto` 也会自动抽取记录引用的 PDF/文本附件（结果写入 `fields.text`/`locators`/`material_extraction`，扫描件标 `ocr_required: true` 且不伪造文本，加密件标 `encrypted: true`）；`inspect`/`auto` 均不联网、不执行材料内代码。若 PDF 无文本层或是 OCR/论文文本，用环境已有工具 OCR/逐页读取并保留文件与页码/段落定位；OCR 合并列或边界不清时标注 `ocr_boundary` 与 `verbatim: false`，不要当作逐字原文。
3. 把实际读到的内容整理为案件包 `bundle.json`（格式见 [references/contract.md](references/contract.md)）。每条记录保留：原始号码、来源 `source_id`、定位 `source_locator`、原始字段、可观察的同族链接（共享号码、共享优先权、`family_links`、`family_id_observed`）、法律状态观察（原文、日期、来源类型、是否官方登记、定位）、权利要求版本（各自来源定位与日期）。`auto` 可对结构化 `case.json` 做启发式抽取（含记录引用的 PDF/文本附件抽取、来源/查询访问异常字段与许可边界字段透传，并读取 `meta` 等容器中的 `stale_days`/`min_score`/`synthetic`），但必须人工核对 `_todo`（含许可边界缺失提示）后再运行；来源或查询若记录了访问/接口异常（如 `http_status`、`login_required`、`access_status`、`executed: false`、`error`），照实保留，工具会归类为 `access_error`，不绕过限制也不补造结果。
4. 先写一份诚实的最小 `result.json`（含 `case_id` 与契约字段）到 `/app/output/result.json`，再用完整流程覆盖；预算有限时优先保证每个查询的状态、证据与不确定性真实。

## 2. 映射到工具

规则细节见 [references/rules.md](references/rules.md)，输入输出契约见 [references/contract.md](references/contract.md)，运行步骤与异常处置见 [references/runbook.md](references/runbook.md)，输入/授权/号码/法律状态/交付前自查清单见 [references/checklists.md](references/checklists.md)，机器可读的检索式模板、字段别名与复核码见 [assets/query_templates.json](assets/query_templates.json)。示例数据为虚构自造，见 `assets/sample_case.json`。`S=/skills/weekly-skill`（普通环境指向本目录；若系统只有 `python` 命令，将示例中的 `python3` 换成 `python`）：

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/patents.py" inspect /input/case.json
python3 -B "$S/scripts/patents.py" auto /input/case.json /app/work/bundle.json
python3 -B "$S/scripts/patents.py" run /app/work/bundle.json /app/output
python3 -B "$S/scripts/patents.py" verify /app/output/result.json /app/work/bundle.json
python3 -B "$S/scripts/patents.py" brief /app/output/result.json /app/output/brief.md
python3 -B "$S/scripts/patents.py" pdf /app/work/doc.pdf /app/work/doc.txt --page 2
python3 -B "$S/scripts/patents.py" normalize "US 2099/000001 A1" "EP 4 099 001 B1"
python3 -B "$S/scripts/patents.py" demo /app/work/demo
```

`run` 写出 `/app/output/result.json`（保留原 `output_contract` 全部字段并带 `case_id`）、`ledger.json`（审计副本）、`verify.json` 与 `brief.md`（`result.json` 的紧凑确定性摘要）；`verify` 独立复核结构、证据定位、同族链接、法律状态口径、许可降级与确定性摘要。`brief` 可由任意 `result.json` 重新生成摘要：先读 `brief.md` 或 `brief` 输出了解结论、命中、法律状态与复核队列，再按需查看 `result.json` 的具体字段，避免整份通读体积较大的 `result.json`。`compare` 仅在自造样例上给出朴素基线对照，不用于正式案例。`pdf` 输出页数、文本层/OCR 标记、`[pN Ln]` 文本与 `文件名#pN-Ln` 定位（可写出文本文件）；无法解析时返回 `SP-PDF-HEADER/READ/EMPTY/PARSE` 与退出码 1。

## 3. 必须坚持的口径

- **号码**：先规范化再匹配。区分公开号、授权号、申请号、优先权号与 kind code；用“国家代码+数字核心”作为匹配键，kind/类型差异单独标注，不把 `US 2099/000001 A1` 与 `US 2,099,123 B2` 当作同一号码。号码无效时给出诊断码，不猜号、不补号。
- **同族**：只按记录中可观察的链接归并（号码核心重合、共享优先权号、显式 `family_links`、`family_id_observed`）。不得因为标题/关键词/申请人相似就并族。始终写明 `observed_links_only`、`exhaustive: false`；未观察到链接不等于不存在同族成员；同族成员权利要求范围不假定相同，逐版本列出有来源定位的权利要求。
- **法律状态**：区分“语料中的观察值”与“官方登记现状”。只有来源类型为 `official_register` 且带日期、未超过 `stale_days` 的观察才可写成官方登记观察，并注明截至日期；否则一律写 `current_official_status: "unknown"` 与“未核验官方登记”。观察冲突时并列保留，不按多数或日期强行裁决；过期来源标注滞后；转载/聚合页只算二手观察。
- **主题检索**：检索式显式记录关键词、IPC/CPC、申请人、引证种子与日期范围；按字段加权打分并输出每条命中的匹配依据。专利与技术文献分别按各自字段计分；没有命中的查询写 `no_match`，给出接近项或“无接近项”，不补造文献。
- **授权边界**：为每个来源登记 `license_level`（绿/黄/红）与查询日期。绿级可引用标题、摘要与较长段落（超长截断并标注 `truncated`/`text_truncated`：标题≤400、摘要≤600、权利要求≤1200、权项版本≤1000 字符，`verify` C5 校验截断标记）；黄级只展示元数据与不超过 160 字符的短引并标 `truncated`；红级不展示任何原文，只登记 `restricted_items` 并说明能力降级。未登记许可的来源按黄级降级并提示补登记。每个来源还逐项记录 `license_boundary`（`field_scope_declared`/`display_scope_effective`/`retention`/`confidentiality`/`attribution`/`redistribution`/`declared_missing`/`status`）；未声明的留存期限或企业保密要求保持 `null` 并进入 `SP-LICENSE-BOUNDARY-MISSING`/`R-LICENSE-BOUNDARY-MISSING`，不推断默认许可；`permitted_fields: []` 视为明确禁止展示字段。不得绕过登录/付费墙，不展示受限库原文。
- **访问与接口异常**：来源或查询出现需授权/登录、限流/配额、接口不可用、超时、未执行或执行报错时，输出 `status: "error"` 与 `access_error`（分类 `auth_required`/`rate_limited`/`source_unavailable`/`not_executed`/`execution_error`，代码 `U-AUTH-REQUIRED`/`U-RATE-LIMITED`/`U-SOURCE-UNAVAILABLE`/`U-QUERY-NOT-EXECUTED`），命中为空、不补造记录、不把未取得结果当作无命中；受限来源在 `sources[].access_error` 与 `summary.sources_blocked` 记录，并进 `run_status.not_completed` 与 `review_queue` 的 `R-ACCESS-BLOCKED`。不绕过权限或限流，不伪造命中。
- **证据**：每条命中都有来源名、版本/查询日期、定位、匹配依据与规则编号；每个数字换算、同族边、状态判定都能按 `ledger.json` 复跑。
- **法律状态变更追踪**：每条专利输出 `legal_status[record_id].tracking`（按观察日期排序的 `timeline`、`status_changes`、`change_detected`、`latest_observed_status`），仅表示语料观察值的变化，不代表官方登记历史；红级来源的观察只计数不展示。
- **结构化答复与复核**：`result.json` 内置 `case_brief.five_questions`（要求保护什么、同族关联、当前法律状态、同主题分布、可展示与引用权利，含逐来源 `license_boundary`）、`review_queue`（确定性人工复核清单，含 `code/locator/suggested_action/priority`）、`field_mapping`（输入→bundle→结果字段口径）与 `reproduce`（bundle 摘要与复跑命令）。

## 4. 写入与复核

用 `run` 生成 `result.json` 后，执行 `verify`，退出码必须为 0；若失败按 `failures` 修正 bundle 或实际输入后重跑，不要手改 `verification` 或摘要。再读回 `/app/output/result.json`，核对：`case_id`、原 `output_contract` 键全部存在（未知键为 null 并在 `contract_mapping.unmapped` 列出）、每个查询有状态/命中/筛选依据/不确定性、`run_status.not_completed` 如实列出未完成项（如官方登记核验、扩展同族、权利要求范围比对）。`verify` 为 10 项核心检查（另加 `RESULT-DIGEST`）：C4 校验 `tracking` 时间线与法律状态追踪一致性，C5 校验红级法律观察不泄漏原文、黄级短引上限与绿级截断标记（标题≤400、摘要≤600、权利要求≤1200、权项版本≤1000，超长须标 `truncated`/`text_truncated`）。查询状态含 `error`。若 `run` 内部异常，会写出 `status: "partial"` 的降级 `result.json`（`SP-RUNTIME-ERROR`/`RUN-FAILED`，退出码 1），不得手改 `verification`，修复后重跑。复核时优先读 `/app/output/brief.md`（或 `brief /app/output/result.json`）：它汇总一句话结论、`## 五问答复（case_brief.five_questions 摘要）`（五问精简摘要，含访问受限来源标注）、未完成项、每个查询的状态/`access_error` 与前三命中、同族、法律状态、复核队列、不确定性代码计数与来源许可（含展示上限、`retention` 与 `confidentiality`）；需要短引原文、完整证据与字段口径时再定向查看 `result.json` 的 `query_results`、`evidence`、`case_brief`、`review_queue` 与 `verification`。最后在回复中说明已完成、部分完成与无法判断的部分及人工复核位置（可引用 `case_brief` 与 `review_queue`）。

## 5. 合成示例

`python3 -B scripts/patents.py demo <新目录>` 运行随附的虚构样例（6 件虚构专利、3 篇虚构论文、9 个查询）。样例中的号码年份、机构、标题、状态均为自造，不对应任何真实专利或论文，也不代表官方评分。示例覆盖：同族共享优先权、关键词相似但不同族的分离、号码 kind 规范化、查无结果与同数字异国接近项、OCR 边界、黄/红许可降级与逐来源许可边界（`license_boundary`）、法律状态冲突与过期、权利要求版本差异，以及朴素基线对照。`demo` 结果还包含 `case_brief` 五问答复、`## 五问答复` 摘要与 `review_queue` 复核项（均为自造数字，不代表官方评分）。PDF 文本层抽取（`sp_pdf.py`、`pdf` 子命令、`auto` 附件抽取）与访问/接口异常分类（`status: "error"`、`access_error`、`R-ACCESS-BLOCKED`）由自测夹具覆盖，见 `SUBMISSION.md`。

## 6. 最小调用示例（输入 → 调用 → 示意输出）

> 以下输入为精简的自造片段，输出为**示例（示意）**，仅用于说明接口与完整流程，不是任何正式案例结果，也不代表官方评分；真实案件以 `/input/case.json` 与实际材料为准。

**输入**（`/app/work/mini_case.json`，自造精简片段：2 条记录、1 个号码查询、1 个来源；完整样例见 `assets/sample_case.json`）：

```json
{
  "case_id": "mini-demo-001", "synthetic": true, "as_of": "2099-12-01", "stale_days": 180,
  "sources": [{"source_id": "s_green", "name": "虚构绿级来源", "version": "v1",
               "query_date": "2099-11-30", "license_level": "green",
               "license_boundary": {"permitted_fields": ["title", "abstract"],
                                    "retention": "任务期间", "confidentiality": "无"}}],
  "records": [
    {"record_id": "P1", "kind": "patent", "source_id": "s_green", "source_locator": "mini/p1#p1",
     "publication_number": "US 2099/000001 A1", "title": "虚构：固态电解质隔膜",
     "abstract": "虚构摘要：用于示例的固态电解质隔膜。", "keywords": "solid electrolyte",
     "legal_status": "Status: Pending", "status_date": "2099-10-01",
     "status_source_type": "aggregator", "is_official_register": false},
    {"record_id": "P2", "kind": "patent", "source_id": "s_green", "source_locator": "mini/p2#p1",
     "publication_number": "US 2099/000002 A1", "title": "虚构：固态电解质制造方法",
     "family_links": [{"type": "priority", "to": "P1",
                        "basis": "shared priority observed in mini case", "locator": "mini/p2#p1"}]}
  ],
  "queries": [{"query_id": "n1", "type": "number", "number": "US 2099/000001 A1"}],
  "output_contract": {"case_id": null, "results": null, "custom_note_field": null}
}
```

**调用**：

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/patents.py" inspect /app/work/mini_case.json
python3 -B "$S/scripts/patents.py" auto /app/work/mini_case.json /app/work/bundle.json
python3 -B "$S/scripts/patents.py" run /app/work/bundle.json /app/output
python3 -B "$S/scripts/patents.py" verify /app/output/result.json /app/work/bundle.json
python3 -B "$S/scripts/patents.py" brief /app/output/result.json
```

**示意输出（示例，非正式结果）**：`run` 标准输出节选（另含 `brief` 路径，指向 `/app/output/brief.md`）：

```json
{"ok": true, "case_id": "mini-demo-001", "status": "ok", "verified": true,
 "checks_passed": 10, "checks_total": 10, "core_sha256": "<64位十六进制摘要>",
 "summary": {"queries_total": 1, "queries_matched": 1, "hits_total": 2, "unique_candidates": 2,
             "families_observed": 1, "review_items_total": 2, "uncertainties_total": 9}}
```

`brief.md` 要点节选（示例）：

```text
## 一句话结论
给定语料 2 条记录（专利 2、文献 0），执行 1 个查询、命中 2 条、去重候选 2 条；当前官方法律状态已核验 0 条，待人工复核 2 项，红级受限 0 条未展示原文。
## 查询与命中
- n1 [number] status=matched hits=2 (canonical=US-2099000001-A1)
  - #1 P1 | 虚构：固态电解质隔膜 | score=1.0 | US-2099000001-A1
  - #2 P2 | 虚构：固态电解质制造方法 | score=0.5 | US-2099000002-A1
## 同族（仅可观察链接，exhaustive=false）
- FAM-01: P1, P2 | bases=explicit_priority | claim_scope_equal=unknown
## 法律状态（语料观察值，非官方登记现状）
- P1: assessment=observed_only_unverified | current_official_status=unknown | latest_observed=pending | needs_human_review=True
## 人工复核队列（2 项）
- [normal] R-LEGAL-UNVERIFIED @ P1: 如需现行有效性结论，查询官方登记并记录查询日期与定位。
- [normal] R-LEGAL-UNVERIFIED @ P2: 如需现行有效性结论，查询官方登记并记录查询日期与定位。
```

字段对应：`result.json` 中 `results` 映射到 `query_results`（n1 中 P1 为号码直接命中，P2 仅因可观察同族链接列入而非号码直接命中）；示例里的 `custom_note_field` 无对应规范字段，值为 `null` 并列入 `contract_mapping.unmapped`；`verify` 返回 `checks_total: 11`（10 项核心检查 + `RESULT-DIGEST`）。完整字段定义见 [references/contract.md](references/contract.md)。
