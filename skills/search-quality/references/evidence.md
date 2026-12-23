# 证据定位与复核

## 1. 支持的原文标记

`sq_io.parse_blocks` 把每个候选的文本切成块，并按行识别页码与章节：

| 写法 | 作用 |
| --- | --- |
| `## Methods`、`# Page 3: Results`、`[section: Methods]`、`## 章节：方法` | 设置章节 |
| `[[page 3]]`、`[p.3]`、`[page 3]`、`--- Page 3 ---`、`## Page 3` | 设置页码 |
| 文本中行内的 `[p.4]` 或 `[page 4]` | 归一化时转成页码标记 |
| 空行 | 分段；每段成为一个 block |

候选可用以下任一结构提供正文，优先级从高到低：`passages`（`[{page, section, text}]`）、`sections`（`{章节名: 文本}`，名字里的数字作为页码）、`full_text` / `text` / `content`、`file`（相对输入目录的 `.txt`/`.md`/`.json` 等文本）、`abstract`。二进制文件不会被解析，只记录 `unsupported_binary_source` 并弃权。

`availability` 若声明为 `full_text`，但正文仅有 Abstract 段落，会降级为 `abstract_only` 并写入 `full_text_declared_but_only_abstract_available`。

## 2. 证据对象的字段

```json
{
  "doc_id": "trial-alpha",
  "quote": "The trial was open-label and participants were not blinded to group allocation.",
  "block_id": "trial-alpha-b004",
  "page": 2, "section": "Methods", "paragraph": 4, "sentence_index": 1,
  "char_start": 0, "char_end": 76,
  "match_type": "risk", "cue": "open-label", "severe": false,
  "quote_sha256": "…16 位十六进制…"
}
```

- `quote` 是块内按句切分得到的原文片段，不是改写或拼接。
- `block_id` 是 `doc_id + '-b' + 三位序号`，唯一对应一个块；`page`、`section`、`paragraph`、`sentence_index` 构成可读定位。
- `char_start`/`char_end` 是 `quote` 在所属 block 文本中的字符区间（UTF-8 解码后的 Python 字符下标），`block_text[char_start:char_end].strip() == quote`。
- `quote_sha256` 是 `sha256(quote.strip())` 的前 16 位十六进制。
- `checkpoint_id` 由评估阶段附加；`evidence_index` 中每条再分配 `evidence_id`（`E0001` 起）。

## 3. 定位与证据优先顺序

1. 按文档块顺序（页码、章节、段落自然顺序）扫描每个块；块内按句号、问号、叹号等句末标点切句（小数点如 `0.05` 不切分，过短片段与下一句合并）。
2. 每个检查点分别扫描正向线索（`evidence`）与风险线索（`risk_evidence`），每类保留最先命中的 1 条（内部最多扫描 2 条）。同一句命中多个线路索时，优先记录 `high:` 严重风险线索。
3. 有全文时，`reported` / `reported_with_concern` 至少带 1 条 `evidence`；`concern_only` 的 `evidence` 为空、`risk_evidence` 非空；`not_reported` 两者皆空；`insufficient_evidence` 两者皆空。
4. 不跨块拼接引句，不引用摘要代替正文方法；无法定位的证据不写入。

## 4. `verify` 做哪些核对

`sq_verify.verify_result` 独立重算并检查：

- `case_id` 与输入一致；契约字段与固定顶层字段齐全；状态取值合法。
- `candidates`、`evaluations`、`omissions` 中的 `doc_id` 都来自输入且唯一；`evaluations` 覆盖全部候选；筛选决策与理由字段完整。
- 每个引句：`block_id` 存在；`quote` 是该块原文子串；`page`、`section` 与块一致；`char_start/char_end` 切片等于 `quote`；`quote_sha256` 一致；`evidence_index` 数量与各检查点证据数相等。
- 每个文档：用 `sq_rules.aggregate_overall` 重算总体等级与计数，必须与存储值一致；非全文文档必须为 `insufficient_evidence` 且所有检查点为 `insufficient`；`reported` 类检查点必须带证据。
- `search_summary.counts` 与候选列表实际计数一致；`contract_fill` 与顶层字段一致。

失败的典型原因：手工改写了 `quote` 但未更新定位；把摘要引句标成 `page 2`；删除了某条证据却未同步 `evidence_index`；改动了 `overall.grade` 未重算；契约字段被删除。`verify` 返回 `ok=false` 并给出具体 `issues`，据此修正后重跑。

## 5. 输入异常与处置

| 情况 | 脚本行为 | 结果中的位置 |
| --- | --- | --- |
| 文件缺失、非 UTF-8、JSON 语法错误 | 抛出带文件名的可读错误，CLI 退出码 2 | 标准输出 `error/message` |
| 候选无标题且无摘要 | 排除，`missing_metadata` | `omissions`、`reason_codes` |
| 无年份或超出年限 | 排除，`year_out_of_range` | `omissions` |
| 重复 DOI/标题 | 保留信息更全者，其余 `duplicate_record` | `omissions`、`duplicate_of` |
| 同 DOI 不同标题/年份 | 保留重复合并决定，另记冲突 | `conflicts` |
| 全文不可得/受限 | 仍参与排序，但评价全部弃权 | `availability`、`uncertainty` |
| 空候选集 | 不编造，状态 `empty_no_candidates` | `status_detail` |
