# reading-nanopubs 提交说明

- slug: `reading-nanopubs`
- 题目: Reading 14 · Nanopublications（纳米出版物）
- challenge id: `product-arena-09-0e8befd4`
- 定位: 从论文纯文本中抽取可追溯的原子声明（claim），附原文逐字证据与字符偏移，映射到受控关系词表，并导出纳米出版物（assertion / provenance / publication_info / confidence / checks）与不确定性清单。
- 运行环境: Python 3.10+ 标准库，离线、确定性（无时间戳，重复运行字节一致），UTF-8 无 BOM，LF 换行。
- 样例声明: `assets/sample-case.json` 与 `assets/sample-expected.json` 均为自造虚构数据（`fictional: true`），论文标题、作者、DOI、期刊与数值均为虚构。

## 好任务

- 任务价值: 纳米出版物强调“声明最小化、证据可定位、推断不冒充事实”。本 Skill 把一篇论文段落拆成一条条可独立复核的声明，每条都带半开区间字符偏移，让“原文哪一句、哪个数字、什么条件、是直接证据还是推断”可被机器重放和人工抽检。
- 输入兼容: 支持 `paragraphs / passages / blocks / materials / sections / documents / corpus` 列表、`full_text`（识别 `[page N]`、`Page N`、`--- page N ---` 等页码标记与换页符）、外部 txt/md/json 文件或目录；PDF 等非文本材料不做 OCR，直接记 `NEEDS_TEXT_EXTRACTION`。
- 输出契约: `result.json` 保留输入中的全部顶层字段与 `case_id`，并固定输出 `status / task / output_contract / output_contract_fields / paper / paragraphs / claims / nanopublications / evidence_index / sources / duplicate_groups / uncertainties / checks / summary / ingestion / run`；`output_contract_fields` 按别名表把用户声明的交付字段映射到实际字段，未识别字段原样保留并标 `present: false`。
- 入口命令（Skill 内统一用 `/skills/weekly-skill`）:
  - `python3 /skills/weekly-skill/scripts/nanopubs.py inspect /input/case.json`
  - `python3 /skills/weekly-skill/scripts/nanopubs.py prepare /input/case.json -o /tmp/workorder.json`
  - `python3 /skills/weekly-skill/scripts/nanopubs.py run /input/case.json -o /tmp/result.json`
  - `python3 /skills/weekly-skill/scripts/nanopubs.py verify /input/case.json /tmp/result.json`
  - `python3 /skills/weekly-skill/scripts/nanopubs.py compare /input/case.json /tmp/result.json -o /tmp/comparison.json`
  - `python3 /skills/weekly-skill/scripts/nanopubs.py demo /tmp/nanopub-demo`（输出目录须为空或不存在）

## 好作品

- 文件构成（13 个文件）: `SKILL.md`、`SUBMISSION.md`、`GITHUB_URL.txt`、`LICENSE.txt`、`agents/openai.yaml`、`references/rules.md`、`references/contract.md`、`scripts/nano_io.py`、`scripts/nano_core.py`、`scripts/nano_check.py`、`scripts/nanopubs.py`、`assets/sample-case.json`、`assets/sample-expected.json`。
- 算法核心 `nano_core.py`: 句子切分（缩写、小数、中英文标点）→ 子句切分（分号；`, and / but / yet` 并列；`, whereas / while / however, / in contrast,` 对比；`, (which) suggest(s/ing/ed) / indicate / imply / confirm / demonstrate / reveal` 推断；`therefore / thus / hence / leading to / because / since` 因果；括号深度大于 0 不切）→ 原子声明与逐字证据片段、半开区间偏移 → 主语继承（紧邻子句且以动词开头时拼接前句主语并保留 `context_span`）→ 受控 17 词关系映射（`causes, leads_to, increases, decreases, no_effect, enhances, inhibits, activates, contains, has_value, equals, outperforms, associated_with, suggests, indicates, shows, states`，未命中则 `states` 并记 `RELATION_GENERIC`）→ 限定条件（`condition / dose_or_concentration / temperature / duration / ph / sample_size / context`，链接子句内不跨下一个介词短语）→ 模糊语、否定、推断标记 → `evidence_type` 为 `direct / indirect` → 启发式置信度 `high / medium / low` 并附 `basis` 依据 → 归一化去重（保留首次出现，记录 `duplicate_groups`）→ 同主语同关系的数值冲突只提示 `NUMERIC_CONFLICT / POSSIBLE_NUMERIC_CONFLICT`，不擅自裁决 → 13 类检查码（`EVIDENCE_NOT_AT_OFFSETS, EMPTY_EVIDENCE, CLAIM_NOT_VERBATIM, NUMBER_UNSUPPORTED, OVERBROAD_CLAIM, EVIDENCE_TOO_LONG, RELATION_GENERIC, INFERENCE_INDIRECT, SUBJECT_INHERITED, HEDGE_PRESENT, REPORTED_GAP, DUPLICATE_CLAIM, NUMERIC_CONFLICT`）→ `status` 取 `failed / cannot_determine / partial / success` → 导出 `nanopublications`（`urn:nanopub:claim:<sha12>`）与 `evidence_index`。
- 自检 `nano_check.py`: `verify` 从输入重新计算并与 `result.json` 投影逐项比对（claim_id、text、relation、paragraph_id、char_start、char_end、evidence_type、confidence.level、检查码），同时验证证据偏移往返 `text[start:end] == snippet`、ID 唯一、关系词表成员、summary 计数一致、纳米出版物与声明 ID 对应；不通过时退出码 1 并输出问题码列表（如 `EVIDENCE_ROUNDTRIP_FAILED`、`RECOMPUTE_DRIFT`、`SUMMARY_MISMATCH`）。
- 朴素基线: 每段只出一条声明、整段作为证据、关系固定 `states`、不抽取限定条件；`compare` 在同一输入上计算结构性指标差值，用来证明拆分与最小证据带来的粒度收益。
- 边界与异常: 缺来源字段 → `partial` + `SOURCE_FIELD_MISSING`；无可用文本 → `cannot_determine` + `NO_TEXT_MATERIAL`；非文本材料 → `NEEDS_TEXT_EXTRACTION`；非法 JSON / 非 UTF-8 / 文件不存在 → 退出码 2、单行 `error:` 诊断、不打印 traceback；`demo` 拒绝覆盖非空目录。

## 好效果

以下数字来自本次自测（自造虚构样例 `assets/sample-case.json`；自造样例，不代表官方评分）。

- 单元测试: `python3 -B -m unittest discover -s tests -p test_reading_nanopubs_skill.py` 共 25 个用例全部通过，覆盖正常抽取、子句切分、主语继承、推断与模糊语、限定条件类型、去重、数值冲突、缺字段、空材料、输入变体、PDF 跳过、词表完整性、CLI 契约、确定性、篡改检测、可读报错、demo 黄金投影、CJK 文本。
- demo 命令: `python3 /skills/weekly-skill/scripts/nanopubs.py demo /tmp/nanopub-demo`。

| 指标 | 朴素基线 | Skill | 差值 (Skill - 基线) |
| --- | ---: | ---: | ---: |
| claims_total | 4 | 12 | +8 |
| atomic_ratio | 0.0 | 0.9167 | +0.9167 |
| mapped_relation_ratio | 0.0 | 0.9167 | +0.9167 |
| median_evidence_len | 278.0 | 77.5 | -200.5 |
| median_evidence_ratio | 1.0 | 0.2824 | -0.7176 |
| qualifier_bearing_ratio | 0.0 | 0.6667 | +0.6667 |
| evidence_verbatim_ratio | 1.0 | 1.0 | 0.0 |
| numeric_support_ratio | 1.0 | 1.0 | 0.0 |
| numeric_claims | 4 | 8 | +4 |
| source_completeness_ratio | 1.0 | 1.0 | 0.0 |
| uncertainty_count | 0 | 3 | +3 |

- 样例概况: 4 段、10 句、切出 13 个原始子句、去重 1 条后得到 12 条声明；直接证据 10 / 间接证据 2；置信度 high 9 / medium 2 / low 1；检查码分布 `DUPLICATE_CLAIM 1, HEDGE_PRESENT 1, INFERENCE_INDIRECT 2, RELATION_GENERIC 1, REPORTED_GAP 2`；不确定性 3 条（`REPORTED_UNCERTAINTY, NOT_REPORTED, DUPLICATE_CLAIM`，均为 info）。
- 自检与基准: `verify` 返回 `ok: true`；12 条声明的黄金投影与 `assets/sample-expected.json` 完全一致（`gold_match: true`）；证据往返 12/12；两次运行输出字节一致。

## 已知限制

- 规则与启发式方法，不是语义模型：复杂从句、跨句指代、否定作用域与反讽表达可能误判，需要人工复核。
- 关系映射只覆盖 17 个受控词，未命中的声明落入 `states` 并标记 `RELATION_GENERIC`，不代表语义中立。
- 主语继承只处理紧邻且以动词开头的非根子句；中英文混合长句的切分依赖标点与连接词表。
- 限定条件为短语级启发式：限定短语在下一个介词前截断，个别样本可能出现同义重复（例如 `sample_size` 既来自短语内 `(n = 5)` 又来自单独匹配），或把无类型短语归为 `context`。
- 数值冲突只提示不裁决；置信度是规则启发式分级，不是校准概率。
- PDF、图片等非文本材料不做 OCR 或版面还原，只记 `NEEDS_TEXT_EXTRACTION` 并置为 `cannot_determine`。
- 自造样例的各项指标只说明管线行为；自造样例，不代表官方评分。
