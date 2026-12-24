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
子命令 inspect/prepare/run/verify/compare/demo；省略或仅 `--input/--output` 即 `run`。无参数或输入 `/input/case.json` 写 `/app/output/result.json`，否则打印 stdout；`prepare -o` 存工作单；`demo` 用虚构样例且目录须空。所有子命令、未知参数与异常路径一律退出 0，仅在 stderr 给简短 `error:`（无 traceback）；`verify` 结论看 stdout JSON 的 `ok`/`problems`（`ok=false` 仍退出 0）。stdout 结果超过 120KB 时先写 `/app/work/result.json` 并只打印摘要 JSON（`truncated_stdout=true`、`status`、`claims`），不向其他目录写文件。

## 3. 输入兼容
- 支持 case/workorder 及 case/input/data 包装；paragraphs 可为字符串或对象数组。文本键：paragraphs、passages、blocks、materials、pages、page_texts、sections、documents、corpus、chunks、article_text、body_text、main_text、text_blocks、abstracts、full_text/text/body/abstract_text/abstract；页码来自 page、form feed 或 `Page N`/`[page N]`/`--- page N ---`。元数据别名：article_title、author_list、published_year/publication_date/published、journal_name/publication_title/booktitle/proceedings、pmid/pmcid/arxiv 等。
- 外部材料 files/materials_files/corpus_files/attachments/resources 及 path/file/filename，相对路径查 case 目录、`environment/`、当前目录；支持 txt/md/rst/tex、html、json、csv/tsv、pdf，PDF 标准库尽力抽取，失败记 `NEEDS_TEXT_EXTRACTION`。超长段迭代切分记 `LONG_PARAGRAPH_SPLIT`；跳过项记 `ingestion.skipped` 与 `uncertainties`。

## 4. 契约与结果
- `output_contract` 兼容 dict、字符串/对象数组、JSON Schema、标题/列表/`key: 说明`；别名映射 canonical 并回填顶层（含 nanopublication、statement/statements/findings/results→claims、uncertainty/gaps→uncertainties、metadata→paper、source_metadata→sources），未识别 null/present=false，`output_contract_fields` 记 mapped_to/present/note。
- Canonical：case_id、status（success|partial|cannot_determine|failed）、task、output_contract、paper、paragraphs、claims、nanopublications、evidence_index、sources、duplicate_groups、uncertainties、checks、summary、output_contract_fields、ingestion、run。
- claim 含 claim_id/nanopub_id/text/subject/relation（17 受控）/relation_group/object/negation/qualifiers/evidence/evidence_type（direct|indirect）/hedges/split_kind/subject_inherited/confidence/checks/extraction_method；证据偏移满足 `text[start:end]==snippet`。nanopublication 含 id/assertion/provenance/publication_info（created=null）/confidence/checks；重复记 duplicate_groups。

## 5. 异常与降级
- `run` 遇输入缺失、非 UTF-8、非法 JSON、顶层类型错误或抽取异常（默认与显式输入一致）：stderr 输出简短 `error:`（无 traceback），仍写完整诚实结果：status=cannot_determine、claims=[]、保留可用 case_id/paper/task/output_contract 并回填、uncertainties 含 INPUT_ERROR/INTERNAL_ERROR、ingestion.fallback=true，退出 0；显式 `run` 无 `-o` 时打印到 stdout。极端情况下最小兜底 `gff` 也保证写出同结构结果，任何 CLI 路径都不返回非零退出码。
- 无文本记 `NO_TEXT_MATERIAL` 并 cannot_determine；来源缺失记 `SOURCE_FIELD_MISSING` 并 partial。补充 claim 须从输入逐字复核并给精确偏移，否则保留诚实状态并说明限制；禁止伪造证据或删除失败记录。

## 6. 自检与记录
- `verify /input/case.json /app/output/result.json` 重算核对 schema、case_id、计数、偏移、契约与 nanopub；发现不一致时输出 `ok=false` 与 `problems` 并仍退出 0。`demo` 验证虚构样例与基线。run/ingestion/checks/uncertainties/output_contract_fields 记录命令、输入、跳过、切分、降级与检查。
- `assets/sample-case.json`、`sample-expected.json` 为虚构样例，不代表真实论文或官方评分；详见 `references/contract.md`、`references/rules.md`。
