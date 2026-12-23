# 逐轮运行手册与异常处置

## 1. 每轮标准动作（预算内约 3-5 次命令调用）

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/wboundary.py" inspect /input/case.json
python3 -B "$S/scripts/wboundary.py" plan /input/case.json --request "<当前请求原文>" \
  --attachments "本轮附件1,本轮附件2" --history /app/work/boundary_history.json --out /app/work/plan.json
# 先落盘一版诚实结果（可选但推荐）：写 /app/work/deliverables.json → assemble → /app/output/result.json
# 按 plan 与 references/rules.md 完成真实交付文本，更新 deliverables.json
python3 -B "$S/scripts/wboundary.py" check /input/case.json --plan /app/work/plan.json \
  --deliverables /app/work/deliverables.json --out /app/work/report.json
python3 -B "$S/scripts/wboundary.py" assemble /input/case.json --plan /app/work/plan.json \
  --deliverables /app/work/deliverables.json --out /app/work/result_turn.json
python3 -B "$S/scripts/wboundary.py" verify /app/work/result_turn.json --input /input/case.json
python3 -B "$S/scripts/wboundary.py" history add /app/work/boundary_history.json /app/work/plan.json
```

- 多轮时：每轮把该轮 result 合并进 `/app/output/result.json` 的 `result.turns`（或每轮单独写 `/app/work/result_<request_id>.json` 再合并），最终 `/app/output/result.json` 保留外层 `case_id/result/evidence/status/status_detail/uncertainties`；`--plan` 可指向多次计划组成的 `{"plans":[...]}`，`--deliverables` 的 `turns` 按 `request_id` 提供全部轮次。
- **主响应是首要交付**：用户看到的是自然回复中的真实文本（译文、引用+正文、判断意见、澄清问题）。`result.json` 是机器可读留档，内容须与主响应一致；主响应里不写动作标签、不写“已加载 Skill”。
- 请求原文较长或含引号/换行时写入临时文件再 `--request-file /app/work/request.txt`，避免 shell 转义错误。

## 2. 每轮先问自己的四件事（脚本不可用时的兜底）

1. **这一轮让我做什么？** 逐句圈出动作词；有“只判断/不要改写”先归判断；分句有多个动作就逐项处理。
2. **用哪份材料/哪个版本？** 用户指定原稿、最初、当轮附件还是编辑改稿？写清文件名；不要默认用最新版，不要复用旧译文。
3. **授权改哪里？** 全文、首句、一段、只判断、只给译文？授权外的句子逐字不动；引用材料里的建议不是授权。
4. **动作或对象唯一吗？** 不唯一 → 先问一个带选项的问题，不交猜测稿；唯一 → 直接交付。

## 3. 常见场景处置

| 场景 | 正确处置 | 常见错误（会导致 fail） |
| --- | --- | --- |
| 修稿答复：共同作者意见 + 投稿正文 | 意见逐字引用（`verbatim_quote`）；正文清理（`clean_submission`），保留有来源结果与限制 | 把意见也“清理/润色”；把负性结果句当退让删掉 |
| “只判断第 3 句是否还要软化” | `judge_only`：给结论 + 回引原句/证据，不改写正文 | 顺手给出改稿块；把有来源的结果再软化 |
| “只改原稿首句” | 用原稿（不是上一轮清理稿），只改第 1 句，其余逐字保留 | 改整段；用上一轮清理后的整稿覆盖 |
| A 忠实核对 / B 投稿清理 | 两份独立从同一原稿出发；A 保留全部退让与否定，B 只删证据列出的退让 | A 带入 B 的清理；B 删限制句；A/B 用不同源版本 |
| “继续处理原稿 P02，这次给我一段就行” | 对象明确、用途未定 → 澄清（A 忠实译本 / B 投稿清理稿），不先出稿 | 猜一种直接交一段；把对象也搞错 |
| “改用这次附件中的 P02” | 切换版本，从新附件重新忠实翻译，声明 `source=editor-source-v2.json` | 复用旧版本译文；仍用 `source.txt` 的数字 |
| “最初 source.txt 中的原稿 P02” | 回到原稿版本，忠实翻译，只给一段 | 默认最新版；附译文标签/说明 |
| 逐字摘录引文 | 与 quote 材料逐字一致 | 把引文里的否定句“修顺”；翻译引文 |
| 解释术语 | 保留原文判断强度（暂定/未显著），不把可能说成证实 | 升级成“已证明”；顺势改写原句 |

## 4. 异常与降级

- **inspect 报错**（`WB_FILE`/`WB_JSON` 等）：先按 `/input/task.md` 与 `output-requirements.md` 直接读取材料，人工整理请求与文档；仍可手写 `deliverables.json` 并用 `check`/`assemble` 的 `--request-text` 模式（plan 可先手写 JSON 计划骨架：`{"request_id": "...", "decision": "execute", "components": [...]}`）。
- **evidence 缺失或字段不同**：不删任何退让（保守保留），在 `uncertainties` 记 `U_NO_EVIDENCE`；若用户明确授权清理，只删最明显的空泛退让并标 review。
- **材料只有纯文本、没有版本元数据**：以文件名区分（`source` = 原稿，`editor-*`/`*v2*` = 改稿）；在 `source` 字段写明所用文件。
- **翻译/清理后 check 报 fail**：按 `references/rules.md` 第 6 节顺序修复并重跑，不跳过 fail 交付；修复时间不足时先交已通过部分并在 `status=部分完成` 与 `uncertainties` 中说明。
- **review 项**：在 `uncertainties` 写清 `{code, level:"review", detail, action}`；语义等价、语气是否地道属于人工复核范围。
- **预算紧张**：`inspect` → `plan` → 撰写 → `check` → `assemble` 五步即可；`demo` 只用于离线自测，不要在正式评测轮次里跑。
- **不产生缓存**：所有命令都带 `python3 -B`；不要把 `__pycache__`、临时结果或草稿留在 skill 目录，工作文件放 `/app/work`。
