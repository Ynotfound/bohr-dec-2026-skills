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

- `--case <case.json>`（必需）：JSON 对象，常见字段：
  - `case_id`、`mode`（build/audit/maintain，或 c01/c02/c03 别名）、`title`、`fictional`、`note`。
  - `brief`（或 `task_brief`）：可内联对象，或指向相对 case 文件的 JSON 路径；缺省时查找同目录 `brief.json`。字段：`domain`、`subfield`、`scope`、`target_count`、`concepts`（如 `"多硫化物（polysulfides）"`）、`language`；也接受 case 顶层同名字段。
  - `sources`：来源列表（内联或文件名引用）；每条含 `id`、`title`、`authors`、`year`、`language`、`kind`、`doi`、`url`、`provenance`、`access`（full_text/abstract_only/metadata_only/unread/access_failed/missing）以及 `text` 或 `abstract`。同一论文的多个入口（同 DOI/标题）合并为一张来源卡并保留 `routes`。
  - `existing_library`（别名 `library`/`old_table` 等，或同目录 `existing-library.json`）：旧术语表（`terms`，可选内嵌 `evidence`）。
  - `existing_evidence`（或同目录 `existing-evidence.json`）：旧证据记录（`id`、`source_id`、`locator`、`quote`、`read_scope`、`term_ids`）。
  - `change_requests`（或同目录 `change-requests.json`）：维护请求列表（`id`、`type`、`text`）。
- `--task <task.md>`（可选）：仅记录路径作为上下文，不改变判定。
- 缺失或损坏的输入给可读诊断（`error[case_missing]`、`error[case_json]`、`error[usage]` 等，退出码 2）；非致命问题写入 `uncertainty.diagnostics`。

## 命令

```bash
python -B -X utf8 /skills/weekly-skill/scripts/tg_cli.py build --case /input/case.json --out /app/output
python -B -X utf8 /skills/weekly-skill/scripts/tg_cli.py audit --case /input/case.json
python -B -X utf8 /skills/weekly-skill/scripts/tg_cli.py verify --case /input/case.json --out /app/output
python -B -X utf8 /skills/weekly-skill/scripts/tg_cli.py baseline --case /input/case.json
python -B -X utf8 /skills/weekly-skill/scripts/tg_cli.py demo --case /skills/weekly-skill/assets/synthetic_case.json --out /tmp/tg-demo
```

- `build`：生成 8 个产物到 `--out` 并自检；退出码 0 表示自检通过；省略 `--out` 时把 `result` 直接打印到 stdout。
- `audit`/`inspect`：只读输入，输出结构概览、模式来源、去重计数与诊断。
- `verify`：校验已有输出目录（必须带 `--out`）；通过退出 0，失败退出 1 并列出错误码；缺少 `result.json` 退出 2。
- `baseline`：只输出朴素基线与技能指标对照。
- `demo`：用内置虚构样例跑通 build + verify。

## 核心流程（scripts/tg_engine.py）

1. 归一化输入并合并同论文多入口（来源卡去重；证据与术语永不引用已合并入口）。
2. 抽取中英对照释义对（`中文（English[, ACR]）` 与 `English（中文）` 两种模式，缩写写入 `acronyms`/`aliases`）。
3. 汇总种子概念（简报 concepts、旧术语表、维护请求）并与释义对聚类。
4. 逐概念审计证据：匹配定义线索（DEF_CUES）与边界线索（BOUNDARY_CUES），校验引文逐字存在于所声明读取范围、来源为学术来源且可读全文；不满足则进入待补证表并给出原因。
5. 清洗旧表：修正中英错配、合并重复词形、替换无法核验的旧引文、把仅来自非学术来源的旧行转入待补证；旧 ID 尽量保留。
6. 处理维护请求（verify_mapping、merge_duplicates、dedupe_sources、check_boundary、add_term、access_impact）；未识别请求记入变更记录与诊断。
7. 计算朴素基线对照、生成摘要 `summary_md`，并运行 V01–V15 自检。

## 输出（详见 references/contract.md）

输出目录含 `terms.json`、`pending.json`、`sources.json`、`evidence.json`、`changes.json`、`run-log.json`、`summary.md`、`result.json`。`result.json` 保留 case 全部原始字段（冲突字段原样存入 `contract_preserved`）并带 `case_id`，另含 `skill`、`mode`、`status`、`domain`、`scope`、`terms`、`pending`、`sources`、`evidence`、`changes`、`audit_issues`、`run_log`、`summary_md`、`baseline`、`uncertainty`、`verification`。

- collected 术语必须引用 `quote_status=verified`、`read_scope=full_text`、`academic=true` 的证据；`definition`/`boundary` 摘自原文子句或旧表继承，不改写。
- 待补证项给出 `reason`（如 abstract_only、no_academic_source、keyword_only_no_definition、access_failed、not_in_materials 等）、`suggested_action`、`evidence_ids`/`source_refs`，并与术语表按归一化中英文互斥。
- 所有列表稳定排序、ID 稳定；输出不含时间戳，重复运行逐字节一致，UTF-8 无 BOM。

## 自检与边界

`verify` 的 V01–V15 检查见 references/contract.md；判定规则、线索词表、待补证原因与基线定义见 references/rules.md。坏输入（空材料、缺失文件、非法 JSON）不会编造术语：空材料时 `status=partial` 并把声明概念列入待补证（not_in_materials）；无法识别的请求记为 `unrecorded_request`。

## 文件

- `scripts/tg_cli.py` 命令行入口；`tg_engine.py` 流程编排；`tg_sources.py` 来源归一化与去重；`tg_terms.py` 释义抽取/聚类/判定；`tg_audit.py` 旧表清洗与证据映射；`tg_ops.py` 引文核验与请求分类；`tg_verify.py` 自检；`tg_util.py` 公共工具。
- `assets/synthetic_case.json`：完全虚构的自测样例（非真实文献，不代表官方评分）。
