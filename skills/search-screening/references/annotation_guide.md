# 标注与人工复核指南

本指南面向复核人与构建自测金标准的维护者。文中所有示例都来自随附的**虚构合成样例**，不代表真实文献，也不代表官方答案或官方评分。隐藏案例中的最终判断以实际 `task.md`、`case.json` 与人工复核为准。

## 1. 标签与去向

| 标签 `label` | 去向 `decision` | 含义 | 进入 `ranking` |
| --- | --- | --- | --- |
| `core` | `keep` | 主题、人群、设计均符合纳入标准，摘要提供直接证据 | 是（第 1 层） |
| `method` | `keep` | 间接设计、设计覆盖不足（`P5`）或主题覆盖在 [0.24, 0.58) 的保留项 | 是（第 2 层） |
| `background` | `keep` | 综述/荟萃分析（研究问题本身不问综述时） | 是（第 3 层） |
| `pending` | `pending` | 缺证据、缺年份、人群未确认、标注冲突/分歧、`P0` 无标准 | 否，进入 `handoff` |
| `excluded` | `exclude` | 撤稿 `EX4`、排除条款 `EX1`、超时间范围 `EX2`、主题不足 `EX3` | 否 |
| `duplicate` | `merged` | 同一论文的重复导出/预印本/版本，指向代表记录 | 否 |

## 2. 规则码速查

| 规则码 | 触发条件（摘要） | 结果 |
| --- | --- | --- |
| `EX4` | 记录标记撤稿 | `excluded`（硬排除，最高优先） |
| `EX1` | 命中任一排除条款（标题/摘要/类型/期刊/关键词，三词窗口内有否定词则跳过） | `excluded`（硬排除） |
| `EX2` | 出版年超出时间范围 | `excluded`（硬排除） |
| `P0` | 未识别到研究问题或纳入标准（仅有排除条款也算缺失） | `pending`，`criteria_missing` |
| `P1` | 缺少摘要（正常模式） | `pending` |
| `EX3` | 主题覆盖度 < 0.24（标题模式 < 0.14） | `excluded` |
| `P9` | 主题覆盖度 [0.24, 0.30) 的综述 | `pending` |
| `R3` | 综述/荟萃分析且主题覆盖度 ≥ 0.30 | `background` |
| `R2` | 间接设计（定性、二次分析、验证、过程评价、方案等）且主题覆盖度 ≥ 0.35 | `method` |
| `P5` | 主题覆盖 ≥ 0.58 但设计覆盖 < 0.30 | `method` |
| `P4` | 主题覆盖 ≥ 0.58 但人群覆盖 < 0.34 | `pending` |
| `R1` | 主题覆盖 ≥ 0.58 且其余纳入检查通过 | `core` |
| `R4` | 主题覆盖 [0.24, 0.58) | `method` |
| `P2` | 基础标签为保留但年份缺失且存在时间范围 | 升级 `pending` |
| `R5` | 输入标注一致为 `keep` 且自动结论为保留 | 保留并 +5 分（`annotation_agrees`） |
| 提示项 | 纳入与排除条款共享词项（`criteria_conflict`，仅比较纳入条款词项与排除条款） | 不改变逐条判定，硬性排除优先；写 warning/uncertainty（medium）/limitations，`status` 降为 `partial`，提示人工确认标准是否冲突 |

## 3. 边界判定对照

| 情形 | 判定 | 复核要点 |
| --- | --- | --- |
| 正常模式下缺摘要 | `pending`（`P1`） | 找到摘要或全文后重评，不要只看标题 |
| 缺年份且给出时间范围 | 保留项升级 `pending`（`P2`） | 查出版年；缺年份但无时间范围只标记不升级 |
| 缺年份且无时间范围 | 保留项带 `missing_year` 标记，分数 −4 | 不升级待定 |
| 综述/荟萃分析且主题匹配 | `background`（`R3`）；弱主题综述 `pending`（`P9`） | 研究问题本身问综述时不降级 |
| 定性/二次分析/验证/方案等间接设计 | `method`（`R2`） | 方案无结果通常还会命中排除条款 |
| 人群不符且主题覆盖高 | `pending`（`P4`） | 人群可能写在摘要外，人工确认 |
| 设计不符且主题覆盖高 | `method`（`P5`） | 记录为证据较弱的方法类保留 |
| 主题覆盖 [0.24, 0.58) | `method`（`R4`） | 边界项提示人工复核主题范围 |
| 主题覆盖 < 0.24 | `excluded`（`EX3`） | 先确认标准与问题文本被正确解析 |
| 输入标注互相矛盾（keep 与 exclude 并存） | 升级 `pending`（`P6`） | 不按多数或平均裁决，逐条看 `opinions` |
| 标注 `exclude` 但自动保留 | 升级 `pending`（`P7`） | 复核标注依据是否成立 |
| 标注 `keep` 但命中硬排除 | 维持 `excluded`（`P7`） | fixture 不能绕过硬排除，记入 `conflicts` |
| 标注为待定/不确定 | 保持或升级 `pending`（`P8`） | 按缺失证据处理 |

## 4. 标注意见（`opinions`）裁决协议

1. 归一化：`include`/`yes`/`retain`/`保留`/`纳入` → `keep`；`exclude`/`no`/`reject`/`排除` → `exclude`；`unclear`/`unsure`/`待定`/`不确定` → `pending`；无法识别 → `unknown` 并记 warning。`screening_status`、`reviewer_note` 等元数据键不当作标注。
2. 每条意见保留在 `screened_records[].opinions`（`reviewer`、`decision_raw`、`decision`、`note`、`source`），同时汇总到 `conflicts` 与 `uncertainty`。
3. 复核人面对 `P6` 时：先读两条（或多条）意见的 `note`，再对照研究问题、纳入/排除标准与摘要原文独立判断；无法判断就保持 `pending`，不要为了“清零待定”强行二选一。
4. 人工结论写入复核工作表的 `human_decision` 与 `human_notes`（见下节），保留原始分歧记录；除非任务明确允许人工覆写，不要直接修改 `result.json` 的自动判定，如需修改应同步更新 `change_records` 或说明来源。
5. 若人工确认了新的金标准，更新 `gold.json` 后用 `evaluate` 重新计算指标，而不是只改分数。

## 5. 双人复核工作流（worksheet）

```sh
python3 -B "$S/scripts/screen.py" run /input/case.json /app/output/result.json
python3 -B "$S/scripts/screen.py" verify /input/case.json /app/output/result.json
python3 -B "$S/scripts/screen.py" worksheet /app/output/result.json /app/work/review_worksheet.csv
```

`worksheet` 读取任意符合本 Skill 输出结构（或经契约回填）的结果文件，按队列导出 UTF-8 CSV，共 21 列（列名与顺序见 `assets/review_template.csv`，与 `scripts/screen.py` 的 `WORKSHEET_COLUMNS` 一致）：

- 队列与定位：`queue`、`priority`、`record_id`、`label`、`decision`、`score`、`confidence`、`rank`、`tie_group`、`review_priority`；
- 文献信息：`title`、`year`、`venue`、`doi`；
- 依据与证据：`reason_codes`、`rationale`、`missing_fields`、`flags`、`evidence_locators`；
- 人工填写：`human_decision`、`human_notes`（脚本留空）。

队列取值：`suggested_keep`（来自 `ranking`，`priority` 取 `rank`）、`human_review`（来自 `pending`，`priority` 取 `review_priority`）、`suggested_exclude`（来自 `excluded`）。`human_decision` 建议取值 `keep` / `exclude` / `pending` / `duplicate`；`human_notes` 写依据、分歧点或需要补充的字段。结果文件不存在或不是合法 UTF-8 JSON 对象时，`worksheet` 输出 JSON 错误并返回退出码 2。工作表只辅助人工，不回写结果文件。

## 6. 构建自测金标准（gold）

```json
{
  "note": "SYNTHETIC self-test gold labels ...; not official answers or scores.",
  "k": 6,
  "labels": {"P01": "core", "P11": "excluded", "D1-PRE": "duplicate"},
  "key_papers": ["P01", "P02"],
  "expected_duplicates": [["D1-PRE", "D1-PUB", "D1-X"]],
  "expected_conflicts": ["P16"]
}
```

- `labels`：每个唯一记录 ID 一个期望标签，取值限 `core`/`method`/`background`/`pending`/`excluded`/`duplicate`；重复成员标 `duplicate`，代表记录按其内容标注。
- `key_papers`：期望进入 top-k 的关键论文 ID（通常是 `core` 的子集）；`expected_duplicates`：每组同一论文的成员 ID；`expected_conflicts`：期望升级人工的冲突记录 ID。
- 步骤：冻结输入 → 两名复核人独立标注 → 仲裁分歧并写清理由 → 落盘 `gold.json` → 运行 `python3 -B "$S/scripts/screen.py" evaluate result.json gold.json`。
- 名额提示：随附合成样例 `k=6` 而 `key_papers` 有 8 篇，因此满分的 `top_k_recall` 上限是 6/8 = 0.75，这是名额限制而非漏检；`top_k_precision` 仍可达 1.0。

## 7. 一致性指标（`evaluate`）

| 指标 | 含义 |
| --- | --- |
| `decision_accuracy` | 金标准 `labels` 中 `decision` 一致的数量 ÷ `labels` 总数 |
| `label_accuracy` | 金标准 `labels` 中 `label` 一致的数量 ÷ `labels` 总数 |
| `label_accuracy_screened` | 仅统计金标准标签不是 `duplicate` 的记录中 `label` 一致的比例 |
| `top_k_recall` | `top_k_ids` 命中的 `key_papers` 数 ÷ `key_papers` 总数 |
| `top_k_precision` | `top_k_ids` 中属于 `key_papers` 的数量 ÷ k |
| `key_mean_rank` | `key_papers` 中出现在 `ranking` 里的平均名次（未上榜者不计入，另见 `key_missing_from_ranking`） |
| `duplicates_resolved` | `expected_duplicates` 每组恰好合并为一组的比例 |
| `conflicts_escalated` | `expected_conflicts` 中最终为 `pending` 的比例 |
| `pending_count` / `pending_rate` | 待定数量与占唯一记录比例 |
| `reason_coverage` | 每个已定去向记录都带理由规则码的比例 |
| `evidence_coverage_kept` | 保留项带可回查证据引文的比例 |

## 8. 复核检查清单

- [ ] `summary.input_records` 等于候选总数，`merged` + `pending` + `excluded` + `kept` 覆盖全部输入；
- [ ] 每条 `excluded` 的规则码是硬排除或 `EX3`，不是误解析导致；
- [ ] 每条 `pending` 都有明确的 `missing_fields`、`flags` 或 `opinions`，并在 `handoff.review_queue` 中可见；
- [ ] 重复组代表为正式发表版本，成员记录 `merged_into` 指向代表，未丢失任何输入 ID；
- [ ] 同注册号的多篇报告只在 `linked_reports` 关联，未被当成重复；
- [ ] 冲突意见未按多数或平均压平，`P6` 记录保留在 `pending`；
- [ ] `verify` 19 项全部通过，`output_contract_check.missing_from_result` 为空；
- [ ] 若人工填写了工作表，结论与 `gold.json`、`evaluate` 结果保持一致。

## 9. 合成演算示例（虚构数据）

| 记录 | 自动结果 | 规则码/依据 | 复核动作 |
| --- | --- | --- | --- |
| `P11` | `excluded` | `EX2` 出版年 2012 超出 [2015, 2025] | 核对年份无误即维持排除 |
| `P13` | `pending` | `P1` 缺少摘要 | 找摘要或全文后重评 |
| `P14` | `pending` | `R1` 通过后因 `P2` 缺年份升级 | 查到年份后可回落 `core` |
| `P16` | `pending` | `P6` 两名标注者一 keep 一 exclude | 读 `opinions` 备注并独立判断，写入工作表 |
| `P10` | `excluded` | `EX1` 摘要出现 `animal`/`preclinical` | 检查否定语境是否误伤 |
| `D1-PRE`、`D1-X` | `duplicate` | 合并到 `D1-PUB`（预印本/同 DOI 重复导出） | 确认代表为正式发表版 |
