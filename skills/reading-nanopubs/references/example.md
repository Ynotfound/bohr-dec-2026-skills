# 最小调用示例（example）

> 本页所有输入、输出与数字均为**示例**：使用自造虚构合成数据演示接口与完整流程，**不是**正式案例结果，也不代表官方评分。

## 1. 最小输入 → 调用 → 示例输出

### 1.1 示例输入（虚构，可存为 `/app/work/mini-case.json`）

```json
{
  "case_id": "mini-example-001",
  "fictional": true,
  "note": "fictional synthetic example for documentation only",
  "paper": {"title": "Fictional Catalysis Note", "authors": ["A. Example"], "year": 2026, "doi": "10.0000/fictional.mini.001", "venue": "Fictional Journal", "version": "v1"},
  "output_contract": {"claims": "atomic claims with evidence", "status": "run status"},
  "paragraphs": [
    {"id": "p1", "page": 1, "section": "Results", "text": "The Ni catalyst removed 88.5% of dye within 30 min. In contrast, the bare support removed only 21.0% under the same conditions."}
  ]
}
```

### 1.2 调用方式

```bash
export SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
# 方式 A：零参数（正式运行时读取 /input/case.json，写入 /app/output/result.json）
python3 -B "$SKILL_DIR/scripts/nanopubs.py" run
# 方式 B：显式路径（与上方等价，输出到 -o 指定文件）
python3 -B "$SKILL_DIR/scripts/nanopubs.py" run /app/work/mini-case.json -o /app/work/mini-result.json
# 方式 C：自检与基线对比
python3 -B "$SKILL_DIR/scripts/nanopubs.py" verify /app/work/mini-case.json /app/work/mini-result.json
python3 -B "$SKILL_DIR/scripts/nanopubs.py" compare /app/work/mini-case.json /app/work/mini-result.json
```

### 1.3 示例输出（示例，节选；实际运行得到完整 result.json）

```json
{
  "case_id": "mini-example-001",
  "status": "success",
  "task": null,
  "output_contract": {"claims": "atomic claims with evidence", "status": "run status"},
  "paper": {"title": "Fictional Catalysis Note", "authors": ["A. Example"], "year": 2026, "doi": "10.0000/fictional.mini.001", "venue": "Fictional Journal", "version": "v1", "source_id": "urn:nanopub:source:fc309d747715"},
  "paragraphs": [{"id": "p1", "page": 1, "section": "Results", "text": "The Ni catalyst removed 88.5% of dye within 30 min. In contrast, the bare support removed only 21.0% under the same conditions."}],
  "claims": [
    {
      "claim_id": "C001",
      "nanopub_id": "urn:nanopub:claim:b7261e9e7d84",
      "text": "The Ni catalyst removed 88.5% of dye within 30 min",
      "subject": "The Ni catalyst",
      "relation": "decreases",
      "relation_group": "quantitative",
      "object": "88.5% of dye",
      "negation": false,
      "qualifiers": [],
      "evidence": {"snippet": "The Ni catalyst removed 88.5% of dye within 30 min", "paragraph_id": "p1", "page": 1, "section": "Results", "char_start": 0, "char_end": 50, "sentence_index": 0},
      "evidence_type": "direct",
      "confidence": {"level": "high", "basis": ["direct_evidence", "verbatim_evidence", "relation_mapped", "numeric_supported"]},
      "extraction_method": "heuristic-rules 3.8.0",
      "split_kind": "root",
      "subject_inherited": false,
      "checks": []
    },
    {
      "claim_id": "C002",
      "nanopub_id": "urn:nanopub:claim:e1e777d5cf40",
      "text": "In contrast, the bare support removed only 21.0% under the same conditions",
      "subject": "the bare support",
      "relation": "decreases",
      "relation_group": "quantitative",
      "object": "only 21.0%",
      "negation": false,
      "qualifiers": [{"type": "condition", "text": "the same conditions", "char_start": 101, "char_end": 126}],
      "evidence": {"snippet": "In contrast, the bare support removed only 21.0% under the same conditions", "paragraph_id": "p1", "page": 1, "section": "Results", "char_start": 52, "char_end": 126, "sentence_index": 1},
      "evidence_type": "direct",
      "confidence": {"level": "high", "basis": ["direct_evidence", "verbatim_evidence", "relation_mapped", "numeric_supported", "qualifiers:1"]},
      "extraction_method": "heuristic-rules 3.8.0",
      "split_kind": "root",
      "subject_inherited": false,
      "checks": []
    }
  ],
  "nanopublications": [
    {
      "id": "urn:nanopub:claim:b7261e9e7d84",
      "assertion": {"claim_id": "C001", "text": "The Ni catalyst removed 88.5% of dye within 30 min", "subject": "The Ni catalyst", "relation": "decreases", "relation_group": "quantitative", "object": "88.5% of dye", "negation": false, "qualifiers": []},
      "provenance": {
        "evidence": {"snippet": "The Ni catalyst removed 88.5% of dye within 30 min", "evidence_type": "direct", "locator": {"paragraph_id": "p1", "page": 1, "section": "Results", "char_start": 0, "char_end": 50, "sentence_index": 0}, "context_span": null},
        "source": {"source_id": "urn:nanopub:source:fc309d747715", "title": "Fictional Catalysis Note", "authors": ["A. Example"], "year": 2026, "venue": "Fictional Journal", "doi": "10.0000/fictional.mini.001", "version": "v1"}
      },
      "publication_info": {"created": null}
    }
  ],
  "uncertainties": [],
  "summary": {"paragraphs": 1, "sentences": 2, "raw_clauses": 2, "claims": 2, "duplicates_removed": 0, "direct": 2, "indirect": 0, "curated": 0, "restated": 0, "questions": 0, "answered": 0, "not_reported_questions": 0, "confidence": {"high": 2, "medium": 0, "low": 0}, "relations": {"decreases": 2}, "evidence_verbatim": 2},
  "questions": [],
  "answers": [],
  "confidence_summary": {"claims": {"high": 2, "medium": 0, "low": 0}, "answers": {"high": 0, "medium": 0, "low": 0}, "basis_counts": {"direct_evidence": 2, "numeric_supported": 2, "qualifiers": 1, "relation_mapped": 2, "verbatim_evidence": 2}, "note": "heuristic confidence levels, not calibrated probabilities", "method_version": "3.8.0"},
  "identifiers": {"source_id": "urn:nanopub:source:fc309d747715", "title": "Fictional Catalysis Note", "doi": "10.0000/fictional.mini.001", "url": null, "paper_identifier": null, "claim_ids": ["C001", "C002"], "nanopub_ids": ["urn:nanopub:claim:b7261e9e7d84", "urn:nanopub:claim:e1e777d5cf40"], "answer_ids": []},
  "change_log": [
    {"change_id": "CH001", "stage": "input", "action": "parse_input", "detail": "case_id=mini-example-001; paragraphs=1; raw_clauses=2; text_chars=127; skipped_materials=0"},
    {"change_id": "CH002", "stage": "extract", "action": "rule_extraction", "detail": "deterministic rules version=3.8.0; raw_clauses=2; kept=2"},
    {"change_id": "CH003", "stage": "contract", "action": "backfill_contract_fields", "detail": "2 contract field(s): 2 present; 0 backfilled as null"},
    {"change_id": "CH004", "stage": "answer", "action": "answer_questions", "detail": "questions=0; answered=0; not_reported=0"},
    {"change_id": "CH005", "stage": "export", "action": "write_result", "detail": "status=success; mode=rule-based-extraction; claims=2; nanopublications=2; evidence_verbatim=2; deterministic=true"}
  ],
  "run": {"skill": "reading-nanopubs", "version": "3.8.0", "command": null, "input": "/app/work/mini-case.json", "deterministic": true, "mode": "rule-based-extraction", "curated": false}
}
```

示例自检结果：`{"ok": true, "problems": [], "stats": {"claims": 2, "paragraphs": 1, "problems": 0, "status": "success"}}`（示例；`change_log` 为实际运行输出格式）。

### 1.4 带问题的示例（v3.8.0，虚构合成数据）

输入同上，仅增加 `"questions": ["How much dye did the Ni catalyst remove?", "Why was the bare support less active?", "What is the boiling point of mercury?"]` 并把第二句扩展为 `... under the same conditions because of its low surface area.`，运行 `run` 后新增字段的实测节选：

```json
{
  "questions": [
    {"question_id": "Q001", "question": "How much dye did the Ni catalyst remove?", "source": "explicit"},
    {"question_id": "Q002", "question": "Why was the bare support less active?", "source": "explicit"},
    {"question_id": "Q003", "question": "What is the boiling point of mercury?", "source": "explicit"}
  ],
  "answers": [
    {
      "answer_id": "A001", "question_id": "Q001", "status": "answered",
      "answer": "The Ni catalyst removed 88.5% of dye within 30 min.", "answer_type": "number",
      "evidence": [{"paragraph_id": "p1", "char_start": 0, "char_end": 51, "snippet": "The Ni catalyst removed 88.5% of dye within 30 min.", "claim_id": "C001", "linked_claim_ids": ["C001"]}],
      "matched_terms": ["catalyst", "dye", "ni", "remov"], "term_coverage": 1.0,
      "confidence": {"level": "high", "basis": ["verbatim_sentence", "term_coverage:100%", "answer_type:number", "linked_claims:1"]}
    },
    {
      "answer_id": "A002", "question_id": "Q002", "status": "answered",
      "answer": "In contrast, the bare support removed only 21.0% under the same conditions because of its low surface area.", "answer_type": "cause",
      "term_coverage": 0.6667,
      "confidence": {"level": "low", "basis": ["verbatim_sentence", "term_coverage:67%", "answer_type:cause", "linked_claims:1"]}
    },
    {
      "answer_id": "A003", "question_id": "Q003", "status": "not_reported", "answer": null, "answer_type": null, "evidence": [],
      "matched_terms": [], "term_coverage": 0.0,
      "confidence": {"level": "low", "basis": ["no_sentence_covers_question_terms"]}
    }
  ],
  "summary": {"claims": 2, "questions": 3, "answered": 2, "not_reported_questions": 1},
  "confidence_summary": {"claims": {"high": 2, "medium": 0, "low": 0}, "answers": {"high": 1, "medium": 0, "low": 2}, "method_version": "3.8.0"},
  "identifiers": {"source_id": "urn:nanopub:source:d8914d3eb63e", "claim_ids": ["C001", "C002"], "answer_ids": ["A001", "A002", "A003"]},
  "uncertainties": [{"uid": "U003", "code": "QUESTION_NOT_REPORTED", "severity": "info", "message": "question Q003 not answered from the text (term coverage 0.00): What is the boiling point of mercury?", "related_claim": null}]
}
```

（上例为实测节选，省略了同文件已有的 `paragraphs`、`claims` 等字段与两条 `SOURCE_FIELD_MISSING`(info)；A002 只匹配到 `bare`/`support` 两个词干，覆盖率 67%，因此置信度仅为 low——这是词面匹配的已知边界，不是语义推理。）

## 2. 人机协同策展流程（`candidates` → 编辑 → `curate` → `verify`）

当自动规则抽取的主语/宾语/关系不够准确，或需要补充规则漏掉的原子断言时，由 Agent 撰写候选（或人工编辑），本技能负责确定性绑定与校验。`candidates` 输出中的 `claims` 列表**本身即可直接保存为 `/app/work/curation.json`**，删除/改写不可信项后用 `curate --include-auto` 补回其余区间；`quote` 支持精确、规范化（大小写/弯引号/连字符/空白差异）与省略号（`...`/`…`，返回连续逐字切片，`matched=ellipsis`）三种绑定。

```bash
# 1) 给出可编辑候选（自动抽取的 claim 列表 + 段落原文）
python3 -B "$SKILL_DIR/scripts/nanopubs.py" candidates /input/case.json -o /app/work/candidates.json
# 2) Agent/人工在 /app/work/curation.json 中保留、修正、拆分或新增 claim（每条必须给出原文 quote；也可直接把 candidates.json 的 claims 列表另存为 curation.json 后编辑）
# 3) 绑定与导出；--include-auto 可把未与已策展证据重叠的自动候选补回
python3 -B "$SKILL_DIR/scripts/nanopubs.py" curate /input/case.json /app/work/curation.json -o /app/output/result.json --include-auto
# 4) 独立复核
python3 -B "$SKILL_DIR/scripts/nanopubs.py" verify /input/case.json /app/output/result.json
```

### 2.1 示例策展文件（节选，完整见 `assets/curation-example.json`）

```json
{
  "include_auto": false,
  "claims": [
    {
      "quote": "The ZnO-biochar composite (ZBC-3) removed 92.4% of methylene blue within 60 min under visible-light irradiation.",
      "text": "ZBC-3 removed 92.4% of methylene blue within 60 min under visible-light irradiation.",
      "subject": "ZnO-biochar composite (ZBC-3)",
      "relation": "decreases",
      "object": "methylene blue concentration",
      "qualifiers": ["within 60 min", "under visible-light irradiation"],
      "rationale": "restated atomically; numbers checked against the quote"
    },
    {
      "quote": "scavenging tests showed that superoxide radicals (·O2-) were the dominant reactive species",
      "subject": "Scavenging tests",
      "relation": "shows",
      "object": "superoxide radicals (·O2−)",
      "rationale": "ASCII hyphen and lowercase quote are normalized back to the published characters"
    }
  ]
}
```

### 2.2 示例输出摘要（示例；基于虚构 `assets/sample-case.json` 实测）

- `curate assets/sample-case.json assets/curation-example.json`：`status=success`，5 条 claim，`summary.curated=5`，`summary.restated=4`，`run.mode=curated-agent+deterministic-export`，`run.curated=true`；`verify` 返回 `ok=true, problems=[]`。
- 每条 claim 的 `curation` 字段记录绑定依据：`{"quote": "...", "matched": "exact|normalized|ellipsis", "paragraph_repaired": false, "relation_source": "provided|alias|auto|auto_fallback", "text_mode": "verbatim|composed|restated", "rationale": "..."}`。
- `change_log` 依次记录 `parse_input` → `bind_curated_claims`（含 provided/accepted/rejected/include_auto/auto_added 与拒绝项）→ `backfill_contract_fields` → `answer_questions` → `write_result`；若 `--include-auto` 补入候选则追加 `autofill_remaining_clauses`。
- 与自动抽取不同：`curation` 文本若是对证据片段的忠实重述（数字全部有支持、token 重叠 ≥ 0.5），检查项记 `CLAIM_RESTATED`(info) 而非 `CLAIM_NOT_VERBATIM`(warn)；`verify` 在 curated 模式下不再要求结果与规则重算逐条一致，而改用 `CURATION_QUOTE_MISMATCH`、`NANOPUB_ID_MISMATCH` 等完整性检查。
- 把 `candidates` 输出保存的 `claims` 列表直接作为策展文件回灌 `curate --include-auto`：14 条全部接受、0 拒绝、0 自动补入、`status=success`、`summary.curated=14`、`summary.restated=0`，`verify ok=true`（虚构 sample-case 实测）。

### 2.3 异常与降级示例（示例）

| 输入情况 | 行为 | 关键标记 |
|---|---|---|
| 策展项 quote 在段落中找不到 | 该项被拒绝，其余继续 | `ingestion.curation.rejected_items` 含 `quote_not_found`；uncertainty `CURATION_CLAIM_REJECTED`(warn)；`partial` |
| 策展项只有 `text` 且原文中找不到 | 同上，原因 `missing_quote` | `CURATION_CLAIM_REJECTED`(warn) |
| 指定的 `paragraph_id` 不对但 quote 唯一存在 | 自动在其它段落按 quote 定位修复 | `curation.paragraph_repaired=true`，检查 `PARAGRAPH_REPAIRED`(info) |
| 关系不在 17 词表（如 `boosts`） | 先查别名，再按线索表回退 | `relation_source=auto_fallback`，检查 `RELATION_AUTO_MAPPED`(info) |
| 声明的增减方向与文本线索相反 | 保留用户关系但显式警告 | 检查 `RELATION_CUE_CONFLICT`(warn) 与同名 uncertainty |
| 策展文件缺失、非法 JSON 或结构错误 | 退回确定性自动抽取，仍写诚实结果（status 至少 partial） | uncertainty `CURATION_INPUT_ERROR`(warn)，`run.mode=curation-fallback-auto`，`change_log` 含 `curation_fallback`，退出 0 |
| 输入/抽取失败 | 写诚实空结果并保留可用 case_id/paper/task/output_contract | `status=cannot_determine`，`INPUT_ERROR`/`INTERNAL_ERROR`，`change_log` 含 `fallback` 与 `honest_empty_result`，退出 0 |
