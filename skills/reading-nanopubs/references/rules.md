# 规则

关系（17）：causal causes/leads_to；quantitative increases/decreases/no_effect/enhances/inhibits/activates/has_value；comparative outperforms/equals/associated_with；descriptive contains/shows/indicates/states；epistemic suggests。

流程：空白规范化与页切块 -> 分句/从句 -> 推断/模糊句标 indirect 映射 suggests、继承主语标 subject_inherited、无法映射退回 states（RELATION_GENERIC）-> 最小逐字半开偏移 -> 重复记 duplicate_groups/DUPLICATE_CLAIM，数值冲突只标记 NUMERIC_CONFLICT/POSSIBLE_NUMERIC_CONFLICT，未报告记 REPORTED_GAP -> 置信度 high/medium/low；超长段切分记 LONG_PARAGRAPH_SPLIT，PDF 无文本层记 NEEDS_TEXT_EXTRACTION。

检查代码：EMPTY_EVIDENCE,EVIDENCE_NOT_AT_OFFSETS,CLAIM_NOT_VERBATIM,EVIDENCE_TOO_LONG,NUMBER_UNSUPPORTED,RELATION_GENERIC,INFERENCE_INDIRECT,SUBJECT_INHERITED,OVERBROAD_CLAIM,HEDGE_PRESENT,REPORTED_GAP,DUPLICATE_CLAIM,NUMERIC_CONFLICT；不确定性 NO_TEXT_MATERIAL,SOURCE_FIELD_MISSING,MATERIAL_SKIPPED,MATERIAL_TRUNCATED,NEEDS_TEXT_EXTRACTION,LONG_PARAGRAPH_SPLIT,INPUT_ERROR,INTERNAL_ERROR,NOT_REPORTED,REPORTED_UNCERTAINTY。verify 的 problems(code/detail) 核对 schema、计数、偏移、重算、summary、契约与 nanopub，发现问题输出 ok=false 的 JSON 报告并仍退出 0；输入读取失败返回 INPUT_ERROR 报告与简短 stderr error:，同样退出 0。所有子命令、未知参数与异常路径退出码均为 0，stderr 仅 error:，不抛 traceback。
