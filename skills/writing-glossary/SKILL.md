---
name: writing-glossary
description: 科研写作｜专业领域中英术语库建设：从离线材料中抽取中英术语对照、显式定义与使用边界证据，清洗旧术语表并处理维护请求，产出可核验的术语表、待补证表、来源卡与变更记录，附朴素基线对照和 V01–V15 自检。
keywords:
  - bilingual glossary
  - terminology extraction
  - evidence grounding
  - term base maintenance
  - research writing
---

# writing-glossary：科研写作中英术语库建设

面向科研写作与领域术语整理：给定任务简报、离线来源材料（全文/摘要/仅元数据）、可选旧术语表与变更请求，产出可审计的中英术语库。支持构建（build）、审计旧表（audit）、维护更新（maintain）三类任务。完全离线、确定性、仅使用 Python 3.10+ 标准库。

## 输入

- `--case <case.json|目录>`（必需，`run` 可省略）：JSON 对象，或包含 `input.json` / `case.json` 的目录（递归深度 ≤4，跳过 `common`/`output`/`outputs`/`templates` 与隐藏目录）；给目录且发现多个 case 时，按路径排序第一个写入 `--out` 根目录，其余分别写入 `--out/cases/<标签>/` 并在 stdout 的 `extra_cases` 列出。JSON 常见字段：
  - `case_id`（别名 `caseId`/`case-id`/`case_key`）、`mode`（build/audit/maintain，或 c01/c02/c03、maintenance/update、审查/建设/维护等别名；缺失或无法识别时按输入推断）、`title`、`fictional`、`note`。
  - `brief`（或 `task_brief`）：可内联对象、`{path/file/...}` 引用对象或指向相对 case 文件的 JSON 路径；缺省时查找同目录 `brief.json`。字段：`domain`、`subfield`、`scope`、`target_count`、`concepts`（如 `"多硫化物（polysulfides）"`）、`language`；接受常见别名（field/discipline、direction/focus、targetCount/quantity、topics/keywords、中文键）以及 case 顶层或 `inputs`/`materials` 等嵌套对象中的同名键。
  - `sources`（别名 `source_index`/`source_cards` 等）：内联列表、文件名引用、目录、`{path/file: "sources.json"}` 引用对象、包装描述 `{index/sources_file: "sources.json", cards_dir: "source-cards"}` 或 `{cards: ["S1.md", ...]}`、`{id: 条目}` 字典或 `{items/entries/sources: [...]}`（包装描述指向的索引或目录不存在时记诊断并视为空来源，不生成伪来源）；每条含 `id`、`title`、`authors`、`year`、`language`、`kind`/`type`、`doi`、`url`、`provenance`、`access`（full_text/abstract_only/metadata_only/unread/access_failed/missing，接受 全文/仅摘要/未读/缺失/获取失败 等中文值）以及 `text`、`sections` 或 `abstract`。条目可用 `card`/`path`/`file` 等引用来源卡，缺省读取同目录 `source-cards/`、`cards/` 下的 `.json`/`.md`/`.markdown`/`.txt` 卡片（Markdown 支持 `---` frontmatter 与 `# 标题`）。`access` 缺失时按可用内容推断：有正文→full_text，仅摘要→abstract_only，否则 metadata_only；声明 full_text 却无正文时降级为 abstract_only 或 unread 并写入诊断。同一论文的多个入口（同 `work_key`/DOI/标题，或 `same_as`/`duplicate_of`/`canonical_source_id` 指向）合并为一张来源卡并保留 `routes`。
  - `existing_library`（别名 `library`/`old_table`/`existing_terms` 等，或同目录 `existing-library.json`/`old-table.json`）：旧术语表（`terms`，可选内嵌 `evidence`，以及可选的 `version`/`source`/`usage`/`description` 资源说明）；行字段接受 camelCase/中文别名（如 `termId`、`中文`/`英文`、`简要定义`、`使用边界`、`收录状态`），缺中英字段时从 `label`/`term` 的对照写法解析；状态支持中文（已收录/待补证/待复核/已废弃/已合并等）。
  - `provenance`（别名 `library_provenance`/`provenance_file` 等；或同目录 `provenance.json`）：既有词库的版本/来源/使用方式与逐行来源说明（`{library:{version,source,usage}, rows:[{id,origin,note}]}` 或 `{rows:{id:{...}}}`）；逐行说明会拼入对应行的 `source_note`。缺失时回退到 `existing_library` 自身的 `version`/`source`/`usage` 字段。
  - `existing_evidence`（或同目录 `existing-evidence.json`）：旧证据记录（`id`、`source_id`、`locator`、`quote`、`read_scope`、`term_ids` 及常见 camelCase/中文别名，read_scope 支持中文值）。
  - `change_requests`（或同目录 `change-requests.json`）：维护请求列表、`{requests:[...]}` 或单条对象（`id`/`requestId`、`type`/`request_type`、`text`/`request_text`、可选 `pairs`/`zh`/`en`/`term`）。
- `--task <task.md>`（可选）：仅记录是否存在作为上下文，不改变判定。
- 缺失或损坏的输入给可读诊断（`error[case_missing]`、`error[case_json]`、`error[usage]` 等，退出码 2，不写输出）；非致命问题写入 `uncertainty.diagnostics`。

## 命令

```bash
python -B -X utf8 /skills/weekly-skill/scripts/tg_cli.py run
python -B -X utf8 /skills/weekly-skill/scripts/tg_cli.py build --case /input/case.json --task /input/task.md --out /app/output
python -B -X utf8 /skills/weekly-skill/scripts/tg_cli.py audit --case /input/case.json
python -B -X utf8 /skills/weekly-skill/scripts/tg_cli.py verify --case /input/case.json --out /app/output
python -B -X utf8 /skills/weekly-skill/scripts/tg_cli.py baseline --case /input/case.json
python -B -X utf8 /skills/weekly-skill/scripts/tg_cli.py demo --out /tmp/tg-demo
```

- `run`：一键约定路径；未给 `--case` 时依次在 `/input`、`/app/input`、`/app/environment`、`environment`、`cases`、`inputs` 下查找 `case.json`/`input.json`（递归深度 ≤4，跳过 `output`/`common`/`templates` 等），再查当前目录的 `input.json`/`case.json`；`--task` 默认存在时的 `/input/task.md` 或 case 同目录 `task.md`；`--out` 默认 `/app/output`；等价于 `build`。省略子命令但给出 `--case`/`--out` 时也按 `build` 处理；`--case <目录>` 发现多个 case 时的输出布局与 `build` 相同（主 case 写 `--out`，其余写 `--out/cases/<标签>/` 并在 `extra_cases` 列出）。
- `build`：`--case` 可为文件或目录（省略时按 `run` 的自动发现顺序）；生成 8 个产物到 `--out` 并自检；退出码 0 表示自检通过；省略 `--out` 时把 `result` 直接打印到 stdout。目录下有多个 case 时，主 case 写到 `--out`，其余写到 `--out/cases/<标签>/`，stdout 的 `extra_cases` 列出各自 `ok`/`case_id`/`counts`/`verification`/`result_sha256`，并给出 `all_ok`。若中途出现非输入类内部异常，则写出诚实的 `status=partial` 空结果（术语/待补证/来源/证据/变更均为空、`verification.ok=false`、原因写入 `uncertainty.unfinished`，不编造任何条目），退出码 1。
- `audit`/`inspect`：只读输入（`--case` 可为文件或目录），输出结构概览、模式来源、去重计数、`library_info` 与诊断。
- `verify`：校验已有输出目录（必须带 `--out`；`--case` 可为文件或目录，省略时自动发现）；通过退出 0，失败退出 1 并列出错误码；缺少 `result.json` 退出 2；省略 `--case` 且自动发现不到 case 时只做结构与分文件一致性检查（跳过逐字回查），显式给出不存在路径仍按 `case_missing` 退出 2。
- `baseline`：只输出朴素基线与技能指标对照。
- `demo`：用内置虚构样例跑通 build + verify；省略 `--case` 时默认取包内 `assets/synthetic_case.json`（`--out` 省略时写到临时目录）。

## 核心流程（scripts/tg_engine.py）

1. 归一化输入并合并同论文多入口（来源卡去重；证据与术语永不引用已合并入口）；读取 `provenance` 与旧表元信息，生成 `library_info`（版本、来源、使用方式、原表行数/摘要 sha256、`original_rows` 完整快照与逐行来源说明），用于区分保留旧表、补证与新增内容。
2. 抽取中英对照释义对（`中文（English[, ACR]）` 与 `English（中文）` 两种模式，缩写写入 `acronyms`/`aliases`）。
3. 汇总种子概念（简报 concepts、旧术语表、维护请求）并与释义对聚类。
4. 逐概念审计证据：只从学术且全文可读的来源取证；匹配定义线索（DEF_CUES）与边界线索（BOUNDARY_CUES，均由全文可读学术来源触发），校验引文逐字存在且 `read_scope=full_text`；collected 术语只引用 `quote_status=verified`、`read_scope=full_text`、`academic=true` 的证据，不满足则进入待补证表并给出原因。无法读取的来源（`access_failed`/`missing`/`unread`/`metadata_only`）按访问级别映射为 `access_failed`/`missing_source`/`unread_source`/`metadata_only`；其中题名包含某概念名称（中文直接匹配，英文允许复数词形）的受限来源会记入该概念的 `source_refs`（仅用于说明未取得，绝不作为引文或定义依据）。
5. 清洗旧表：修正中英错配（中英分别落到不同概念时按全文对照的唯一有效配对归并到正确概念，不产生重复待补证）、合并重复词形、替换无法核验的旧引文、把仅来自非学术来源的旧行转入待补证；旧 ID 尽量保留；缺失来源的旧证据保留为 `source_missing` 并如实转待补证。
6. 处理维护请求（verify_mapping、merge_duplicates、dedupe_sources、check_boundary、add_term、access_impact）；未识别请求记入变更记录与诊断。`add_term` 在无中英对照对时尝试从请求文本提取单个裸词（如“尝试新增回滞环”），按证据门槛给出 collected 或带原因的待补证（单语词形记为 `unpaired_concept`），不再直接记为无法解析；无显式 ID 的合并请求若审计阶段已完成合并，记录 `already_merged` 并引用审计合并明细。
7. 计算朴素基线对照、生成摘要 `summary_md`（含 `## 既有词库资源说明`），并运行 V01–V15 自检。

## 输出（详见 references/contract.md）

输出目录含 `terms.json`、`pending.json`、`sources.json`、`evidence.json`、`changes.json`、`run-log.json`、`summary.md`、`result.json`。`result.json` 保留 case 全部原始字段（冲突字段原样存入 `contract_preserved`）并带 `case_id`，另含 `skill`、`mode`、`status`、`domain`、`scope`、`terms`、`pending`、`sources`、`evidence`、`changes`、`audit_issues`、`library_info`、`run_log`、`summary_md`、`baseline`、`uncertainty`、`verification`。

- collected 术语必须引用 `quote_status=verified`、`read_scope=full_text`、`academic=true` 的证据；`definition`/`boundary` 摘自原文子句或旧表继承，不改写。
- 待补证项给出 `reason`（如 abstract_only、no_academic_source、keyword_only_no_definition、access_failed、missing_source、unread_source、metadata_only、not_in_materials 等）、`suggested_action`、`evidence_ids`/`source_refs`，并与术语表按归一化中英文互斥。
- `library_info` 记录既有词库作为资源的版本/来源/使用方式、原表行摘要与快照、保留/转待补证/合并/新增的计数拆分；摘要 `summary_md` 的 `## 既有词库资源说明` 用人可读形式复述同一信息。
- 所有列表稳定排序、ID 稳定；输出不含时间戳，重复运行逐字节一致，UTF-8 无 BOM。
- 仓库内 `examples/synthetic-demo/`（maintain 模式）与 `examples/public-build/`（build 模式公开建表任务，含 `input.json` 与生成输出 `output/`）均由虚构样例生成（自造样例，不代表官方评分）；回归测试校验其与最新 build 产物逐字节一致。

## 自检与边界

`verify` 的 V01–V15 检查见 references/contract.md；判定规则、线索词表、待补证原因与基线定义见 references/rules.md。坏输入（空材料、缺失文件、非法 JSON）不会编造术语：空材料时 `status=partial` 并把声明概念列入待补证（not_in_materials）；无法识别的请求记为 `unrecorded_request`。字段缺失、仅摘要、非学术或访问失败的材料只进入待补证；内部异常时输出诚实的 `status=partial` 空结果（退出码 1、`verification.ok=false`），不编造任何术语、证据或引文。

## 文件

- `scripts/tg_cli.py` 命令行入口（含 `run`、目录/多 case 发现、各子命令 `--case` 可省略与异常兜底）；`tg_engine.py` 流程编排（含 `library_info` 与 provenance）；`tg_sources.py` 来源归一化、索引包装对象解析、来源卡读取与去重；`tg_terms.py` 释义抽取/聚类/判定（含受限来源题名匹配）；`tg_audit.py` 旧表清洗与证据映射；`tg_ops.py` 旧表/证据/请求归一化、引文核验与请求分类；`tg_verify.py` 自检；`tg_util.py` 公共工具（含引用解包 `unwrap_ref`、嵌套查找 `lookup`、case 路径解析 `resolve_case`、技能目录 `SKILL_DIR`、错误路径脱敏 `safe_msg`）。
- `assets/synthetic_case.json`：完全虚构的自测样例（maintain 模式，含旧表资源说明与逐行 provenance；非真实文献，不代表官方评分）。
- `examples/synthetic-demo/`、`examples/public-build/` 与 `examples/README.md`：两类虚构样例的输入、8 个产物示例与复现说明（自造样例，不代表官方评分）。
