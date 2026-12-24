# 基准与基线对比（benchmark）

## 1. 目的与资产
- 目的：把“20 条断言样例和题集”固化为可复现的回归基准，并给出与朴素基线的公平对比方法，用于说明使用增益而非仅展示单个演示输出。
- `assets/benchmark-case.json`：虚构论文（`case_id=bench-nanopub-001`，6 段，含复合句、主语继承、推断、模糊、未报告、重复、数值冲突、多种 qualifiers）。所有作者、数值、DOI 均为虚构。
- `assets/benchmark-expected.json`：`benchmark_id=reading-nanopubs-benchmark-v1`，含 20 条 gold claim 投影（`text, subject, relation, object, negation, evidence_type, snippet, char_start, char_end`）与 11 个题目的期望答案，以及每个题目的英文定义 `question_definitions`。
- gold 来源：本技能 3.5.0 规则输出的逐条人工审阅快照（`gold_source` 字段已注明），用于回归与增益对照，不是独立人工标注金标准；不含官方用例或官方评分。3.6.0 规则扩展（degrade/adsorb 等 decrease 线索、因果最早命中、被动 by 宾语、副词链跳过）与 3.7.0 规则扩展（非限制性定语从句改写、lead 短语、无动词句不再重复主语、`_VB`/不规则动词补全、decreases 增 capture/trap/consume/kill/disinfect/sterilize、suggests 增 infer/deduce）均不改变下列 20 条 gold 与 11 题期望，仅扩充对其它句式的覆盖；3.8.0 修正被动因果方向（"was attributed to …" → 原因作主语、结果作宾语），同步更新第 4 条 gold 的 subject/object（`sintering of Fe nanoparticles` → `the improved capacity`），20 条 gold、11 题答案与各项指标不变（benchmark-expected.json 中 uncertainty_count 为 5，本文件已同步为 5）；单元测试 `test_extraction_rule_improvements_v36`、`test_v37_extraction_heuristics` 与 `V38TaskAndDirectionTests` 守护。

## 2. 运行方式
```bash
python3 -B "$SKILL_DIR/scripts/nanopubs.py" benchmark
python3 -B "$SKILL_DIR/scripts/nanopubs.py" benchmark -o /app/work/benchmark-report.json
python3 -B "$SKILL_DIR/scripts/nanopubs.py" demo /app/work/demo-empty-dir
```
`benchmark` 输出 JSON：`benchmark, fictional, note, case_id, status, verify_ok, gold_total, gold_matches, gold_match, questions_total, questions_passed, questions_mismatch, skill_metrics, naive_metrics, deltas`。两次运行 stdout 逐字节一致（测试已断言）。

## 3. 题集（11 题，键与期望答案）
| 问题键 | 含义 | 期望（v3.8.0 实测，与 v3.5.0–3.7.0 相同） |
|---|---|---|
| indirect_claims | 推断/模糊证据类型的 claim 列表 | 2 条 |
| negated_claims | 含否定的 claim 列表 | 2 条 |
| not_reported_claims | 命中 NOT_REPORTED 的 claim 列表 | 1 条（长期稳定性尚未报道） |
| reported_uncertainty_claims | 命中 REPORTED_UNCERTAINTY 的 claim 列表 | 1 条（长期稳定性仍不确定） |
| duplicate_kept | 重复组保留的 claim id | `["C010"]` |
| duplicate_removed | 去除的重复条数 | `1` |
| numeric_conflict_claims | 标 NUMERIC_CONFLICT 的 claim 列表（不裁决） | 2 条（132.4 m2/g 对 141.8 m2/g） |
| no_effect_claims | 关系为 no_effect 的 claim 列表 | 2 条 |
| relation_counts | 各受控关系计数 | 12 个关系：causes1, contains1, decreases3, has_value3, increases2, indicates1, inhibits1, no_effect2, outperforms1, shows1, states3, suggests1 |
| qualifier_types | 出现的 qualifier 类型集合 | 6 类：cause, condition, context, dose_or_concentration, ph, sample_size |
| evidence_verbatim_all | 所有证据偏移回读通过 | `true` |

## 4. 指标定义（`gv`）
- `claims_total`：输出 claim 数。
- `atomic_claims` / `atomic_ratio`：`len(text) <= 220` 字符的 claim 数及占比（反对“整段当一条”）。
- `mapped_relation_ratio`：关系不属于 descriptive 组（states 等兜底）的占比。
- `direct_evidence_ratio`：`evidence_type == "direct"` 的占比。
- `median_evidence_len` / `median_evidence_ratio`：证据片段长度中位数，以及 `len(snippet)/len(paragraph)` 的中位数（越小说明证据越聚焦）。
- `evidence_verbatim_ratio`：`paragraph.text[start:end] == snippet` 成立的占比。
- `locator_valid_ratio`：偏移在段落范围内且非空的占比。
- `qualifier_bearing_ratio`：带至少一个 qualifier 的 claim 占比。
- `numeric_claims` / `numeric_support_ratio`：含数值 claim 数，以及所有数值 token 均出现在证据片段中的占比。
- `source_completeness_ratio`：sources 中 title/authors/year/venue/doi 五字段非空比例。
- `uncertainty_count`：`uncertainties` 条数。
- `deltas`：`skill_metrics - naive_metrics`（逐指标相减）。

## 5. 公平基线方法
- 基线（naive）：同一输入、同一段落规范化后，每段输出 1 条 claim（整段文本、`relation=states`、无 qualifier、无拆分、无重复合并、无不确定性）；同样计算逐字偏移并接受与 skill 完全相同的偏移/回读校验。
- 公平性约定：两者使用同一输入、同一规范化文本、同一偏移校验函数 `gv` 与同一来源元数据评分；不针对基线删改输入或放宽校验；同时报告对基线不利的指标（如 `direct_evidence_ratio` 基线为 1.0，skill 因标记 indirect 而略低，`deltas` 中如实给出负值）。
- 局限：该基线是技能内置的最朴素“整段一条”方法，用于量化“拆分/偏移聚焦/关系映射/qualifier/不确定性”的增益；不是与其他技能、LLM 或人工的横向评测。

## 6. 实测结果（v3.8.0，虚构数据）
基准 `benchmark`：

| 指标 | skill | naive | delta |
|---|---|---|---|
| claims_total | 20 | 6 | +14 |
| atomic_ratio | 1.0 | 0.3333 | +0.6667 |
| median_evidence_ratio | 0.234 | 1.0 | -0.766 |
| evidence_verbatim_ratio | 1.0 | 1.0 | 0.0 |
| locator_valid_ratio | 1.0 | 1.0 | 0.0 |
| mapped_relation_ratio | 0.7 | 0.0 | +0.7 |
| qualifier_bearing_ratio | 0.6 | 0.0 | +0.6 |
| direct_evidence_ratio | 0.9 | 1.0 | -0.1 |
| numeric_claims | 11 | 5 | +6 |
| numeric_support_ratio | 1.0 | 1.0 | 0.0 |
| source_completeness_ratio | 1.0 | 1.0 | 0.0 |
| uncertainty_count | 5 | 0 | +5 |

`benchmark` 结论：`status=success`、`verify_ok=true`、`gold_match=true`（20/20）、`questions_passed=11/11`、`questions_mismatch=[]`。

演示样例 `demo`（14 条 gold claim）：

| 指标 | skill | naive |
|---|---|---|
| claims_total | 14 | 4 |
| atomic_ratio | 1.0 | 0.0 |
| median_evidence_len | 70.0 | 278.0 |
| median_evidence_ratio | 0.2307 | 1.0 |
| evidence_verbatim_ratio | 1.0 | 1.0 |
| mapped_relation_ratio | 0.7143 | 0.0 |
| qualifier_bearing_ratio | 0.7143 | 0.0 |
| direct_evidence_ratio | 0.8571 | 1.0 |
| source_completeness_ratio | 1.0 | 1.0 |
| uncertainty_count | 5 | 0 |

`demo` 结论：`claims=14`、`gold_match=true`、`verify_ok=true`；`verify` 独立复核 14 条 0 问题。

### 6.1 人机协同策展实测（虚构数据）

| 检查 | 结果 |
|---|---|
| `candidates assets/sample-case.json` | 4 段、14 条候选，含 quote/偏移/关系/qualifier 建议 |
| `curate assets/sample-case.json assets/curation-example.json` | `status=success`、claims=5、`summary.curated=5`、`summary.restated=4`、warnings=0、`run.mode=curated-agent+deterministic-export`、`run.curated=true` |
| 上述结果 `verify` | `ok=true`、`problems=[]` |
| 5 条策展绑定明细 | 精确匹配 4 条 + 规范化匹配 1 条（ASCII 连字符/小写 quote 回填原文 `·O2−`）；重述 4 条（`CLAIM_RESTATED`(info)，数字全部有证据支持）；组合继承 1 条（`SUBJECT_INHERITED`(info)）；qualifier 共 3 个（duration 1、condition 2） |
| `curate --include-auto`（另有 5 项含 2 项无效的策展文件，虚构测试输入） | 3 项接受、2 项拒绝（`quote_not_found`/`missing_quote`），补入 11 条自动候选，去重后 14 条 claim，`status=partial`，`RELATION_CUE_CONFLICT`(warn) 1 条，`verify ok=true` |
| `candidates` 输出直接作为策展文件回灌 `curate --include-auto` | `provided=14, accepted=14, rejected=0, auto_added=0`，`status=success`，`summary.curated=14`、`summary.restated=0`，`verify ok=true` |
| 省略号 quote（如 `The removal efficiency increased ... from 0.2 to 1.0 g/L`） | `matched=ellipsis`，`snippet` 为首段至末段的连续原文切片，`verify ok=true` |
| `change_log` 确定性 | 相同输入两次运行逐字节一致；`verify` 校验形状，篡改/删除条目报 `CHANGE_LOG_INVALID`，`sources[0].source_id` 与 `paper.source_id` 不一致报 `SOURCE_ID_MISMATCH` |
| 策展文件非法 JSON | 回退自动抽取，`CURATION_INPUT_ERROR`(warn)，`run.mode=curation-fallback-auto`，`change_log` 含 `curation_fallback`，claims=14，`status=partial`，退出 0 |
| 篡改校验 | 修改 claim.text 与 curation.quote 后 `verify` 报告 `CURATION_QUOTE_MISMATCH`、`NANOPUB_ID_MISMATCH`、`NANOPUB_ASSERTION_MISMATCH`（`ok=false`） |

## 7. 复现与扩展
- 复现：`python3 -B scripts/nanopubs.py benchmark`；单元测试 `BenchmarkTests` 断言 gold 结构、20/20、11/11、确定性与报告一致；`CurationWorkflowTests` 断言候选输出、精确/规范化绑定、重述与数值支持、拒绝与回退、`--include-auto` 合并去重、curated `verify` 与篡改检测、CLI 退出 0；`V37PdfTests`/`V37QaTests` 为 v3.7.0 新逻辑的合成样例回归（下文 6.2）；`V38TaskAndDirectionTests` 守护 v3.8.0 的同目录 `task.md`/`task.txt` 兜底与来源优先级、问题行过滤与清洗、嵌套显式问题查找、被动因果方向交换（含 `verify` 回读一致）。
- 扩展：新增虚构段落 → 审阅生成 claim → 用 `gproj`/`gans` 生成新 gold 快照并递增 `benchmark_id` → 更新题集定义与测试数字；不得静默手改 gold 而不改版本/测试。策展示例变更时同步更新 `assets/curation-example.json`、`CurationWorkflowTests` 与本页数字。
