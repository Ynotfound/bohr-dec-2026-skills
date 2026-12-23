# reading-nanopubs 提交说明

## 好任务
论文阅读常把整段话当结论，难逐条核对原文与数值。本技能把论文拆成原子声明，绑定逐字证据偏移并导出结构化纳米出版物；离线可复现，不依赖网络。

## 好作品
- 仅 Python 3 标准库，三脚本 nano_io/nano_core/nanopubs 任意目录离线运行；SKILL.md 写明 Harbor 契约、零参数命令、输入/契约兼容、降级与自检；references 含契约与规则，assets 为虚构样例。
- 子命令 inspect/prepare/run/verify/compare/demo，17 个受控关系；支持多文本键/页面、外部 txt/html/json/csv/pdf、JSON Schema/文本契约回填、超长段迭代切分。
- 零参数 run 读 /input/case.json 写 /app/output/result.json；输入缺失、非法 JSON、内部异常均写完整 fallback（cannot_determine、INPUT_ERROR/INTERNAL_ERROR、ingestion.fallback=true，退出 0）；verify 重算核对 schema、偏移、计数、契约与 nanopub。

## 好效果
自造样例，不代表官方评分。
- 单元测试 32 项全过（tests/test_reading_nanopubs_skill.py），新增覆盖契约回填、字符串段落/分页、外部材料与 PDF、超长段切分、缺字段诚实性、零参数运行与异常 fallback。
- 虚构样例 demo：Skill 12 条原子声明（基线 4 条）；atomic_ratio 1.0 对 0.0；median_evidence_ratio 0.2824 对 1.0；evidence_verbatim_ratio 1.0；source_completeness_ratio 1.0；qualifier_bearing_ratio 0.6667 对 0.0；verify_ok 与 gold_match 均为 true。
- 三脚本 57,484 字节；作品 11 个文本文件合计不足 70KB（上限 2MB）；重复运行逐字节一致。
