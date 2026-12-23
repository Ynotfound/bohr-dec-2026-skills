# library-classify — 文献与资料自动分类 Skill

- 赛题：A Skill for Classifying, Naming, and Deduplicating Research Materials（slug: `library-classify`，challenge id: `challenge-666fefb0`）
- 公开链接：见 `GITHUB_URL.txt`（目录 `skills/library-classify`，入口 `SKILL.md`）
- 运行环境：Python 3.10+ 标准库，离线、确定性、UTF-8 无 BOM，无第三方依赖

## 好任务

科研资料库通常混杂期刊论文 PDF、预印本、会议论文、学位论文、补充材料、数据集、扫描件和说明文本，文件名与内容不同步，重复下载与新旧版本混在一起，来源和版本备注散落在别名和管理记录里。人工整理费时且容易覆盖或误删，聊天式建议又无法落成可复核的资料库。

本题要求 Skill 真正完成可执行、可核验的整理：按规则归类目录、抽取并如实标注元数据、按模板命名并处理特殊字符/超长标题/多语言/缺失字段、识别重复与版本关系、保留冲突和失败记录，并给出可回滚的操作日志。这些要求同时对应实际效果、使用增益、创新增益、可靠体验与生态贡献五个评分维度，因此值得作为一个独立、可复用、可离线验证的工程化 Skill 来做。

## 好作品

`library-classify` 是一个只依赖 Python 3.10+ 标准库的离线 CLI + 规则 Skill，安装在 `/skills/weekly-skill` 后由 Agent 按 `SKILL.md` 调用：

```bash
cd /skills/weekly-skill
python3 -B scripts/library_classify.py inspect /input/case.json
python3 -B scripts/library_classify.py apply /input/case.json /app/work/library --result /app/output/result.json
python3 -B scripts/library_classify.py verify /input/case.json /app/work/library
python3 -B scripts/library_classify.py rollback /app/work/library
```

**关键流程**

1. **盘点**：读取 `case.json` 的文件清单或目录，识别缺失、无权限、符号链接、不安全路径、空文件、二进制、乱码、损坏/加密/无文本层 PDF；跳过项进入 `skipped`/`failures` 并保留原因。
2. **抽取与证据**：支持 UTF-8/UTF-16/GB18030/Big5/Latin-1 文本、KV 行（中英文键与冒号）、BibTeX、RIS、JATS、DOCX、内置保守 PDF 文本/信息字典解析、文件名解析、sidecar 文本层；字段按“文件名 < 正文 < PDF/BibTeX/RIS/JATS < 显式元数据/别名/覆盖”优先级合并，每个字段记录 `metadata_sources` 与 `metadata_evidence`，缺失字段保持 null，不编造。
3. **分类与标签**：按 `declared_type` 与内容信号判定 article/preprint/conference/thesis/supplement/erratum/dataset/revision/scanned/misc（使用词边界避免把 synthesis/photosynthesis 误判为 thesis）；按可配置主题词表加权评分（标题 3、关键词 2、摘要 1）确定主主题与主题序列，按同义词表归一生成受 `max_tags` 限制的标签并输出倒排 `tags`。
4. **命名与归档**：支持 `{first_author}-{year}-{short_title}` 等模板与 `{topic}/{kind}/{year}` 等目录模板；作者/年份/标题缺失分别降级为 `anon`/`nd`/`untitled` 并记录 `name_notes`；保留中英文与数字、过滤非法字符、按长度与词数截断；同路径冲突按 id 顺序追加 `-2`、`-3`，不覆盖。
5. **去重与版本**：并查集按 sha256、DOI、related DOI、arXiv（忽略版本后缀）、归一标题+第一作者（+年份）与显式 `duplicate_of`/`version_of` 分组；按角色优先级与年份选出 canonical 并惩罚 `(1)`/copy 副本；重复件进 `_archive/duplicates`，旧版本/预印本进 `_archive/versions`，补充材料/勘误/数据集作为 `related_material` 关联主版本；同优先级同年份不同字节的冲突双方都保留、标记待复核。
6. **输出与自检**：`apply` 在临时目录构建 `library/`、`result.json`、`manifest.json`、`operations.jsonl`、`rollback.json`、`rules.snapshot.json`，内部 `verify` 通过后原子替换目标目录；输入文件只读。`verify` 独立重算并核对输出文件、`case_id`、必需分区、`output_contract` 字段、manifest、操作日志可逆性、输入覆盖、路径安全、文件哈希与 rollback 清单。`rollback` 只删除哈希仍匹配的受管副本，被修改文件保留并写入 `rolled_back.json`。
7. **契约与扩展**：`result.json` 保留 `case_id` 与输入 `output_contract` 的全部字段（可识别别名自动映射，未映射字段显式 null 并写 `contract_notes`）；支持 `aliases`、`metadata`/`metadata_overrides`、`version_notes`、`administrative_notes`、`sidecars` 与可选 `queries`/`questions`/`searches`（输出 `query_results`），未消费的原始字段保留在 `case_context`。

**资源与复用**：`scripts/lc_core.py`（解析与收集）、`scripts/lc_engine.py`（分类/命名/版本/验证/基线对比）、`scripts/library_classify.py`（CLI）、`assets/example_rules.json`（可复用规则示例）、`assets/synthetic_case.json`（自造虚构样例）、`references/rules.md`（完整契约与算法说明）。

**适用条件与限制**：适用于批量科研资料整理、元数据补全、命名、去重、版本关系与审计回滚；不适用于单篇精读/翻译/检索发现。内置 PDF 解析不做 OCR、不处理加密或复杂 CID 字体；主题/标签由词表驱动，未命中落到 `unknown_topic`；版本合并在缺少 DOI/arXiv/标题作者年份/哈希等证据时保持保守，不强行合并。

## 好效果

全部数据来自仓库内自造合成样例与本地脚本实测；这些是自造样例，不代表官方评分，也不包含任何官方固定案例结果或预先写好的答案。

**合成样例 `demo`（16 个条目）**：运行 `python3 -B scripts/library_classify.py demo /tmp/lc-demo`，`verify` 15 项检查全部通过（`failed_checks = 0`，`library_files = 15`，`operations = 16`）。结果摘要：`input_files=16`、`placed=12`、`archived=3`（`duplicates=1`、`versions_archived=2`）、`related_material=1`、`conflict_retained=2`（`conflicts=1`）、`skipped=1`（缺失文件如实记录）、`needs_review=2`（损坏 PDF 与无文本层扫描件）、`canonical=9`、`groups=3`、`tags=24`、`directories=12`。

与同一合成样例上的朴素基线（仅按文件名关键词猜 kind、用文件名 slug 命名、不做版本/去重/元数据解析）对比：

| 指标 | 本技能 | 朴素基线 |
|-|-|-|
| kind 正确数 | 15/15 | 10/15 |
| 主题正确数 | 12/12 | 0/12 |
| 元数据字段正确数（title/year/doi） | 30/30 | 0/30 |
| 状态/版本关系正确数 | 16/16 | 9/16 |
| 命名冲突丢失文件数 | 0 | 1 |
| 未产出文件数（缺失输入） | 1 | 1 |

说明：未产出文件数两侧均为 1，是因为样例中故意包含一个不存在的输入文件；本技能将其显式记入 `skipped`/`failures` 并在操作日志记录 skip，而不会伪装为已完成。

**边界与异常自测**：单元/集成测试共 18 个用例全部通过（`python -B -m unittest discover -s tests -p test_library_classify_skill.py -v`），覆盖：坏 JSON/缺失文件/非法规则的可读错误与退出码、KV（中英文）/BibTeX/RIS/JATS/文件名元数据、thesis 词边界（不误伤 synthesis/photosynthesis）、论文/预印本/会议/学位论文/补充材料/勘误/数据集/扫描件/杂项等 kind 信号、主题并列优先级/同义词归一/标签上限、命名降级与中文字符/非法字符/长度截断、命名冲突不覆盖、精确重复归档与原始件保留、预印本+旧版本+补充材料分组、版本冲突双方保留、PDF 损坏/加密/无文本层与 DOCX、GB18030/UTF-16/Latin-1/空文件/二进制/乱码、缺失/越界/绝对路径/无权限/符号链接跳过原因、幂等与跨输出目录确定性、`verify` 对篡改的检测、`rollback` 只删未修改副本与拒绝非受管目录、`output_contract` 适配与 `case_id` 保留、别名/管理备注/sidecar/`query_results`。

**可靠性证据**：`apply` 对同一受管目录重复运行逐字节一致（`result.json`、`manifest.json`、`operations.jsonl`、`rules.snapshot.json` 与文件树哈希一致）；所有操作日志 `reversible=true`；`verify` 在文件被改写、`case_id` 被篡改或缺少 `manifest.json` 时返回退出码 1 并报告具体失败检查。
