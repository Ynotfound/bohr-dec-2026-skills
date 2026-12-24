---
name: reading-nanopubs
description: "从论文材料抽取原子化声明、逐字证据偏移与可验证纳米出版物；兼容多输入与输出契约，离线运行、自检与诚实降级。"
---

# reading-nanopubs

仅用 Python 3 标准库，离线确定性：将论文转为逐字可核对的原子 claim、证据索引与 Nanopublication；失败也留诚实 `result.json`，禁止编造。

## 1. Harbor 约定
- `SKILL_DIR` 为加载目录（官方 `/skills/weekly-skill`）；`python3 -B "$SKILL_DIR/scripts/nanopubs.py" ...` 任意目录可运行。先读 `/input/case.json` 与 `task.md`；有 `environment/resources.yaml` 时按相对路径查 `/input/environment/`；`/input` 只读。
- 草稿 `/app/work`，结果 `/app/output/result.json`；先存诚实 `partial`/`cannot_determine` 再迭代。保留 `case_id` 与 `output_contract` 全部字段及类型，冲突时契约优先；禁止预制答案或虚构内容。

## 2. 命令（零参数优先）
```bash
export SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
mkdir -p /app/work /app/output
python3 -B "$SKILL_DIR/scripts/nanopubs.py" run
```
子命令 inspect/prepare/run/verify/compare/demo；省略或仅 `--input/--output` 即 `run`。无参数或输入 `/input/case.json` 写 `/app/output/result.json`，否则打印 stdout；`prepare -o` 存工作单；`verify` 退出码 0/1/2；`demo` 用虚构样例且目录须空。 结果文件可能较大：不要整文件 cat/读取进上下文，用 `verify` 看统计或只读取 `summary`/少量 claim；stdout 超过 120KB 时自动写入 `/app/work/result.json` 并只打印摘要。

## 3. 输入兼容
- 支持 case/workorder 及 case/input/data 包装；paragraphs 可为字符串或对象数组。文本键：paragraphs、passages、blocks、materials、pages、page_texts、sections、documents、corpus、chunks、article/article_text/body_text/main_text/text_blocks/abstracts、full_text/text/body/abstract_text/abstract；页码来自 page、form feed 或 `Page N`/`[page N]`/`--- page N ---`。
- 元数据别名归一：article_title→title、author_list→authors、published_year/publication_date/published→year、journal_name/publication_title→venue、pmid/pmcid/arxiv→identifier。核心字段 title/authors/year 缺失记 warn 并使 status=partial；可选字段 doi/venue/version/url/identifier 缺失仅记 info，不影响 status。
- 外部材料 files/materials_files/corpus_files/attachments/resources 及 path/file/filename，相对路径查 case 目录、`environment/`、当前目录；支持 txt/md/rst/tex、html、json、csv/tsv、pdf，PDF 标准库尽力抽取，失败记 `NEEDS_TEXT_EXTRACTION`。超长段迭代切分记 `LONG_PARAGRAPH_SPLIT`；跳过项记 `ingestion.skipped` 与 `uncertainties`。

## 4. 契约与结果
- `output_contract` 兼容 dict、字符串/对象数组、JSON Schema、标题/列表/`key: 说明`；别名映射 canonical 并回填顶层，未识别 null/present=false，`output_contract_fields` 记 mapped_to/present/note。
- Canonical：case_id、status（success|partial|cannot_determine|failed）、task、output_contract、paper、paragraphs、claims、nanopublications、evidence_index、sources、duplicate_groups、uncertainties、checks、summary、output_contract_fields、ingestion、run。
- claim 含 claim_id/nanopub_id/text/subject/relation（17 受控）/relation_group/object/negation/qualifiers/evidence/evidence_type（direct|indirect）/hedges/split_kind/subject_inherited/context_span/confidence/checks/extraction_method；证据偏移满足 `text[start:end]==snippet`，且 snippet 为该段内连续逐字子串。
- 分句与主语继承：整句先按分号、转折（whereas/however）、并列（and/but）、让步（although/though，切出 concessive 尾句）、推断（suggesting/indicating…，标 indirect）切分；左侧引导从句（while/although/because/when…, 主句）按 subordinate+main 切分；仅重复的代词/所有格（it/they/its/their/his/her/he/she）或动词开头从句继承上一子句主语，此时 claim.text 为 context_span.subject 与 snippet 组合的完整句（代词替换、所有格加 's、动词前加主语），context_span 记录来源片段与主语，`context_span.subject` 与 compose 规则一致可通过 CLAIM_NOT_VERBATIM 复核；其他情况 claim.text 等于 snippet。
- relation 取主句谓词而非全句首个命中；比较引导（compared with/to、relative to、versus、when compared with）为 comparison lead，配合 higher/greater/more/better/superior 等映射 outperforms 并抽取参照对象；`It has been reported/suggested that…` 去框并记 indirect 与 hedge（reported/suggested）；qualifiers 覆盖 condition/temperature/duration/sample_size/comparison/cause，均带段内绝对偏移。
- nanopublication 含 id/assertion/provenance（evidence/context_span/source/extraction）/publication_info（created=null）/confidence/checks；重复记 duplicate_groups 与 DUPLICATE_CLAIM；数值冲突只标记不裁决。

## 5. 异常与降级
- 默认 `run` 遇输入缺失、非 UTF-8、非法 JSON、顶层类型错误或抽取异常：stderr 输出 `error:`（无 traceback），仍写完整诚实 `result.json`：status=cannot_determine、claims=[]、保留可用 case_id/paper/task/output_contract 并回填、uncertainties 含 INPUT_ERROR/INTERNAL_ERROR、ingestion.fallback=true，退出 0。显式非默认输入读取失败退出 2；构建失败仍写诚实 fallback。
- 无文本记 `NO_TEXT_MATERIAL` 并 cannot_determine；核心来源字段缺失记 `SOURCE_FIELD_MISSING`(warn) 并 partial，可选字段缺失仅 info；显式未报告/不确定表述记 REPORTED_GAP，并按是否 "not reported" 区分 NOT_REPORTED 与 REPORTED_UNCERTAINTY。补充 claim 须从输入逐字复核并给精确偏移，否则保留诚实状态并说明限制；禁止伪造证据或删除失败记录。
- 资源护栏（v3.2）：单段按 8000 字符切分，总文本预算 60000 字符（超出截断记 `MATERIAL_TRUNCATED`）；单句从句切分最多 128 次；每案例 claims 上限 400，result.json 序列化预算 198000 字节（超出按原文顺序保留前缀并记 `CLAIM_LIMIT_REACHED`，status=partial），极端长输入仍有界且可 verify；任何运行时异常（含极端输入/递归/内存边界）由顶层 try/except 写诚实 fallback（cannot_determine、claims=[]、INTERNAL_ERROR），退出 0。

## 6. 自检与记录
- `verify /input/case.json /app/output/result.json` 重算核对 schema、case_id、计数、偏移、重算、契约与 nanopub；`demo` 验证虚构样例与基线。run/ingestion/checks/uncertainties/output_contract_fields 记录命令、输入、跳过、切分、降级与检查。
- 检查严重级别：EMPTY_EVIDENCE/EVIDENCE_NOT_AT_OFFSETS 为 error；CLAIM_NOT_VERBATIM/NUMBER_UNSUPPORTED 为 warn；RELATION_GENERIC/INFERENCE_INDIRECT/SUBJECT_INHERITED/HEDGE_PRESENT/REPORTED_GAP/OVERBROAD_CLAIM/EVIDENCE_TOO_LONG/DUPLICATE_CLAIM/NUMERIC_CONFLICT 为 info 提示。
- `assets/sample-case.json`、`sample-expected.json` 为虚构样例，不代表真实论文或官方评分；详见 `references/contract.md`、`references/rules.md`。
