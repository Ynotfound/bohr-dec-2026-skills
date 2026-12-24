# 术语库结果摘要 · synthetic-demo-maintain

- 领域：锂硫电池多硫化物电化学表征（虚构示例） / 电化学表征
- 模式：maintain；状态：ok；目标条数：6；实际收录：7；待补证：3
- 提示：definition 为原文定义句的抽取子句或旧表继承文本，未改写；collected 表示整理者收录，专家复核状态见 review_status。

## 术语表（collected）

| ID | 中文 | English | 子方向 | 定义依据 | 证据数 | 边界来源 | 复核 |
| --- | --- | --- | --- | --- | ---: | --- | --- |
| T-001 | 多硫化物 | polysulfide | 电化学表征 | explicit_definition | 5 | quote | pending_review |
| T-003 | 库仑效率 | Coulombic efficiency | 电化学表征 | explicit_definition | 2 | none | pending_review |
| T-004 | 穿梭效应 | shuttle effect | 电化学表征 | explicit_definition | 3 | quote | pending_review |
| T-005 | 放电平台 | discharge plateau | 电化学表征 | explicit_definition | 2 | none | pending_review |
| T-007 | 循环伏安法 | cyclic voltammetry | 电化学表征 | explicit_definition | 2 | none | pending_review |
| T-008 | 恒流充放电 | galvanostatic charge–discharge | 电化学表征 | explicit_definition | 2 | none | pending_review |
| T-009 | 放电比容量 | specific discharge capacity | 电化学表征 | explicit_definition | 2 | none | pending_review |

## 待补证表（pending）

| ID | 中文 | English | 原因 | 原 ID | 说明 |
| --- | --- | --- | --- | --- | --- |
| PEND-001 | 容量保持率 | capacity retention | abstract_only |  | evidence limited to abstract-level material: S3 |
| PEND-002 | 自放电 | self-discharge | no_academic_source | T-006 | evidence only from non-academic sources: N1 |
| PEND-003 | 锚定基团 | anchoring group | access_failed |  | no readable evidence; referenced source(s) S6=access_failed |

## 来源卡与阅读范围

| 来源 | 题名 | 语言 | 类型 | 访问状态 | 路由 |
| --- | --- | --- | --- | --- | --- |
| N1 | 旧笔记：自放电相关摘录（虚构） | zh | note | full_text | - |
| S1 | 锂硫电池多硫化物电化学表征综述（虚构示例） | zh | journal | full_text | S7 |
| S2 | 锂硫电池电化学测试方法（虚构示例） | zh | journal | full_text | - |
| S3 | 锂硫电池容量保持率加速评估方法（虚构示例） | zh | journal | abstract_only | - |
| S4 | Polysulfide electrochemistry in lithium–sulfur cells (fictional example) | en | journal | full_text | - |
| S5 | Electrochemical test protocols for lithium–sulfur cells (fictional example) | en | journal | full_text | - |
| S6 | Anchoring groups for polysulfide confinement in lithium–sulfur batteries (fictional example) | en | journal | access_failed | - |

## 变更记录（changes）

| 变更 | 请求 | 动作 | 对象 | 结果 | 原因 |
| --- | --- | --- | --- | --- | --- |
| CH-001 |  | correct_mapping | term T-005 | corrected | full-text gloss pairs 放电平台 with discharge plateau; old mapping contradicted by evidence |
| CH-002 |  | merge_duplicate | term T-001 | merged | duplicate word form (same normalized zh or en key) |
| CH-003 |  | move_to_pending | pending T-006 | pending | evidence only from non-academic sources: N1 |
| CH-004 |  | replace_evidence | term T-004 | replaced | existing quote failed verbatim check; replaced with verbatim academic sentence |
| CH-005 | R1 | verify_mapping | term T-003 | confirmed | mapping confirmed by full-text bilingual gloss |
| CH-006 | R2 | merge_duplicate | term T-001 | already_merged | duplicate already merged by audit; survivor kept stable |
| CH-007 | R3 | dedupe_sources | sources sources | merged | entries sharing DOI or normalized title are one work; citations keep the readable route |
| CH-008 | R4 | check_boundary | term T-004 | confirmed | boundary confirmed against quoted sentence |
| CH-009 | R5 | add_term | pending PEND-001 | pending_only | not added to terms: evidence limited to abstract-level material: S3 |
| CH-010 | R6 | access_impact | sources sources | reported | no quotes are fabricated for inaccessible sources; items relying on them stay pending and collected terms are unaffected |

## 旧表审计问题

- T-005 `concept_mismatch`：existing mapping 放电平台 / discharge capacity unsupported; full-text gloss indicates 放电平台 / discharge plateau
- T-002 `duplicate_word_form`：duplicate word form of T-001; merged into T-001
- T-004 `quote_not_found`：existing quote EXEV-04 could not be verified in source S4 (not_found)

## 未完成与诊断

- merged routes of S1: S7

## 既有词库资源说明

- 旧表版本：旧术语表 v1（虚构）；来源：虚构示例：round1 手工整理的旧术语表（非真实文献）；使用方式：作为被审计的旧表输入：逐行核对中英对应与引文，证据充分者保留原 ID，不足者移入待补证表
- 原表行数：7；原始摘要：sha256:2e0302a3a10a7da6；provenance 文件：inline（逐行记录 2 条）
- 内容区分：保留旧表词条 5；旧表转待补证 1；合并旧表行 T-002；新增词条 2；请求新增 0；新建待补证 2
- 处理方式：原表行按所读来源复核：证据充分者保留原 ID 并标注 origin=existing；证据不足者移入待补证表并保留 original_id；新增与请求新增分别标注 origin=new/request；原表内容完整保存在 original_rows，修改前后值见 changes。

## 统计

- terms：7
- pending：3
- sources：7
- evidence：19
- changes：10
- audit_issues：3
- gloss_pairs：16
