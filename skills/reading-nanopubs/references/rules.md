# 规则

关系（17）：causal causes/leads_to；quantitative increases/decreases/no_effect/enhances/inhibits/activates/has_value；comparative outperforms/equals/associated_with；descriptive contains/shows/indicates/states；epistemic suggests。

分句：句界识别缩写/小数/引号闭合/度符号（°C.）不误切；句内依次切分号、转折（whereas/however/in contrast）、并列（, and/but 或 and+主语/常见动词开头从句）、让步尾句（although/though→concessive）、推断尾句（suggesting/indicating/which…→inference）、因果（therefore/thus/leading to/because）；根句若为“引导从句, 主句”（while/although/because/when…）且两侧均有谓词则切为 subordinate+main，比较/条件引导短语（compared with/to、relative to、versus、when compared with、as shown in、according to、despite…）剥离为 lead 不单独成句。

主语继承：仅当子句以代词/所有格（it/they/its/their/his/her/he/she）或动词开头，且上一子句有主语时，用上一子句主语组合完整 claim.text（代词替换、所有格加 's、动词前加主语），标 subject_inherited 与 SUBJECT_INHERITED，context_span 记录上一子句片段/偏移/主语；其余 claim.text 等于逐字 snippet。

关系映射：取主句谓词及其后宾语短语；comparison lead + higher/greater/more/better/faster/stronger/superior/enhance/improve/outperform/surpass 等→outperforms；否定词保留 negation 且 did not lose/change/decrease 等→no_effect；remained stable/unchanged→no_effect；attributed to/due to/because of/owing to→causes 并抽原因对象；removed N% 等→decreases；数值有单位（含 ± 与 g-1/L-1/h-1 等）→has_value 并抽 `数值+单位`；谓词规则未命中时回退检查主句其余部分，仍无则推断句→suggests、因果句→causes、否则有数值 has_value、无则 states（RELATION_GENERIC）。推断/模糊（suggest/indicate/likely/may/might/could/reported/suggested 框架）标 evidence_type=indirect 并记 hedges；`It has been reported/suggested that…` 去框后主语从 that 从句起算。

证据与不确定性：最小逐字半开偏移（text[start:end]==snippet）；重复归一后记 duplicate_groups 与 DUPLICATE_CLAIM；数值冲突只标记 NUMERIC_CONFLICT/POSSIBLE_NUMERIC_CONFLICT 不裁决；REPORTED_GAP 表示显式不确定/未报告表述，含 not reported/not measured 等归 NOT_REPORTED，其余归 REPORTED_UNCERTAINTY；不猜测缺失值。置信度 high/medium/low 为启发式（具体关系且 direct 高，间接/模糊或让步尾句降级，句首带限定与低证据降级）。

检查代码：EMPTY_EVIDENCE(error),EVIDENCE_NOT_AT_OFFSETS(error),CLAIM_NOT_VERBATIM(warn；继承句按 context_span.subject 与 compose 规则复核),NUMBER_UNSUPPORTED(warn),RELATION_GENERIC(info),INFERENCE_INDIRECT(info),SUBJECT_INHERITED(info),OVERBROAD_CLAIM(info),EVIDENCE_TOO_LONG(info),HEDGE_PRESENT(info),REPORTED_GAP(info),DUPLICATE_CLAIM(info),NUMERIC_CONFLICT(info)；不确定性 NO_TEXT_MATERIAL,SOURCE_FIELD_MISSING(核心字段 warn、可选字段 info),MATERIAL_SKIPPED,MATERIAL_TRUNCATED,NEEDS_TEXT_EXTRACTION,LONG_PARAGRAPH_SPLIT,INPUT_ERROR,INTERNAL_ERROR,NOT_REPORTED,REPORTED_UNCERTAINTY,POSSIBLE_NUMERIC_CONFLICT。verify 的 problems(code/detail) 核对 schema、计数、偏移、重算、summary、契约与 nanopub，发现问题退出 1。

资源护栏：单段 8000 字符切分、总文本预算 60000 字符（超出 MATERIAL_TRUNCATED）、单句从句最多 128 次切分、claims 上限 400、result.json ≤198000 字节（超出按顺序保留前缀并记 CLAIM_LIMIT_REACHED，status=partial）；stdout 超过 120KB 时写 /app/work/result.json 并打印摘要；句界识别中 30 min./25 C. 等在下一句大写开头时正确切分，e.g./Fig./et al./vs. 等仍不误切。
