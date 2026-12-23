# 抽取与检查规则

## 关系词表（17）
causal: causes, leads_to
quantitative: increases, decreases, no_effect, enhances, inhibits, activates, has_value
comparative: outperforms, equals, associated_with
descriptive: contains, shows, indicates, states
epistemic: suggests

## 流程
1. 规范化空白，保留段落 ID、页码、章节。
2. 分句并识别推断：推断句标 indirect，映射 suggests；继承主语标 subject_inherited。
3. 绑定最小逐字片段与 char_start/char_end，禁止改写、空证据、超长证据。
4. 无法映射时退回 states 并记 RELATION_GENERIC；重复记 duplicate_groups 与
   DUPLICATE_CLAIM；未报告/不确定内容记 REPORTED_GAP。
5. 置信度按证据直接性、关系映射与限定词分为 high/medium/low。

## 检查代码
EMPTY_EVIDENCE, EVIDENCE_NOT_AT_OFFSETS, CLAIM_NOT_VERBATIM, EVIDENCE_TOO_LONG,
EVIDENCE_ROUNDTRIP_FAILED, NUMBER_UNSUPPORTED, RELATION_GENERIC,
INFERENCE_INDIRECT, SUBJECT_INHERITED, OVERBROAD_CLAIM, HEDGE_PRESENT,
REPORTED_GAP, NUMERIC_CONFLICT, POSSIBLE_NUMERIC_CONFLICT, DUPLICATE_CLAIM

## verify 代码
NOT_AN_OBJECT, SCHEMA_MISSING_FIELD, SCHEMA_TYPE, CASE_ID_MISMATCH, BAD_STATUS,
COUNT_MISMATCH, DUPLICATE_ID, RELATION_NOT_IN_VOCAB, EVIDENCE_PARAGRAPH_UNKNOWN,
EVIDENCE_OFFSETS_OUT_OF_RANGE, EVIDENCE_ROUNDTRIP_FAILED, EMPTY_EVIDENCE,
PARAGRAPH_DRIFT, RECOMPUTE_DRIFT, SUMMARY_MISMATCH, CONTRACT_FIELDS_MISSING,
NANOPUB_LINK_MISMATCH
