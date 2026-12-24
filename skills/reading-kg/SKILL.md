---
name: reading-kg
description: "把两篇独立研究论文的段落索引与原文整理成证据可回溯的知识图谱：逐条绑定段落短引文、守卫式判定跨论文合并与冲突、执行可复算查询，并输出保留 output_contract 全部字段且带 case_id 的 result.json。Use when a task asks for a literature knowledge graph built from two independent papers with paragraph-level evidence, cross-paper merge judgement, executed queries, and an honest uncertainty record. English keywords: knowledge graph, research literature, evidence binding, paragraph quote, cross-paper merge, conflict preservation, query execution, self verification."
---

# reading-kg：证据约束的文献知识图谱

把两篇独立论文的段落材料整理成一张可回溯、可复算、可自检的知识图谱：每个节点提及与每条关系边都绑定 `source_id`、`paragraph_id` 与原文短引文；跨论文合并只在有证据时发生，冲突与不确定显式保留；查询真实执行并携带证据；最终 `result.json` 保留题面 `output_contract` 全部字段并带 `case_id`。

## 何时使用

- 输入为 `/input/case.json` 与题面 task.md，要求基于两篇独立论文构建一个知识图谱，节点/边带独立 `source_id`、段落编号与短引文，执行至少 3 个查询，并记录跨论文候选合并、不合并/冲突对象与不确定性。
- 不适用：需要从图像像素、补充材料或底层数据推断；需要把 PDF 页码当段落编号；仅做单篇摘要。

## 硬规则（先读再做）

1. 两篇论文相互独立：根级 DOI/title/authors 只属于第一作者论文（primary），不得套用到第二篇；每个节点、每条边写明自己的 `source_id`。清单、`material.json` 或 case 的根级 DOI/title/authors 只补给 primary（第一篇）来源并记 warning，paper 文件自带的 title/doi/authors 优先并补齐清单缺失字段。语料目录里另有原样 XML 副本（如 `secondary-publisher.xml`）时只用于核对段落文本，不算第三篇来源、不新增段落、不产生跨篇证据。
2. `paragraph_id` 只用语料给出的 JATS 段落编号（如 `S1-p04`），不是 PDF 页码；`quote` 必须是该段原文的连续短片段（约 8–40 词），不要整段照抄。
3. 不合并不同论文的工况、样本、数值结果；同一通用词（如 Tafel slope、ammonia oxidation）不等于同一物理对象；同一论文的多种格式不算跨论文证据。
4. 合并必须有证据：`basis_kind` 仅限 `definition_in_text`、`cross_reference`、`metadata_identifier`、`same_paper_context`，且引文须能对应成员名称；仅凭名称相似一律拒绝；判不了记 `ambiguous`（pending），有冲突用 `keep_separate` 锁死。
5. 关系只收原文显式陈述：`attribution` 仅 `author` 或 `other`；推断/共现（inferred、cooccurrence）会被拒绝；条件、温度、浓度、数值写入 `condition` 并绑定 `condition_evidence`。
6. 原文自相矛盾或转述他人结果与本文结果不一致时写入 `conflicts`（保留双方引文、`decision` 恒为 `kept_unresolved`，不裁决、不补全）；原文明示未做/未知写入 `not_established`；两者都不得补全。不读图像像素、补充材料、底层数据。
7. 公式按语料给出的线性化文本引用（如 `mV dec-1`），不要重排或改写。

## 输入与目录

| 位置 | 内容 |
| --- | --- |
| `/input/case.json` | 案例输入与 `output_contract` 声明 |
| `/input/...` | 语料：`corpus-manifest.json`、`material.json`、`primary-material.json`、`secondary-material.json` 或题目等价文件；段落索引条目可按 `source_id`、DOI、文件名/词干或角色键（`primary`/`secondary`、`paper1`/`paper2`）归属来源；原样 XML 副本（如 `secondary-publisher.xml`）仅供核对 |
| `/skills/weekly-skill` | 本 skill（只读） |
| `/app/work` | 你的 `claims.json` 与中间产物 |
| `/app/output/result.json` | 最终交付 |

## 运行步骤（可执行核心）

工具入口：`python -B /skills/weekly-skill/scripts/kg.py <子命令>`（Python 3.10+ 标准库、离线、确定性）。`inspect`/`bind`/`build` 省略 `--corpus` 或 `--claims` 时，若默认路径 `/input` 或 `/app/work/claims.json` 存在则自动采用，否则给出可读错误；`build`/`verify`/`emit` 的 `--out` 默认为 `/app/output`。

1. **读题与语料**：`kg.py inspect --corpus <语料目录或清单>`，确认 `source_id` 列表、每个 `paragraph_id`、文件哈希是否匹配、自动检出的缩略语冲突（同一缩略语在两篇论文展开不同）。
2. **写声明** `/app/work/claims.json`：按 `references/schema.md` 写 `nodes`（同一实体每个提及一条：`key`/`name`/`type`/`source_id`/`paragraph_id`/`quote`；可选 `aliases` 须能在所引论文段落原文找到，否则列入 `dropped_aliases`）、`merges`、`relations`、`not_established`、`conflicts`（源内/文献间矛盾陈述，逐条带引文原样保留）、`queries`（至少 3 个，覆盖 neighbors / search / cross_paper / undetermined / evidence 等类型）。只写原文确有的内容，段落编号抄自索引；字段名可用常见别名（如 `src`/`para_id`/`evidence_quote`/`entity`/`from`/`to`），规范字段名优先。
3. **证据体检**：`kg.py bind --corpus <语料> --claims /app/work/claims.json`，逐条看 `verified` / `repaired` / `unverified` 与诊断（`suggested_source`、`suggested_paragraph`、`fuzzy_suggestion`），回到原文修正或删除。
4. **构建**：`kg.py build --corpus <语料> --claims /app/work/claims.json --out /app/output [--case /input/case.json] [--previous <旧 graph.json>]`，写出 `graph.json`、`queries.json`、`nodes.csv`、`edges.csv`、`report.md`。被拒绝的声明与原因在 `graph.json.rejected`，不要绕过守卫硬写。
5. **自检**：`kg.py verify --out /app/output --corpus <语料> --claims /app/work/claims.json [--case /input/case.json]`，要求 `ok: true`；它重绑全部引文（提及、边、边条件证据 `condition_evidence`、合并/不合并/缩略语展开/not_established/源冲突陈述 `source_conflicts[].statements`）、重算查询、重跑构建并比对字节一致。
6. **落盘结果**：`kg.py emit [--out /app/output] [--case /input/case.json] [--corpus <语料>] [--claims /app/work/claims.json]`（`--out` 默认 `/app/output`，默认写到输出目录下 `result.json`；省略 `--case` 时依次在输出目录、输出目录父目录、父目录下 `input/` 与 `/input` 查找 `case.json`，找不到则以可读错误退出；省略语料/claims 时自动探测），保留 `output_contract` 全部字段并带 `case_id`、`status`、`uncertainty`。emit 先自检再定状态：通过 → `completed`；图存在但自检报错 → `partial`；`graph.json` 缺失/损坏 → 仍写出全部契约字段的诚实结果 `failed`（`graph: null`、原因进 `uncertainty.items`）。自动验证按阶梯降级并在 `status_detail.verification.basis` 标明：`full`（语料 + claims 重建全通过）、`without_rebuild`（claims 在 build 后被改动致重建字节不一致，但结构、引文、查询检查全过，notes 说明原因，仍 `completed`）、`failed`（存在真实错误 → `partial`）。契约字段先精确别名映射，再做保守整词匹配（记入 `_contract.fuzzy`）；无法映射的置 `null` 并列在 `_contract.unmapped`，需在说明中交代。先尽早落盘一份诚实结果，再迭代完善。
7. **迭代**：改声明后回第 3 步；用 `--previous` 传入旧 `graph.json`，让同一实体/边保留稳定的 `N###` / `E###` 编号。

## 规则如何映射到工具

- **合并守卫**（`kgbuild.py`）：`basis_kind` 白名单、类型一致、引文须提及成员名称；`keep_separate` 阻断后续合并，且可绑定支持引文（写入 `non_merges[].evidence`，未验证转 `claimed_quote`）；同论文同类型同指称自动归并（`AUTO-N###-##`）；缩略语冲突自动不合并（`AUTO-ACR-*`）；不满足者进 `refused_merges` 或 `pending_merges`。
- **关系守卫**：类型须在 `relation_types` 内；端点必须存在（`dangling_ref`）；合并后自环拒绝（`self_loop_after_merge`）；`attribution` 只收 `author` / `other`；提示性措辞只给 warning；`direction_check` 记录主谓方向是否核对。
- **源冲突与别名**（`kgbuild.py`/`kgquery.py`）：claims 的 `conflicts[]` 生成 `graph.json.source_conflicts`，每条带 `kind`、`topic`、`a`/`b`（按声明 `key` 或唯一节点名称解析，未解析保留原文并标 `subject_ref_unresolved`/`object_ref_unresolved`）、`scope`（`same_source`/`cross_source`/`unknown`）、`decision: kept_unresolved` 与逐条 `statements`（已验证引文带 `char_start`/`char_end`，未验证转 `claimed_quote`、置 `statement_unverified` 并排除证据索引）；`conflicts` 查询的 `result.source_conflicts` 与 `evidence` 同步包含它。节点声明的 `aliases` 仅在与所引论文原文一致时并入节点 `aliases`，否则列 `dropped_aliases`。
- **来源元数据**（`kgcorpus.py`）：paper 文件自带的 title/doi/authors 补齐清单缺失字段；清单、`material.json` 或 case 根级 DOI/title/authors 只补给 primary（第一篇）来源并记入 `warnings`，绝不复制到第二篇。
- **查询执行**：`kg.py query --out /app/output --spec '<JSON 或文件>'` 可单独复算任一查询；支持 neighbors、search、cross_paper、undetermined、evidence、node、path、conflicts、sources。跨论文查询逐来源列出 `sources` 与 `distinct_works`、`cross_paper`，不把同名对象混为一个。
- **朴素对照**（仅自测）：`kg.py compare --corpus ... --claims ... --gold ... --out <目录>` 输出对照表，量化“无证据直连 + 共现边”的朴素做法与本方法的差距，不构成官方评分。

## 输出契约

`result.json` 至少含：`case_id`、`status`、`entity_types`、`relation_types`、`sources`、`nodes`、`aliases`、`edges`、`merges`、`non_merges`、`conflicts`、`source_conflicts`、`cross_paper_candidates`、`not_established`、`uncertainty`、`rejected`、`queries`、`evidence`、`stats`、`limitations`、`report`、`artifacts`、`status_detail`、`approach`；字段别名映射见 `kgverify.FIELD_ALIASES`（如 `input_id` → `case_id`、`main_result` → `graph`、`node_types` → `entity_types`）；`output_contract` 可为字段列表、字段字典或含 `fields`/`required_fields`/`properties` 的嵌套对象（如 JSON Schema、`result.json` 容器），都会展开为声明字段。`conflicts` 为缩略语冲突、`keep_separate` 判定与源冲突（`decision: kept_unresolved`）的显式列表，`source_conflicts` 保留源冲突双方名称、主题、范围与逐条陈述引文，`uncertainty` 为结构化对象（含可读 `items` 与 `count`），`artifacts` 不含 `result.json` 自身。只有构建完成且 emit 自检通过才写 `status: completed`；部分完成写 `partial`；未能产出图谱写 `failed`；输入缺口应写入 `uncertainty`。

## 限制与异常处置

- 段落编号不是页码；缺少段落索引的 PDF 文本不要伪造 `paragraph_id`。
- 公式仅限线性化文本；图片、图表像素、补充材料和底层数据不在范围内。
- 引文只在同一 `source_id` 内修复，跨来源永不静默改写；`unverified` 的节点/关系声明会被拒绝并列入 `rejected`；`not_established`、`keep_separate` 不合并证据、边 `condition_evidence` 与源冲突陈述 `source_conflicts[].statements` 的引文未验证时不清空判定，而是把原引文移到 `claimed_quote`、清空 `quote` 并标 `unverified`（不进入 `evidence` 索引），`condition_evidence` 另加 `condition_evidence_unverified` 标志，源冲突标 `statement_unverified`。`emit` 找不到 `case.json` 时以可读错误退出（退出码 2），不会盲目写出空结果。
- 语料缺文件、哈希不符或 JSON 损坏时 `kg.py` 非零退出并打印可读原因（退出码 2 = 语料/输入错误或声明不合法，1 = 校验未通过，任何异常都不留裸 traceback）；不要无视错误直接 `emit`；emit 自身失败时也会留下 `status: failed` 的诚实结果供接管。
- 语料目录里未列入清单的 XML/参考文件（如 `secondary-publisher.xml`）只做核对（`files.auxiliary`、`matched_paragraphs`、`text_mismatch_count` 与 warning），不算来源或段落；仅当某来源没有任何段落正文时才采用其文本。
- `assets/` 是自造虚构示例（合成论文 S1/S2、演示 claims 与 gold），不代表真实论文，也不代表官方评分。

## 参考文件

- `references/schema.md`：`claims.json` 字段表（含 `conflicts` 与节点 `aliases`）、合并/关系守卫与拒绝原因、查询类型与结果形状。
- `references/evidence.md`：引文绑定状态、规范化规则、修复与诊断字段、跨论文证据判据。
- `references/workflow.md`：从 `/input/case.json` 到 `/app/output/result.json` 的完整流程、命令与常见失败处置。
- `assets/`：自造合成示例（虚构论文文本、演示 claims、演示 gold）与 `demo` 真实输出的裁剪示意 `demo_result_excerpt.json`（`example_only`/`synthetic`，非官方案例结果）。

## 自造示例

`python -B /skills/weekly-skill/scripts/kg.py demo --out /tmp/reading-kg-demo`：在虚构双论文语料上完成 build → verify → emit → compare，并打印摘要 JSON。`assets/demo_result_excerpt.json` 为该命令真实输出的裁剪示意（`example_only: true`、`synthetic: true`），只说明 `result.json` 接口与证据结构，不是官方案例结果。
