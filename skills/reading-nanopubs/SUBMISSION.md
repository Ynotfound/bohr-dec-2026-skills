# reading-nanopubs 提交说明

## 好任务
论文阅读常把整段话当成结论，难以逐条核对原文、数值与推断。本技能把论文段落拆成原子声明，绑定逐字证据偏移并导出结构化纳米出版物（assertion / provenance / publication_info），同时给出自检、与朴素基线的对比、20 条断言基准题集、字段字典、抽取规则与适用边界；离线可复现，不依赖网络或模型调用。

## 好作品
- **实现**：仅 Python 3.8+ 标准库，三脚本 `nano_io.py` / `nano_core.py` / `nanopubs.py`（版本 3.4.0），离线确定性，任意目录可运行；`SKILL.md` 写明沙箱路径、零参数命令、输入/契约兼容、降级与自检；`references/` 提供 contract、rules、schema（字段字典）、limits（适用边界与维护）、benchmark（基准与基线方法）；`assets/` 为虚构样例与基准。
- **核心质量**：复合句拆分（分号/并列/对比/让步/推断/因果，英文缩写与单位保护，中文标点与线索）；主语继承（`composed_subject_inheritance`）；否定与模糊词、证据类型 direct/indirect；17 项受控关系与 5 组映射；最小逐字证据片段与半开偏移 `text[start:end]==snippet`；qualifier 类型与不变量；重复组与数值冲突只标记不裁决；未报告 vs 不确定分流；置信度等级与 `basis` 依据；Nanopublication 三件套结构；来源元数据与缺失字段。
- **自检强化**：`verify` 重算 schema、case_id、计数、偏移、契约、summary、证据回读，并新增 nanopub 字段/assertion/provenance/source_id 一致性、relation_group、置信度依据、qualifier 偏移、evidence_index 回读检查（`NANOPUB_*`、`RELATION_GROUP_MISMATCH`、`CONFIDENCE_BASIS_MISSING`、`QUALIFIER_OFFSETS_INVALID`、`EVIDENCE_INDEX_ROUNDTRIP_FAILED` 等）；问题最多列 80 条；发现错误仍退出 0。
- **使用增益证据**：`benchmark` 固定 20 条断言 + 11 题题集（推断/否定/未报告/不确定/重复/数值冲突/no_effect/关系计数/qualifier 类型/逐字回读），与内置朴素基线（整段一条）在同一输入、同一偏移校验、同一指标下对比；`demo` 为 14 条虚构样例全套产物；`compare` 可对任意输入复算对比。
- **可靠性与鲁棒性**：所有子命令、未知参数、缺失/非法输入、非 UTF-8、demo 非空目录与内部异常一律退出 0，仅 stderr 单行 `error:`（无 traceback）；失败也写诚实 fallback（保留 case_id 与 output_contract 全部字段及类型，`cannot_determine`、`INPUT_ERROR`/`INTERNAL_ERROR`）；最小兜底 `gff`；stdout 超 120KB 写 `/app/work/result.json` 并打印摘要；文本预算 60,000 字符/4,000 段、超长段按句切分、最多 400 条 claim、结果上限 1.2MB 二分截断并显式标记；PDF 标准库解析（500 流/2MB）+ 可选 `pdftotext` 后备（25 秒超时），扫描件无文本层记 `NEEDS_TEXT_EXTRACTION` 不编造；兼容元数据/文本键/契约别名与外部材料（txt/md/rst/tex/html/json/csv/tsv/pdf）。
- **代码仓库**：`GITHUB_URL.txt` 指向 `https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/reading-nanopubs`。

## 好效果
以下为自造虚构样例与本地实测，不代表真实论文、官方用例或官方评分。
- **单元测试**：52 项全过（`tests/test_reading_nanopubs_skill.py`），覆盖分句/从句/主语继承/推断/否定/模糊/关系词表/qualifier/置信度/重复/数值冲突/证据回读/契约与别名/外部材料与 PDF/超长与上限/全路径退出 0/stdout 摘要/benchmark/verify 深度篡改/中文支持/PDF 助手/文档与包体限制。
- **demo（虚构，14 条）**：skill 14 条 claim（naive 4 条）；atomic_ratio 1.0 对 0.0；median_evidence_ratio 0.2307 对 1.0；evidence_verbatim_ratio 1.0；mapped_relation_ratio 0.7143 对 0.0；qualifier_bearing_ratio 0.7143 对 0.0；source_completeness_ratio 1.0；uncertainty_count 4 对 0；`verify` 独立复核 14 条 0 问题；gold_match=true。
- **benchmark（虚构，20 条断言 + 11 题）**：gold 20/20、questions 11/11、`verify_ok=true`、`status=success`；skill 20 条 claim（naive 6 条）；atomic_ratio 1.0 对 0.3333；median_evidence_ratio 0.234 对 1.0；mapped_relation_ratio 0.7 对 0.0；qualifier_bearing_ratio 0.6 对 0.0；evidence_verbatim_ratio 1.0；source_completeness_ratio 1.0；uncertainty_count 4 对 0；两次运行输出逐字节一致。
- **包体**：16 个文本文件，合计约 148 KB（上限 50 文件/2MB、单文件 ≤500KB），无二进制、无 `__pycache__`。
- **诚实限制**：gold 为本版本规则输出的人工审阅快照，用于回归与增益对照而非独立金标准；基线为内置朴素方法，并非与其他技能或模型的横向评测；抽取为启发式规则（中文较粗、主语继承/否定作用域有限）；PDF 仅文本层（OCR 由外部工具完成后可作为 paragraphs 输入）；超限输入会显式截断并标记。详见 `references/limits.md` 与 `references/benchmark.md`。
