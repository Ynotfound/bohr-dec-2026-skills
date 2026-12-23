---
name: reading-nanopubs
description: "把论文段落拆成可独立判真假的原子科研断言，并为每条断言绑定最小充分证据片段、原文位置、受控关系词表与来源元数据，导出可机器读取的纳米出版物（Nanopublication）结构与自查记录；识别并列、对比、因果与推论子句，处理指代继承、数字支撑、重复断言与缺失来源，输出保留全部契约字段与 case_id 的 result.json。Use for splitting paper paragraphs into atomic verifiable claims with verbatim evidence spans, char/page/paragraph locators, controlled relation vocabulary, provenance metadata, confidence basis and machine-readable nanopublication export."
---

# reading-nanopubs · 断言拆解与证据绑定

离线、确定性的工具型 Skill（仅 Python 3.10+ 标准库）。把科研段落拆成原子断言，每条断言绑定逐字证据片段与字符/页/段定位，补齐来源与置信度依据，导出 Nanopublication 风格结构（assertion / provenance / publication_info），并提供 verify 复核与朴素基线对照。

## 1. 适用场景

- 输入是 `/input/case.json`（可能另附 `/input/task.md` 与材料正文），要求把论文段落拆成可分别核验的断言、绑定证据、标注来源，并给出机器可读结构。
- 平台约定：Skill 位于 `/skills/weekly-skill`；在 `/app/work` 工作；最终结果写入 `/app/output/result.json`，保留 `case.json` 原有字段与 `case_id`，并附状态、来源、不确定性与运行记录。
- 不适用：需要理解图表像素或扫描版 PDF 才能得到的结论。无文本层时如实报告缺口，不补造。

## 2. 先读实际材料

1. 列出 `/input` 文件，读 `/input/task.md` 与 `/input/case.json`；查看 `output_contract`、材料字段名、`case_id` 与任何额外交付要求。
2. 只依据文件里真实的论文正文工作。字段名或文件名不等于正文；先 `inspect` 看脚本识别到了哪些段落、页码与来源字段。
3. 若正文是 PDF 或图片：先尝试环境已有文本工具（见 `/input/environment/resources.yaml`）；取不到文本时在结果中记 `NEEDS_TEXT_EXTRACTION` 并保持 `cannot_determine`，不要把摘要或标签当正文。
4. 尽早写出第一份诚实的 `/app/output/result.json`，再运行完整抽取更新。

## 3. 映射到工具

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/nanopubs.py" inspect /input/case.json
python3 -B "$S/scripts/nanopubs.py" prepare /input/case.json -o /app/work/workorder.json
python3 -B "$S/scripts/nanopubs.py" run /input/case.json -o /app/output/result.json
python3 -B "$S/scripts/nanopubs.py" verify /input/case.json /app/output/result.json
python3 -B "$S/scripts/nanopubs.py" compare /input/case.json /app/output/result.json -o /app/work/comparison.json
python3 -B "$S/scripts/nanopubs.py" demo /tmp/nanopub-demo
```

- `inspect` 只读：输出识别到的段落数、页码、标题、缺失来源字段、契约字段与材料跳过原因。
- `prepare` 把常见输入变体（paragraphs / passages / blocks / materials / sections / documents / corpus、full_text 文本与页标记、txt/md/json 文件）规范化为 `workorder.json`；段落文本做空白规范化，定位偏移以规范化后的段落文本为准。
- `run` 直接吃 `/input/case.json` 或 `workorder.json`，输出 `result.json`；原输入的顶层字段保留在结果中，`case_id` 原样保留。
- `verify` 从输入重算并核对结果：字段完整、证据偏移逐字回读、ID 唯一、关系在受控词表内、计数一致、契约字段齐全；不通过时退出码 1 并列出问题码。
- `compare` 在同一输入上运行朴素基线（每段一条断言）并与本方法逐项比较。

## 4. 抽取与导出规则（详见 references/）

- 断言拆解：先分句（处理 `et al.`、`Fig.`、小数等缩写），再在括号外切分号、并列/对比连接（`, and`、`, but`、`whereas`、`while`）、因果与推论引导（`therefore`、`because`、`, suggesting that`）。两侧都需有谓语才切并列；推论/因果/对比引导词从子句开头剥离并记入 `split_kind`。
- 指代继承：后一子句以谓语开头且与前一子句同句时，继承前一子句主语，记 `subject_inherited=true`；`text = 继承主语 + 子句原文`，证据片段仍是该子句逐字文本，并记录 `context_span`。不得用继承主语改写证据片段。
- 断言文本保持原文逐字（除继承主语的拼接），不做同义改写；`subject / relation / object` 是规则标注，`extraction_method` 标明为启发式。
- 关系词表（17 项）：causes, leads_to, increases, decreases, no_effect, enhances, inhibits, activates, contains, has_value, equals, outperforms, associated_with, suggests, indicates, shows, states。匹配不到时落 `states` 并记 `RELATION_GENERIC`；推论子句默认 `suggests`，因果子句默认 `causes`。
- 证据类型：子句含推论/模糊词（suggest、indicate、may、might、likely、appears to 等）或来自推论切分时记 `indirect`，否则 `direct`（shows、confirmed 等报告动词仍算直接报告，除非伴随模糊词）。
- 置信度是规则分级（high / medium / low），basis 列出全部依据，不是统计概率。
- 重复断言：规范化文本（小写、合并空白、去首尾标点）相同 → 保留首条，后条进 `duplicate_groups`，不重复导出。
- 冲突：同主语同关系但数值不同的断言记为 `possible_numeric_conflict` 不确定性，不自行裁决。

## 5. 复核与输出契约

1. 运行后执行 `verify`；若有问题码，回到对应断言处理，不要手改 `result.json` 中由脚本产生的偏移或计数。
2. 如果你在脚本结果之上补充断言（例如可读的图表读数），必须为每条补充断言写出 `evidence`（逐字片段 + `paragraph_id` + `char_start` + `char_end`）并说明证据来自哪个图/表；无法给出逐字证据的结论放入 `uncertainties`，不要写成断言。
3. `result.json` 必备顶层字段：`case_id`、`status`（success / partial / cannot_determine / failed）、`claims`、`nanopublications`、`evidence_index`、`sources`、`uncertainties`、`checks`、`summary`、`run`、`output_contract_fields`，以及原输入保留字段。字段细节见 [references/contract.md](references/contract.md)。
4. 写完后重读输出：确认 `case_id` 与输入一致、`claims` 非空（或状态解释了为何为空）、每条证据片段能在对应段落文本中按下标逐字取回。

## 6. 边界与异常处置

| 情况 | 处置 |
| --- | --- |
| 输入不是合法 JSON / 缺段落 | 退出码 2，给出可读诊断，不崩溃 |
| 段落为空或无正文 | `status=cannot_determine`，`NO_TEXT_MATERIAL` |
| 来源缺标题/作者/年份/DOI | 对应字段为 null，`SOURCE_FIELD_MISSING` 进 uncertainties，`status=partial` |
| 数字不在证据片段中 | `NUMBER_UNSUPPORTED`，置信度降级，不删断言 |
| 扫描 PDF/二进制材料 | 记 `NEEDS_TEXT_EXTRACTION`，不当作空文本伪造结论 |
| 原文自述未报告/不确定 | 抽为断言并在 uncertainties 记 `REPORTED_UNCERTAINTY` 或 `NOT_REPORTED` |
| 断言过宽（>260 字符） | `OVERBROAD_CLAIM`，人工二次拆分；脚本已尽量拆句 |

## 7. 合成示例（虚构）

```sh
python3 -B "$S/scripts/nanopubs.py" demo /tmp/nanopub-demo
```

`assets/sample-case.json` 是虚构论文片段（ZnO–biochar 光催化，纯属自造），用于演示拆句、指代继承、推论标记、去重与朴素基线对照。输出在 `/tmp/nanopub-demo`：`result.json`、`claims.csv`、`naive.json`、`comparison.json`、`report.md`。具体数字只描述该虚构样例，不代表官方评分。

## 8. 限制

- 抽取基于英文句法与词表启发式（中文整句可保留为一条断言并按词表尝试映射）；`verify` 只核对结构与证据逐字性，不替代领域专家判断断言真假。
- 不解析 PDF 二进制、图表像素或补充材料表格；需要时由环境工具先转文本再由 `prepare` / `run` 处理。
- 版本 1.0.0；规则改动请同步 `references/rules.md` 与测试。
