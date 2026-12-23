# 输入输出契约

## 输入
- case.json：case_id、paper（title/authors/year/doi/venue/version 可选）、材料字段
  paragraphs/passages/blocks/纯文本/文件、可选 output_contract。
- 页码来自 page 或页标记（Page N、[page N]、--- page N ---）。
- 工作单：case_id、task、paper、paragraphs（id/page/section/text）、
  output_contract、ingestion_uncertainties、preserved。

## result.json
case_id, status（success|partial|cannot_determine|failed）, task, paper, paragraphs,
claims, nanopublications, evidence_index, sources, duplicate_groups, uncertainties,
checks, summary, output_contract_fields, ingestion, run。

## 记录
- claim：claim_id, nanopub_id, text, subject, relation, relation_group, object,
  negation, qualifiers, evidence{snippet,paragraph_id,page,section,char_start,
  char_end,sentence_index}, evidence_type, hedges, split_kind, subject_inherited,
  confidence{level,basis}, checks, extraction_method。
- nanopublication：id, assertion, provenance, publication_info（created=null）,
  confidence, checks。
- evidence_index：snippet、偏移与 verbatim 标记。
- output_contract_fields：mapped_to、present。

## 约定
- UTF-8 无 BOM、LF 换行、无随机或时间依赖；退出码 0 成功、1 verify 失败、2 输入
  或用法错误。
