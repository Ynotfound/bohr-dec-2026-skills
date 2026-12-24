# 契约

- 输入：case/workorder（含 case/input/data/workorder 包装）；文本键、元数据别名、外部材料、页码规则见 SKILL.md 第 3 节；可选 output_contract。
- 契约：dict、字符串/对象数组、JSON Schema、标题/列表/冒号文本；别名映射 canonical 并回填顶层（未识别 null、present=false），output_contract_fields 记 mapped_to/present/note。
- 输出：canonical 字段与 claim/nanopub 结构见 SKILL.md 第 4 节；claim.text 为逐字 snippet，或在 subject_inherited=true 时由 context_span.subject 与 snippet 按 compose 规则组合（代词替换/所有格加 's/动词前加主语），context_span 含 snippet/char_start/char_end/subject，可由 verify 重算复核；qualifiers（condition/temperature/duration/sample_size/comparison/cause）带段内绝对偏移且 text[start:end]==text。
- sources 记可用来源字段与缺失；缺失核心字段 title/authors/year 为 warn 并使 status=partial，缺失可选 doi/venue/version/url/identifier 为 info 不降级。ingestion 记 materials/skipped/long_paragraphs_split/fallback；UTF-8 无 BOM、LF、确定性；退出码 0/1/2。默认 run 读 /input/case.json 写 /app/output/result.json，不可用仍写诚实 fallback（退出 0、cannot_determine、INPUT_ERROR/INTERNAL_ERROR、ingestion.fallback=true）。
- 护栏与预算：ingestion.text_chars 记录保留文本字符数（≤60000）；文本截断记 MATERIAL_TRUNCATED，claims 截断记 CLAIM_LIMIT_REACHED(warn, status=partial)且 summary.raw_clauses 保留原始子句数；result.json 序列化 ≤198000 字节；stdout 超 120KB 改写入 /app/work/result.json 并打印 JSON 摘要；verify 重算使用相同确定性截断规则。
