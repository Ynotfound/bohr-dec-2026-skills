# 输出契约与交付核对 · reading-translate

## 1. 运行约定

- Skill 安装在 `/skills/weekly-skill`；输入为 `/input/case.json` 与 `/input/task.md`（及题面指定的材料目录）；在 `/app/work` 工作，最终交付写入 `/app/output/result.json`。
- 题面与 `case.json` 的 `output_contract` 是唯一权威契约；本文件给出默认结构与映射方式。
- 所有脚本只依赖 Python 3.10+ 标准库，离线运行，输出 UTF-8 无 BOM、`\n` 换行、键序稳定。

## 2. result.json 结构（build-result 产出）

`build-result` 先深拷贝 `case.json` 的全部字段（含 `output_contract`、`materials`、`language` 等），再写入以下审计字段：

| 字段 | 内容 |
| --- | --- |
| `case_id` | 优先取审计报告中的 `case_id`，否则取 case 原有的 `case_id`/`id`，都没有时为 `unknown-case`（应在 `uncertainty.notes` 说明）。 |
| `status` / `status_reason` | `ok` / `partial` / `untranslated` 及一句计数说明。 |
| `translation.paragraphs[]` | 每段：`id`、`kind`、`section`、`page`、`draft_id`、`alignment`、`confidence`、`source`、`target`、`spans`、`terms`、`issues`。`target` 为空表示漏译。 |
| `translation.glossary[]` | 每个术语：`source`、`target`、`occurrences_in_source`、`aligned_paragraphs`、`rendered_ok`、`missing`、`forbidden_hits`、`untranslated_paragraphs`。 |
| `translation.untranslated` / `extra_draft` / `extra_draft_blocks` | 漏译段号、多余译文块 id 及其文本。 |
| `issues[]` | 全部问题：`id`、`paragraph`、`code`、`severity`、`category`、`detail`、`evidence.{source,target}`。 |
| `evidence` | `source`（段数/页数/删除的页眉页脚/断词合并数）、`draft`（块数/中文比例/重复块）、`alignment`（每对段号、方式、共享锚点数、置信度）、`summary`（全部指标）。 |
| `uncertainty` | `human_review[]`（`issue_id`、`paragraph`、`code`、`severity`、`heuristic`、`action`）、`heuristic_codes`、`notes`。 |
| `sources` | 工具名与版本、报告 schema、报告状态。 |
| `change_log` | 生成方式与合并记录。 |

关键指标（`evidence.summary`）：`aligned_pairs`、`anchor_pairs`、`context_pairs`、`untranslated`、`extra_draft`、`errors`、`warnings`、`infos`、`term_requirements`、`term_ok`、`term_consistency`、`protected_spans_source`、`protected_spans_preserved`、`protected_recall`、`protected_by_category`。

## 3. 与 output_contract 的差异处理

1. 若 `output_contract` 要求的字段名已被上述字段覆盖（如 `case_id`、`status`、`bilingual_paragraphs` 对应 `translation.paragraphs`），在 `extra.json` 里加一个同名字段指向对应数据即可（例如 `"bilingual_paragraphs": report["paragraphs"]` 的等价拷贝）。
2. 若要求额外字段（如 `translated_title`、`term_table`、`answer_notes`、`page_map`），把值写入 `extra.json`，再执行 `build-result case.json report.json result.json --extra extra.json`；`extra` 中的键会覆盖同名默认键、追加新键，并记入 `change_log`。
3. `case_id` 必须与 `/input/case.json` 一致（或使用题面指定的编号格式）；报告生成后不要手改 `issues` 与 `summary`，改了会被 `verify` 发现。
4. 不得删除 `case.json` 原有字段，不得写入账号凭据或密钥。

## 4. 未译与不确定标注

- 未翻译段落：`target` 留空、产生 `UNTRANSLATED`，状态至少为 `partial`；禁止用摘要或改写填充。
- 无法判断处：译文正文保留 `【待核：原文片段】`，并在 `uncertainty.notes` 写明原文位置、两种可能读法与依据缺口；需要人工裁决的问题会进入 `human_review`。
- 启发式标记（`NEG_*`、`HEDGE_*`、`ACRONYM_*`、`LANG_SUSPECT`）即使人工确认无误，也保留在 `issues` 中并在 `notes` 说明为何接受，不伪装成零问题。
- 扫描件/无文字层：记录不可读页码到 `uncertainty.notes` 与 `change_log`，只交付可读范围。

## 5. 命令与退出码

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/rt_cli.py" segment source.txt work/segments.json
python3 -B "$S/scripts/rt_cli.py" check source.txt draft.txt glossary.json work/report.json --case-id CASE
python3 -B "$S/scripts/rt_cli.py" verify work/report.json source.txt draft.txt glossary.json
python3 -B "$S/scripts/rt_cli.py" build-result case.json work/report.json /app/output/result.json [--extra work/extra.json]
python3 -B "$S/scripts/rt_cli.py" baseline source.txt draft.txt glossary.json truth.json work/baseline.json
python3 -B "$S/scripts/rt_cli.py" demo /tmp/rt-demo
```

| 退出码 | 含义 |
| --- | --- |
| 0 | 命令成功；`verify` 通过（逐字段一致且恒等式成立）。 |
| 2 | 输入或配置错误：文件不可读、非 UTF-8、疑似 PDF/二进制、空原文、JSON 语法错误（含行列号）、术语表结构错误。错误以 `{"code": 2, "error": "..."}` 打印。 |
| 3 | `verify` 或 `demo` 自查失败：列出不一致的顶层字段或恒等式检查项。 |

## 6. 交付前自查清单

- [ ] `result.json` 存在，含 `case_id`、`status` 与 `output_contract` 要求的全部字段。
- [ ] `verify` 返回 `ok: true`，或已说明差异原因。
- [ ] `translation.untranslated` 与 `issues` 中的 `UNTRANSLATED` 一致；未译段没有编造内容。
- [ ] `human_review` 中的启发式条目已逐条回读原文并在 `notes` 给出结论。
- [ ] 临时文件在 `/app/work`，提交目录不含缓存（`__pycache__`、`.pyc`）或二进制文件。
