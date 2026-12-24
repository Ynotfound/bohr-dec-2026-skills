# 证据绑定与跨论文证据规则

## 引文绑定状态

`kgbind.locate_quote(view, source_id, paragraph_id, quote)` 的三种结果：

| status | 含义 | 处理 |
| --- | --- | --- |
| `verified` | 规范化后引文出现在声明的 `(source_id, paragraph_id)` 段内，记录 `char_start`/`char_end` 与 `match` | 接受 |
| `repaired` | 声明段内找不到，但在**同一 `source_id`** 的另一段落唯一命中：更新 `paragraph_id`，`repaired_from` 记录原段落，`match` 记为规范化修复 | 接受，记录在 `report.md` 与查询证据中 |
| `unverified` | 同来源任何段落都找不到，或只在其他来源找到 | 节点/关系声明被拒绝（`evidence_unverified`）；`not_established`、`keep_separate` 证据、`condition_evidence` 与源冲突陈述 `source_conflicts[].statements` 转为 `claimed_quote` 并排除出证据索引（见下文）；诊断给出 `suggested_source`、`suggested_paragraph`、`fuzzy_suggestion` |

诊断字段：`diagnostics`（文字原因列表：缺字段、段落不在来源、引文不在段落、跨来源命中提示、模糊建议）；`suggested_source` / `suggested_paragraph`（引文实际在另一来源/段落时给出，仅作提示，**不会**自动改写 `source_id`）；`fuzzy_suggestion`（近似片段提示）。

## 规范化规则（仅匹配时使用，原文不改写）

- Unicode 引号/撇号折叠为 ASCII 引号；各类连字符（ASCII 连字符、不换行连字符、短横、长横、减号）折叠为 `-`；不换行空格与全角空格折叠为普通空格。
- 连续空白折叠为单空格，匹配不区分大小写。
- 原始 `quote` 保留提交时的写法；`match` 标记 `exact` 或 `normalized`；`char_start`/`char_end` 指向**原始段落文本**中的位置，便于人工复核。

## 跨论文证据规则

- 每篇论文有独立 `source_id`；节点来源是其全部提及的来源集合。`cross_paper` 查询逐来源列出 `sources`、`distinct_works` 与 `cross_paper`，只有来源跨两篇论文的节点才标 `cross_paper: true`。
- 被接受的四类合并依据：
  1. `definition_in_text`：原文明确给出全称—缩写定义或等价说明；
  2. `cross_reference`：第二篇论文明确引用第一篇的方法/材料（如沿用某 protocol）；
  3. `metadata_identifier`：两篇论文元数据共享同一标识（如 DOI），由构建器核对；
  4. `same_paper_context`：同一论文同一上下文中的同指称归并（建议只用于同论文内部；跨论文合并优先用前三种并写明 `basis`）。
- 名称/别名表面相似不是合并依据。相同缩略语在两篇论文展开为不同全称时（如 `VX`），构建器自动生成 `AUTO-ACR-*` 不合并对象；把这类成员写进合并会被 `conflicts_with_keep_separate` 拒绝。
- 节点声明的 `aliases` 只是候选写法：仅当该写法能在所引论文段落原文找到时才并入节点 `aliases`（可用于查询与候选识别），否则列入 `dropped_aliases`，不参与合并或候选判定。
- 引文只在同一 `source_id` 内自动修复，不存在跨论文自动修复。

## 短引文、条件与未建立关系

- 不要把整段原文当 `quote`（`kgbaseline.score_graph` 的 `full_paragraph_quotes` 会统计整段引文边）；选约 8–40 词的连续关键句。
- 温度、浓度、电解液、斜率数值等写入 `condition`，把陈述条件的原句放入 `condition_evidence`；不要拼合两篇论文的工况。
- 原文明确说“未做/未知/未比较”的写 `not_established`（引文用那句原文），不要补成边。
- 原文自相矛盾或转述他人结果与本文结果不一致时写 `claims.conflicts`（原样保留，不裁决）：每条陈述单独绑定引文，已验证引文进入 `evidence` 索引（`kind: source_conflict`），`scope` 按已验证陈述来源取 `same_source` / `cross_source` / `unknown`，`decision` 恒为 `kept_unresolved`。
- 未验证引文的统一处置（`not_established`、`keep_separate` 的 `non_merges[].evidence`、边的 `condition_evidence`、源冲突陈述 `source_conflicts[].statements`）：引文在所指段落定位不到时不会当真——原引文移入 `claimed_quote`，`quote` 清空、`char_start`/`char_end` 置 `null`、`status: "unverified"`，并保留 `diagnostics`、`suggested_source`/`suggested_paragraph`/`suggested_quote`/`fuzzy_suggestion` 供回原文修正；`not_established` 标 `evidence_unverified`，`non_merges` 记 `evidence_status: unverified`，条件证据所在的边加 `condition_evidence_unverified` 标志，源冲突该条陈述置 `statement_unverified` 标志。这些条目**不**进入 `result.json.evidence` 索引，也不出现在 `conflicts`/`evidence` 查询的 `evidence` 列表。
- `verify` 会重绑 `not_established`、合并/不合并、边 `condition_evidence` 与源冲突陈述 `source_conflicts[].statements` 的引文，分别计入 `checks.rebind_evidence`（`condition_evidence`、`merge_evidence`、`non_merge_evidence`、`conflict_expansions`、`not_established_evidence`、`source_conflict_evidence`、`repaired`）；被篡改或无法重绑的条件证据记为 `condition_evidence_quote_unverified` 错误，源冲突陈述记为 `source_conflict_quote_unverified` 错误。
- 语料里未列入清单的原样副本（如 `secondary-publisher.xml`）只做核对：`files.auxiliary` 记录匹配段落数与文本差异并给 warning；它不算第三篇来源、不新增段落、不产生跨篇证据，只有某来源没有任何段落正文时才采用其文本。

## 朴素做法为何变差（自造示例自测，非官方评分）

在同一演示 claims 上，朴素做法（不校验、全局按名称/别名归并、接受全部关系、逐段共现生成 RELATED 边、整段作引文）相对本方法：多出 2 个重复节点、3 个错误合并、1 个伪造节点被当真、63 条多余边（其中 59 条整段引文），1 个跨论文歧义查询被误判为 answered；完整数字见 `SUBMISSION.md`。
