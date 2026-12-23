# P01 公开开发材料复跑记录（M02）

说明：本记录使用**自造虚构教育学刊稿样例** `P01-SYN-EDU-01`（9 个编号目标 E01—E09，2 个锁定段落），仅用于演示 M02 运行记录的字段完整性与可复现流程，**不代表官方 P01 材料，也不代表官方评分**。官方 `P01_公开开发案例.docx`（SHA-256 `a82d8c8c997433c4412b75629ae0f5e670176261899b09e1a215f74537dc939f`）不在本包内，本包不复现其哈希。

## 1. 输入（input）

| 材料 | 文件 | 字节 | SHA-256 |
| --- | --- | --- | --- |
| 案例 | `assets/p01_dev_case.json` | 3986 | `b7d96c5273634a48307685ec58e9a1f854d8ef1da98d180c1cafac3c45020d6d` |
| 草稿 | `assets/p01_dev_drafts.json` | 1239 | `96adc3b5e5186b5e73455c0af403fa28b2aa57fc94ccca39c7485641f415b80e` |
| 策略 | `assets/policy.json` | 891 | `2abc3fc8ab5cfec88d8a6d16f5c1eb44917a43279174c9e3eef082b2546bc0d2` |

输入要点：`instructions` 指定只改写 E01—E09，并写明“E01 为研究事实且表述已清楚，可原样保留并说明理由”；锁定段落 L01、L02 不在编辑范围。草稿 `E01` 与原稿逐字相同（keep），`E02`—`E09` 按 `plan` 的编辑目标撰写。

## 2. 配置（config）

- `policy_version`: `rw-policy-v3`；`catalog`: `tells-v3`；`fallback`: 空；`extra_terms`: `[]`。
- 阈值：`keep_threshold` 8.0、`keep_hint_threshold` 18.0、`min_tell_drop_ratio` 0.2、`length_ratio_min` 0.45、`length_ratio_max` 1.4、`content_recall_min` 0.5、`masked_recall_min` 0.55、`edit_map_limit` 40。
- 运行环境（记录于 `runtime`）：CPython 3.11.1，`platform` win32；`deterministic` true，`randomness` none (deterministic)，`external_lookup` false，无联网、无外部检索。
- 模型与操作者：`model.name` null、`operator` null；脚本本身不调用模型，草稿为随包提供的确定性草稿文件（`drafts.source` = explicit）。

## 3. 过程（process）

固定步骤 `inspect → plan → drafts → assemble → contract`，可用单条命令复跑：

```
python scripts/rewrite.py run --input assets/p01_dev_case.json --drafts assets/p01_dev_drafts.json --policy assets/policy.json --work <workdir> --output <workdir>/result.json
```

等价分步命令：`rewrite.py inspect`、`rewrite.py plan`、`rewrite.py verify`、`rewrite.py assemble`（参数为对应输入、草稿、输出与 `--policy assets/policy.json`）。

`run` 在 `<workdir>` 生成四个文件；两次独立运行（不同工作目录）得到逐字节一致的结果：

| 工作文件 | 字节 | SHA-256 |
| --- | --- | --- |
| `plan.json` | 31455 | `7c230901972e29297ea10786c7a9872cd470e38d4a7c1facb1cd3b7ec35b0444` |
| `drafts_used.json` | 1317 | `c7d20d0f1d7377d30d18f2884a3331f97fb72d132bcec059d8e4ae2aabcb8b52` |
| `result.json` | 97064 | `b651f216adc7bc4b30662e0d39e86c105ed0db30fab6fd7745d313afb4e68b1b` |
| `run_record.json` | 2228 | `dc75d2845ffe20aa550d072ae954e68a7958f8ff88eafa13b9161ac4467146a4` |

`assets/p01_dev_run_record.json` 即上述 `run_record.json` 原件；`runtime` 字段随解释器/平台变化，`result.json` 不随环境变化。

## 4. 输出（output）

- `status`: 成功（`全部编号目标通过保真与 AI 特征核对，可直接替换`）；`counts`: targets 9、pass 9、needs_review 0、fail 0、kept 1、fallback_used 0。
- `summary`: tell 均值 27.41 → 0.0，`tell_drop_ratio_mean` 1.0，`fidelity_pass_rate` 1.0，`information_recall_mean` 0.83，`edits_total` 28，`protected_touch_total` 0，`highlight_total` 18、`highlight_resolved` 18、`highlight_unresolved` 0，`fail_codes`/`warn_codes` 均为空。
- 逐段要点：E01 原样保留并给出理由；E02/E05/E06 删除背景、关注度、角色拔高、总结与递进套话；E03 保留均值、显著方向与“可能”限定；E04 保留“所以/可能/但/尚未检验”；E07 保留引文（Li 等，2022）与比较方向；E08 保留引文（Chen，2023）与“仅适用于”边界；E09 保留定义、48 h 与双人编码序次。

## 5. 证据（evidence）

`assets/p01_dev_run_record.json` 含 `input`、`config`、`process`、`runtime`、`model`、`output`（含 `sha256` 与 summary）、`evidence`、`missing`、`status`、`warnings`、`uncertainties`。`result.json` 内 `result.deliverables[].fidelity_checklist` 给出五组核对项（每组含 `items` 与 `summary`），`edit_map` 给出逐处改动与保护项触及情况；`evidence.targets[]` 给出逐段 tell 命中、facts/claims 与原稿/改稿对照；`result.replacements`、`result.locked_paragraphs`、`result.pending_review` 提供可直接使用的替换文本、锁定段落未改动清单与待复核项（本样例为空）。

## 6. 缺失与异常（missing / anomalies）

- `warnings`: `[]`；`uncertainties`: `U_EDIT_MAP`、`U_NOT_CHECKED`、`U_SCOPE`、`U_TOOL_SCOPE`（提示确定性核对边界与人工复核范围，非失败）。
- `missing`: `human_drafts` true（已提供确定性草稿文件）、`pending_review_targets` `[]`；无缺失输出、无运行异常，`rewrite.py run` 退出码 0，组装时契约自检通过（未触发 `E_CONTRACT`）。
- 未覆盖：官方 P01 原始 docx 不在包内；未联网核验引文原文献；模型/操作者字段为空（脚本不调用模型）；自造样例只验证流程与字段，不代表官方案例难度或官方评分。

## 7. 状态（status）

运行状态：成功。复现状态：两次独立运行 `result.json` 与 `run_record.json` 哈希一致（见第 3 节）。若复跑哈希不一致，请先核对第 1 节三份输入与策略文件的 SHA-256，再核对 `policy_version`/`catalog` 与 Python 版本。
