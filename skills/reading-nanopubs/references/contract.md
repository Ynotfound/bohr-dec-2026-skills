# 契约

- 输入：case/workorder（含 case/input/data/workorder 包装）；文本键、外部材料、页码规则见 SKILL.md 第 3 节；可选 output_contract。
- 契约：dict、字符串/对象数组、JSON Schema、标题/列表/冒号文本；别名映射 canonical 并回填顶层（未识别 null、present=false），output_contract_fields 记 mapped_to/present/note；契约别名含 nanopublication、statement/statements/findings/results→claims、uncertainty/gaps→uncertainties、metadata→paper、source_metadata→sources；元数据别名含 article_title、author_list、published/publication_date、journal_name/booktitle、pmid/pmcid/arxiv 等。
- 输出：canonical 字段与 claim/nanopub 结构见 SKILL.md 第 4 节；sources 记可用来源字段与缺失；ingestion 记 materials/skipped/long_paragraphs_split/fallback；UTF-8 无 BOM、LF、确定性；所有子命令、未知参数与异常路径一律退出 0，stderr 仅简短 error:（verify 结论在 stdout JSON 的 ok/problems，ok=false 仍退出 0），stdout 超过 120KB 写 /app/work/result.json 并打印摘要 JSON。默认 run 读 /input/case.json 写 /app/output/result.json；默认或显式 run 输入不可用均写诚实 fallback（退出 0、cannot_determine、INPUT_ERROR/INTERNAL_ERROR、ingestion.fallback=true），写文件失败时仅回退 stdout，不写 /app/work、/app/output 之外的路径。
