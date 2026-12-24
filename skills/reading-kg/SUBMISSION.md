# reading-kg 提交说明

> 重要说明：本包 `assets/` 中的两篇论文、claims 与 gold 全部是自造虚构样例；以下所有数字都来自本包脚本在这些样例上的实际自测。自造样例，不代表官方评分，也不代表任何官方案例或官方得分。

## 好任务

- 题目：Reading 15 · Knowledge Graphs from Research Literature（challenge id `product-arena-10-760d1a0b`，人工评审）。
- 难点在“证据约束”：两篇独立论文合成一张图；每个节点提及与每条边都要带独立的 `source_id`、JATS 段落编号与原文短引文；跨论文合并既要给证据又要克制（同名不等于同物）；冲突、不合并与原文未报告项必须显式保留；至少 3 个查询要真实执行并带证据；`result.json` 要保留题面 `output_contract` 全部字段并带 `case_id`。
- 本 skill 把这套要求做成可执行、可自检、可复算的流水线，而不是清单式建议。

## 好作品

- 组成：`SKILL.md`（YAML frontmatter、操作流程、规则与限制）、`references/schema.md`（claims 字段与守卫表、查询类型）、`references/evidence.md`（引文绑定与跨论文证据判据）、`references/workflow.md`（从 `/input/case.json` 到 `/app/output/result.json` 的步骤与排错）、`scripts/`（`kg.py` 命令行与 6 个 Python 标准库模块，离线、确定性、稳定排序、UTF-8 无 BOM）、`assets/`（自造双论文合成样例与演示 gold，以及 `demo_result_excerpt.json`：`demo` 真实输出的裁剪示意，标 `example_only`/`synthetic`，非官方案例结果）、`SUBMISSION.md`、`GITHUB_URL.txt`、`LICENSE.txt`、`agents/openai.yaml`。
- 最小调用示例（示意输出已标为示例）：输入为自造语料 `assets/demo_corpus` 与 `assets/demo_claims.json`；命令 `python -B scripts/kg.py demo --out /tmp/reading-kg-demo` 依次执行 build → verify → emit → compare；`result.json` 的结构示意见 `assets/demo_result_excerpt.json`（真实输出裁剪，`example_only: true`、`synthetic: true`，非官方案例结果）。真实案例调用：`python -B scripts/kg.py inspect --corpus /input/case.json` → `bind` → `build` → `verify` → `emit --case /input/case.json --out /app/output`。
- 核心算法：
  1. **语料适配与哈希核对**（`kgcorpus.py`）：解析清单/段落索引/材料文件（兼容列表/字典式清单、嵌套 metadata、files 列表、分组段落索引、字典式/嵌套 paper JSON 等常见变体；按 `source_id`、DOI、manifest 角色、文件名/词干或角色键 `primary`/`secondary`、`paper1`/`paper2` 解析条目所属来源），算出语料摘要 `digest`，自动检测“全称（缩写）”定义与跨论文缩略语冲突（演示中 VX 在 S1、S2 展开不同 → 自动进入不合并对象）；未列入清单的原样 XML 副本（如 `secondary-publisher.xml`）只做核对并记入 `files.auxiliary`（匹配段落数、文本差异、warning），不算第三篇来源、不注入段落，仅在某来源无任何正文时才采用；paper 文件自带的 title/doi/authors 会补齐清单缺失字段，而清单、`material.json` 或 case 根级 DOI/title/authors 只补给 primary（第一篇）来源并记入 `warnings`，绝不复制到第二篇。
  2. **证据绑定**（`kgbind.py`）：规范化（Unicode 引号、连字符、NBSP、空白、大小写）后在声明段落定位并给出 `char_start`/`char_end`；同来源唯一命中可修复段落并记 `repaired_from`；跨来源只给 `suggested_source`/`suggested_paragraph`，绝不静默改写；找不到则 `unverified` 并附模糊候选诊断。
  3. **守卫式构图**（`kgbuild.py`）：合并只接受 `definition_in_text`、`cross_reference`、`metadata_identifier`、`same_paper_context` 四类依据，且要求类型一致、引文提及成员名称、`keep_separate` 阻断、未 `qualified` 只进待定；关系校验类型、悬空引用、合并后自环、归因白名单（拒绝 inferred/cooccurrence）、提示词警告、hedge 降级为 `hedged`、条件证据绑定、`not_established` 引文、`keep_separate` 不合并证据与边 `condition_evidence` 未验证时只留 `claimed_quote`（附诊断与修正建议，条件证据所在边标 `condition_evidence_unverified`）并排除出证据索引；支持 claims 顶层 `conflicts` 声明并原样保留为 `source_conflicts`（逐条陈述绑定引文与偏移，未验证转 `claimed_quote` 并排除证据索引，`a`/`b` 按 key 或唯一名称解析，`decision: kept_unresolved`、`scope` 为 `same_source`/`cross_source`/`unknown`）；节点声明的 `aliases` 仅在与所引论文原文一致时并入节点别名，否则列 `dropped_aliases`；常见字段别名（`src`/`para_id`/`evidence_quote`/`entity`/`from`/`to` 等）规范化且不覆盖规范字段；写出 `graph.json`、`queries.json`、`nodes.csv`、`edges.csv`、`report.md`；`--previous` 支持增量更新并保留 `N###`/`E###` 编号。
  4. **查询执行**（`kgquery.py`）：9 种查询（neighbors、search、cross_paper、undetermined、evidence、node、path、conflicts、sources），结果含 `evidence` 与 `undetermined`（`conflicts` 查询的 `result.source_conflicts` 与 `evidence` 同步包含源冲突已验证陈述，并附带不合并证据与缩略语展开引文），状态为 answered / no_result / ambiguous_ref / error。
  5. **自检与交付**（`kgverify.py`）：`verify` 重绑全部引文（提及、边、边条件证据 `condition_evidence`、合并/不合并/缩略语展开/not_established、源冲突陈述 `source_conflicts[].statements`，见 `checks.rebind_evidence`，含 `source_conflict_evidence`）、重算查询、核对 CSV 与报告小节、重跑构建比对字节一致；`emit` 先自检再定状态（`completed` / `partial` / `failed`；图缺失时仍写出带全部契约字段的诚实结果，`graph: null`、原因进 `uncertainty.items`），自动探测语料（含角色键/文件名解析）与 claims 并按阶梯验证（`status_detail.verification.basis`: `full` / `without_rebuild` = claims 构建后被改动但结构、引文、查询全过 / `failed` = 真实错误），保留 `output_contract` 全部字段（字段列表、字段字典或含 `fields`/`required_fields`/`properties` 的嵌套对象/JSON Schema 均展开为声明字段；精确别名如 `input_id`→`case_id`、`main_result`→`graph` + 保守整词匹配，记入 `_contract.fuzzy`/`unmapped`）、全部核心字段（含 `entity_types`、`relation_types`、`aliases`、`conflicts`、`source_conflicts`）及 `case_id`、`status_detail`、结构化 `uncertainty`；`emit` 省略 `--case` 时依次在输出目录、输出目录父目录、父目录下 `input/` 与 `/input` 查找 `case.json`（都找不到则以可读错误退出），`inspect`/`bind`/`build` 省略 `--corpus`/`--claims` 时自动采用存在的 `/input` 与 `/app/work/claims.json`，`build`/`verify`/`emit` 的 `--out` 默认 `/app/output`；异常一律转为可读 `reading-kg error:` 与退出码 2，不留裸 traceback。
  6. **朴素对照**（`kgbaseline.py`）：在同一 claims 上构造“不校验、全局按名称归并、接受全部关系、逐段共现 RELATED 边、整段原文当引文”的朴素基线，用 gold 计分对照。
- 自测：41 个 unittest 用例全部通过，覆盖语料/哈希/缩略语、原样 XML 副本核对/仅在无正文时采用、宽松清单/段落索引/paper JSON 变体、绑定 exact/normalized/repair/跨来源建议/未验证诊断、合并与关系各项守卫、查询语义与运行时状态、输出与 verify 篡改检测（含合并/不合并/展开/未建立证据重绑）、emit 契约字段与 completed/partial/failed 状态及自动探测、emit 验证阶梯（claims 漂移→`without_rebuild`、case 附件不匹配、真实篡改仍 `partial`）、not_established/keep_separate/condition_evidence 未验证引文排除、condition_evidence 索引与篡改重绑、按角色键分组的段落索引解析、conflicts 查询证据、claims 字段别名与节点声明别名接地（仅原文出现的别名保留，否则列 `dropped_aliases`）、源冲突端到端（构建/查询/证据索引/重绑与篡改检测/emit 映射与 `uncertainty`）、emit 自动发现父目录 `case.json` 与 CLI 省略 `--case`、`_require_path` 默认路径逻辑、朴素基线与对照、CLI 端到端、坏输入可读诊断、根级元数据只归属 primary 来源与 paper 文件元数据补齐（不复制到第二篇）、嵌套 `output_contract` 形状（`fields`/JSON Schema/`result.json` 容器）、`demo_result_excerpt.json` 与 `demo` 输出一致且带 `example_only` 标注、确定性字节一致、增量更新保留编号。

## 好效果

- 演示端到端（自造样例）：`python -B scripts/kg.py demo --out /tmp/reading-kg-demo` → `verify` 返回 `ok: true`、0 error、0 warning、重建字节一致；emit 自检通过 `status: completed`、15 个声明字段全部映射；图含 9 节点、16 条提及、8 条边、5 个查询（4 个 answered + 1 个 ambiguous_ref）、39 条证据（16 节点提及、8 边、4 条件证据、6 合并、1 不合并、2 缩略语展开、2 未建立）、2 条显式冲突、`source_conflicts: []`（演示未声明源冲突；声明 `conflicts` 后原样保留为 `kept_unresolved`）、3 个带别名节点；verify 的 `rebind_evidence` 为 `condition_evidence: 4`、`merge_evidence: 6`、`non_merge_evidence: 1`、`conflict_expansions: 2`、`not_established_evidence: 2`、`source_conflict_evidence: 0`、`repaired: 0`；emit 的 `verification.basis` 为 `full`；文件大小：graph.json 55351 B、queries.json 21864 B、nodes.csv 509 B、edges.csv 1900 B、report.md 14268 B、result.json 161113 B。
- 绑定体检：17 条节点声明 + 11 条关系声明中 26 条 verified、1 条 repaired（故意写错段落，被同来源修复到 S1-p04）、1 条 unverified（故意伪造的引文，被拒绝并进入 `rejected`）。
- 守卫结果：9 次合并应用（M1–M6 加自动归并）、2 条不合并（NR1 保留分开，AUTO-ACR-VX 缩略语冲突）、2 条被拒合并（M7 名称相似非证据、M8 类型不一致）、1 条待定合并（M9 通用词 ammonia oxidation）、4 条被拒声明（伪造引文、inferred 归因、合并后自环、悬空端点）、3 个跨论文候选（VX、Tafel slope、ammonia oxidation）。
- 对照数字（同一演示 claims、同一 gold；自造样例，不代表官方评分）：

| 指标 | 本方法 | 朴素基线 |
| --- | --- | --- |
| 实体 precision / recall / F1 | 1.0 / 1.0 / 1.0 | 0.9 / 0.7778 / 0.8344 |
| 重复节点 / 错误合并 / 多余节点 | 0 / 0 / 0 | 2 / 3 / 1 |
| 关系 precision / recall / F1 | 1.0 / 1.0 / 1.0 | 0.087 / 0.75 / 0.1558 |
| 边总数 / 多余边 / 整段引文边 | 8 / 0 / 0 | 69 / 63 / 59 |
| 可定位节点提及 | 16 / 16 | 15 / 17 |
| 查询状态匹配（共 5 个） | 5 | 4 |
| 查询事实 precision / recall | 1.0 / 1.0 | 0.5933 / 0.6333 |

- 解读：两种做法的“边引文可定位率”都是 1.0，因为朴素基线直接整段复制原文也能被定位；差距体现在粒度与归属——朴素基线有 59 条整段引文、把 1 条伪造节点当真、2 处提及位置/引文不可定位（15/17），且全局同名归并把 S2 的 Tafel slope、ammonia oxidation 并到 S1 实体，关系 recall 降到 0.75。逐查询看，本方法 5 个查询 precision/recall 均为 1.0；朴素基线 Q1 precision 0.3333（多 4 条）、Q2 误判为 answered（0.5 / 0.5）、Q3 precision 0.1333（多 13 条、缺 1 条）、Q4 recall 0.3333（缺 4 条）、Q5 recall 0.6667（缺条件证据事实）。
- 泛化与边界：对隐藏案例按 `/input/case.json` 指向的语料运行 `kg.py inspect → bind → build → verify → emit` 即可；省略路径时 inspect/bind/build 采用存在的 `/input` 与 `/app/work/claims.json`、`--out` 默认 `/app/output`，emit 自动探测 `/input` 语料与 `/app/work/claims.json` 并在省略 `--case` 时依次查找输出目录、父目录、父目录 `input/` 与 `/input` 下的 `case.json`，先自检再写 `completed`/`partial`/`failed`（`basis`: `full`/`without_rebuild`/`failed`）；语料缺失、JSON 损坏、哈希不符、空节点声明、有效查询少于 3 个、手改输出等情况都会被非零退出码与可读诊断拦下；原样 `secondary-publisher.xml` 副本只做核对（差异进 warning 与 `files.auxiliary`），不会被当成第三篇来源。限制：只依据给定段落文本，不读图像像素、补充材料或底层数据；段落编号不是页码；公式按线性化文本引用；仅标准库实现，完全离线；自造样例规模较小，真实论文上的抽取质量仍取决于执行 Agent 写的 claims。
