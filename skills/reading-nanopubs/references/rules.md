# 规则表、字段字典与受控词表（reading-nanopubs 1.0.0）

本文件是 `scripts/nano_core.py` 与 `scripts/nano_check.py` 的规则说明；脚本改动须与此同步。

## 1. 段落与定位

- 每段：`id`（缺省自动 `p1..pn`，重复时追加 `-2`）、`page`（整数或 null）、`section`（字符串或 null）、`text`。
- `text` 做空白规范化：`\r\n`→`\n`，任意连续空白折成单个空格并去首尾空白（`norm_rule: collapse_whitespace`）。**所有 `char_start` / `char_end` 都是相对这段规范化文本的半开区间 `[start, end)`**，满足 `text[start:end] == snippet`。
- 页标记识别：换页符 `\f` 递增页码；行级 `[page 3]`、`Page 3`、`--- page 3 ---`、`<!-- page 3 -->` 设定当前页；行内 `[page 3]` 被移除文本但不改页（保守处理，记入 `ingestion` 说明）。

## 2. 断言字段字典

| 字段 | 含义 | 来源 |
| --- | --- | --- |
| `claim_id` | `C001` 起按段落顺序与偏移排序的唯一编号 | 规则 |
| `nanopub_id` | `urn:nanopub:claim:<sha256 前 12 位>`，输入为 `case_id|paragraph_id|char_start|char_end|text` | 确定性哈希 |
| `text` | 断言文本；逐字等于证据片段，或 `继承主语 + " " + 子句片段` | 原文 |
| `subject` | 主语名词短语（启发式），无法识别为 null | 规则 |
| `relation` | 受控关系词（见 §3），无法映射为 `states` | 规则 |
| `relation_group` | 关系所属语义组 | 映射表 |
| `object` | 宾语/数值/比较对象（启发式），无法识别为 null | 规则 |
| `negation` | 子句含否定词（not/no/never/without/failed to 等） | 规则 |
| `qualifiers` | 条件、剂量、温度、时长、样本量、pH 列表，每项含 `type` / `text` / `char_start` / `char_end` | 规则 |
| `evidence` | `snippet`、`paragraph_id`、`page`、`section`、`char_start`、`char_end`、`sentence_index` | 原文切片 |
| `evidence_type` | `direct`（直接报告）或 `indirect`（推论/模糊） | 规则 |
| `hedges` | 命中的模糊词列表（去重保序） | 规则 |
| `split_kind` | `root` / `semicolon` / `coord` / `contrast` / `causal` / `inference` | 切分 |
| `subject_inherited` | 主语是否继承自同句前一子句 | 规则 |
| `context_span` | 继承主语时的前子句区间（`snippet` + 偏移），用于数字支撑核对 | 规则 |
| `confidence` | `{level, basis}`，规则分级不是概率 | 规则 |
| `checks` | 该断言命中的检查码列表 | 规则 |
| `extraction_method` | `heuristic-rules 1.0.0` | 常量 |

## 3. 受控关系词表（17 项）

| 关系 | 组 | 触发线索（小写正则，按下列顺序首个命中；`outperforms` 先于 `increases` 以捕捉 `higher than`） |
| --- | --- | --- |
| `no_effect` | quantitative | no (significant) change/difference/effect/loss；did not change；not significantly；unchanged；comparable |
| `inhibits` | quantitative | inhibit*；suppress*；block |
| `activates` | quantitative | activat*；catalyz* |
| `outperforms` | comparative | outperform*；superior to；better than；higher than；greater than；more … than；exceed…that |
| `enhances` | quantitative | enhanc*；improv*；promot*；boost*；optimi[sz]*；facilitat* |
| `increases` | quantitative | increas*；higher；greater；elevat*；ris(e/es/ing/en)；grew；gain*；upregulat* |
| `decreases` | quantitative | decreas*；lower；reduc*；diminish*；declin*；fell；drop*；downregulat*；remov*；loss |
| `causes` | causal | caus*；attribut* to；due to；responsible for；as a result；because |
| `leads_to` | causal | lead(s/ing) to；led to；result(s/ed/ing) in |
| `associated_with` | comparative | correlat*；associat*；related to；linked to；coincid* |
| `contains` | descriptive | contain*；consist* of；compris*；composed of；made of/from |
| `equals` | comparative | equal(s/led) to；matches the |
| `suggests` | epistemic | suggest*；imply/implic*；consistent with；likely |
| `indicates` | descriptive | indicat*；demonstrat*；reveal*；confirm* |
| `shows` | descriptive | show(s/ed/n/ing)；display*；exhibit*；present a/an/the |
| `has_value` | quantitative | 无词表命中但子句含“数值+单位”（`QUANT_RE`） |
| `states` | descriptive | 以上皆未命中且非推论/因果子句（通用兜底，记 `RELATION_GENERIC`） |

推论切分（`split_kind=inference`）默认 `suggests`；因果切分（`causal`）默认 `causes`；`outperforms` 位于 `increases` 之前。

## 4. 分句与切分规则

1. 句末符号 `.` `!` `?` `。` `！` `？`；`.` 前后均为数字时视为小数点；缩写表（`et al.`, `e.g.`, `i.e.`, `vs.`, `Fig.`, `Eq.`, `approx.`, `ca.`, `cf.`, `Dr.`, `No.`, `Ref.`, `etc.`, `Tab.`, `Sec.` 等）与单字母首字母不切；后随非空白且为小写时不切。
2. 括号 `()` `[]` `{}` 深度不为 0 的位置不切。
3. 切分模式与条件（左、右片段均需 ≥ 12 字符）：
   - `;` / `；` → `semicolon`（无条件）。
   - `, and` / `, but` / `, yet` → `coord`；左、右均需命中谓语线索（`VERB_RE`）。
   - `, whereas` / `, while` / `, but` / `, however,` / `, in contrast,` / `, by contrast,`（`whereas`/`while` 可无逗号）→ `contrast`；两侧均需谓语。
   - `, (which) suggest(s|ing|ed) (that)` / `indicate…` / `imply…` / `confirm…` / `demonstrate…` / `reveal…` → `inference`；左侧需谓语，右侧不限。
   - `therefore` / `thus` / `hence` / `consequently` / `because` / `since` / `leading to` / `resulting in` / `causing` → `causal`；左侧需谓语，右侧需谓语或以 `-ing` / `to` 开头。
4. 引导词随切分一起从右侧子句剥离（`suggesting that ` 等不进入断言文本）。
5. 每个子句再去掉首尾的空白与 `,;:.!?`。
6. 指代继承：`split_kind != root`、同句存在前一子句主语、且子句以谓词开头（`VERB_RE.match` 在位置 0）→ `subject = 前一子句主语`，`subject_inherited = true`，`text = subject + " " + snippet`，`context_span` 记录前一子句。

## 5. 证据、证据类型与置信度

- 证据片段 = 子句在段落文本中的逐字切片（最小充分：整句或更小的子句单元），不做摘要、不改写。
- `evidence_type = indirect` 当且仅当 `split_kind == inference`，或子句命中 `INFERENCE_RE`（suggest/indicate/imply/likely/probably/possibly/may/might/could/consistent with/appears to/seems to/presumably/uncertain/unclear）或存在 `hedges`。否则 `direct`。
- `hedges` 词表：may, might, could, possibly, probably, likely, appears to, seems to, suggests, suggesting, proposed, potentially, approximately, roughly, presumably。
- 置信度分级（规则，非概率）：
  - `low`：存在未支撑数字，或（`indirect` 且（`relation == states` 或存在 hedges））。
  - `high`：`direct`、`relation != states`、无 hedges、无未支撑数字、`len(text) <= 220`。
  - `medium`：其余。
- `confidence.basis` 逐项列出：`direct_evidence` / `inference_marker`、`verbatim_evidence` / `composed_subject_inheritance` / `non_verbatim_text`、`relation_mapped` / `relation_generic`、`numeric_supported` / `numeric_unsupported` / `no_numeric_values`、`hedge:<词>`、`qualifiers:<n>`。

## 6. 数字、限定语与不确定性

- 数字识别 `NUM_RE`：`-?\d+(\.\d+)*([eE][-+]?\d+)?`（允许千分位逗号与 Unicode 负号）。比较前规范化：去逗号、`%g` 12 位有效数字（`41.0` 与 `41` 视为同一数值）。断言中的每个数字必须出现在证据片段（或继承主语的 `context_span`）里，否则记 `NUMBER_UNSUPPORTED`。
- 数量短语 `QUANT_RE`：数值 + 单位（温度 °C/°F/K、%、mg/g、mL、mM、µM、nm、min、h、d、m2/g、times、fold 等）。
- 限定语：`under/in/at/during/after/before/upon/with/without/using/when/for/from` 引导、到逗号/分号/句号或 60 字符为止的短语，按内容分类为 `sample_size`（`n = 5`）、`temperature`、`dose_or_concentration`、`duration`、`ph`、`condition`（under/in/at/when/after/before/during 开头）、`context`（其余）。每条断言最多 4 个，按出现顺序去重。
- 去向：规范化文本（小写、合并空白、去首尾标点）相同的断言只保留首条，其余进 `duplicate_groups`；同主语同关系且各含单个数量的断言若数值不同，记 `possible_numeric_conflict`（不裁决）。

## 7. 质量检查码

| 码 | 级别 | 判定 |
| --- | --- | --- |
| `EVIDENCE_NOT_AT_OFFSETS` | error | `paragraph_text[start:end] != snippet` |
| `EMPTY_EVIDENCE` | error | 证据片段为空 |
| `CLAIM_NOT_VERBATIM` | warn | `text` 既不等于 `snippet`，也不是 `inherited_subject + " " + snippet` |
| `NUMBER_UNSUPPORTED` | warn | 断言中的数字不在支撑片段内 |
| `OVERBROAD_CLAIM` | warn | `len(text) > 260` |
| `EVIDENCE_TOO_LONG` | warn | `len(snippet) > 320` |
| `RELATION_GENERIC` | info | `relation == states` |
| `INFERENCE_INDIRECT` | info | `evidence_type == indirect` |
| `SUBJECT_INHERITED` | info | 主语继承自前一子句 |
| `HEDGE_PRESENT` | info | 命中模糊词 |
| `REPORTED_GAP` | info | 原文自述 uncertain/unclear/not reported/needs further studies |
| `DUPLICATE_CLAIM` | info | 与更早断言规范化文本相同 |
| `NUMERIC_CONFLICT` | info | 同主语同关系数量值不同 |

状态判定：存在 error → `failed`；无断言 → `cannot_determine`；存在 warn 级检查或 warn 级不确定性 → `partial`；否则 `success`。
