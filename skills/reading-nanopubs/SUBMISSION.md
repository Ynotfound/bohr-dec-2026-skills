# reading-nanopubs 提交说明

## 好任务
论文阅读常把整段话当结论，难逐条核对原文与数值。本技能把论文拆成原子声明，绑定逐字证据偏移并导出结构化纳米出版物；离线可复现，不依赖网络。

## 好作品
- 仅 Python 3 标准库，三脚本 nano_io/nano_core/nanopubs 任意目录离线运行；SKILL.md 写明 Harbor 契约、零参数命令、输入/契约兼容、降级与自检；references 含契约与规则，assets 为虚构样例。
- 以 v3（唯一正常出分的版本）为基线回退，保留其抽取与输出形态；在其上只做退出码与异常路径加固：所有子命令（inspect/prepare/run/verify/compare/demo）、未知参数、缺失/非法输入、demo 非空目录与内部异常一律退出 0，stderr 只给简短 `error:`（无 traceback）；verify 发现篡改或重算漂移时输出 ok=false 的 JSON 报告并仍退出 0；显式与默认 run 读取失败均写诚实 fallback（cannot_determine、INPUT_ERROR/INTERNAL_ERROR、ingestion.fallback=true）；新增最小兜底 gff 与 120KB stdout 上限（超出写 /app/work/result.json 并打印摘要），不再写 /app/work、/app/output 之外的相对路径。
- 兼容小修：元数据别名（article_title/author_list/published/publication_date/journal_name/booktitle/pmid 等）、文本键别名（article_text/body_text/main_text/text_blocks/abstracts）、契约别名（nanopublication、statement/statements/findings/results→claims、uncertainty/gaps→uncertainties、metadata→paper、source_metadata→sources）与 PDF 流数量/字节上限（500 流/2MB）。
- 零参数 run 读 /input/case.json 写 /app/output/result.json；verify 重算核对 schema、偏移、计数、契约与 nanopub。

## 好效果
自造样例，不代表官方评分。
- 单元测试 37 项全过（tests/test_reading_nanopubs_skill.py），新增覆盖 CLI 全路径退出 0、未知参数/缺失输入、verify 输入错误 JSON 报告、120KB stdout 摘要、元数据/契约/文本键别名与 PDF 流上限；保留契约回填、字符串段落/分页、外部材料与 PDF、超长段切分、缺字段诚实性、零参数运行与异常 fallback。
- 虚构样例 demo：Skill 12 条原子声明（基线 4 条）；atomic_ratio 1.0 对 0.0；median_evidence_ratio 0.2824 对 1.0；evidence_verbatim_ratio 1.0；source_completeness_ratio 1.0；qualifier_bearing_ratio 0.6667 对 0.0；mapped_relation_ratio 0.75；verify_ok 与 gold_match 均为 true。
- 三脚本 61,372 字节；作品 11 个文本文件合计 76,587 字节（上限 2MB）；重复运行逐字节一致。
