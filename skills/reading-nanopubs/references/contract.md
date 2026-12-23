# 契约

- 输入：case/workorder（含 case/input/data/workorder 包装）；文本键、外部材料、页码规则见 SKILL.md 第 3 节；可选 output_contract。
- 契约：dict、字符串/对象数组、JSON Schema、标题/列表/冒号文本；别名映射 canonical 并回填顶层（未识别 null、present=false），output_contract_fields 记 mapped_to/present/note。
- 输出：canonical 字段与 claim/nanopub 结构见 SKILL.md 第 4 节；sources 记可用来源字段与缺失；ingestion 记 materials/skipped/long_paragraphs_split/fallback；UTF-8 无 BOM、LF、确定性；退出码 0/1/2。默认 run 读 /input/case.json 写 /app/output/result.json，不可用仍写诚实 fallback（退出 0、cannot_determine、INPUT_ERROR/INTERNAL_ERROR、ingestion.fallback=true）。
