# 规则与判定 · 版本继承、保护范围与像素校验

本文件是 `scripts/gv_case.py`、`scripts/gv_verify.py` 与 `scripts/gv_png.py` 的行为说明。输入以 `/input/case.json` 与 `task.md` 为准；若本题字段或阈值不同，以题面为准并在记录中说明偏差。

## 1. 版本图与底图确认

每个版本是一条有向链：原图（root）→ 各轮修改的产出。每轮的 `base_version` 指向它要基于的版本；输入明确指定底图版本，脚本只解析、不猜测。

### 1.1 引用解析优先级

| 顺序 | 引用形式 | 例 | 解析 |
|---|---|---|---|
| 1 | 精确 id / 别名（去空格、下划线、连字符，忽略大小写） | `r1`、`v2`、`round-1` | 版本表、轮次 id、产出名 |
| 2 | 原图关键词 | `original`、`source`、`input`、`base`、`原图`、`原始`、`初始`、`v0`、`第0版` | root 节点 |
| 3 | 上一版关键词 | `previous`、`prev`、`last`、`上一版`、`上一轮`、`前一轮`、`同前` | 按轮次声明顺序取上一轮所在节点 |
| 4 | 版本号 | `v2`、`ver 2`、`version 2`、`第2版`、`2版` | 产出名编号为 2 的节点 |
| 5 | 轮次号 | `r2`、`round 2`、`第2轮`、`2轮` | 第 2 个轮次节点 |
| 6 | 裸数字 | `2` | 版本号与轮次号若指向同一节点则采用，否则报歧义 |
| 7 | 文件名词干 | `v2.png` | 去掉图片扩展名后按 1–3 解析，同时作为候选文件提示 |

- 同一别名对应多个不同节点 → `AMBIGUOUS_BASE_REF`（阻塞）。完全不匹配 → `UNRESOLVED_BASE_REF`（阻塞，列出已知版本与轮次）。
- 轮次 1 写“上一版” → `PREVIOUS_WITHOUT_PRIOR`（阻塞）。
- 底图字段缺失 → `MISSING_BASE_REF`（阻塞，给出 `suggested_base=上一轮/原图` 作为提示，不自动采用）。

### 1.2 图结构检查

- 自引用（`r2` 基于 `v2` 自己）→ `SELF_BASE_REF` 阻塞。
- 指向声明顺序中位于自己之后的轮次 → `FORWARD_BASE_REF` 阻塞（“此前已经确认”的底图不应依赖未来轮次）。
- 父链成环 → `CYCLE` 阻塞。
- 沿父链回溯得到 `inherited_rounds`（从原图到该轮底图之间的所有轮次，按顺序）。

### 1.3 继承与分支

令 `prior_confirmed` = 声明顺序在本轮之前、且状态未被标为 rejected/discarded/draft/cancelled/未确认/待确认/作废/已撤回 的轮次。

| 情况 | 判定码 | 轮次状态 | 处理 |
|---|---|---|---|
| 底图是“上一版”，且上一轮在父链中 | 正常 | ok | 上轮若是分支，本轮 `inherited_missing_confirmed` 继续携带被丢弃的轮次，附 `INHERITED_DROPPED_EDITS` 提示 |
| 显式旧版本，缺少某些 prior_confirmed 轮次，且本轮文本含 `branch/revert/rollback/分支/回退/恢复/基于旧版` | `INTENTIONAL_BRANCH` | ok_branch | 在提示词与修改记录中列出未继承的已确认修改 |
| 显式旧版本，缺少 prior_confirmed 轮次，未声明分支 | `DROPPED_CONFIRMED_EDITS` | needs_confirmation | 列出缺失轮次；先按输入澄清；若只能继续，必须在提示词与记录中醒目标注 |
| 底图来自版本表中与任何轮次无关联的外部版本 | `EXTERNAL_BASE_VERSION` | needs_confirmation（若存在 prior_confirmed）否则 ok | 继承信息不可知，记录限制 |
| 底图指向未确认轮次 | `BASE_IS_UNCONFIRMED` | 提示 | 继续但不计为已确认继承 |

### 1.4 版本文件与拿错底图检测

- 查找范围：`case.json` 所在目录、`--search-dir`（可多次）、`--input-dir`；按 hint 路径、相对路径、唯一文件名依次匹配。
- 每个节点核对文件：hint 文件存在则计算 SHA-256；`plan` 输出 `base_file/base_sha256/base_file_status`。
- 若本轮显式给出的底图文件与该版本规范文件不同：`BASE_FILE_MISMATCH`；若其哈希又等于另一个节点的版本文件：`STALE_BASE_CONTENT`（典型：声明 v2 却拿了 v1 的文件）。两者都要求改用声明版本文件或澄清，不能继续静默使用。
- 上一轮产出尚未生成时，`base_file_status=expected_from_prior_round`，属于正常执行顺序，不是错误。

## 2. 目标、保护与掩膜几何

- 支持区域：`bbox`（`[x0,y0,x1,y1]`，右下开区间）、`polygon`（≥3 点，奇偶规则）、`circle`（中心+半径）、`ellipse`（中心+rx/ry）；`targets`/`protect` 可为字符串、对象或列表。
- 单位：显式 `unit: normalized`（或 `relative`/`fraction`）或 `normalized: true` 时按宽高比例换算；否则为像素。未给单位时仅当所有坐标为 `[0,1]` 且至少一个是小数时判为归一化（全 0/1 的满幅框请显式写 `unit: normalized`）。
- `circle` 归一化半径按 `min(width, height)` 缩放；`ellipse` 的 rx/ry 分别按宽、高缩放。像素采样点为像素中心 `(x+0.5, y+0.5)`；bbox 用 `round` 后裁剪到图像范围。
- 目标无几何信息 → `NO_TARGET_GEOMETRY`（提示；可用文字+人工/模型 mask，或补齐 bbox）。几何非法（点数不足、边界倒置、完全在画外）→ `TARGET_REGION_INVALID`（阻塞）。
- 目标掩膜与显式保护几何重叠 → `PROTECT_OVERLAP_TARGET`（警告并记录重叠像素数）；默认规则：重叠部分按目标处理，其余保护项全部保持；若题面规定保护优先，则收缩目标掩膜后再执行。
- 默认保护：目标掩膜外的一切像素（其他对象、背景、坐标轴、图例、比例尺、文字标注、布局与光照风格）。

## 3. 像素校验与遮蔽回贴

- `diff` 统计：尺寸、逐像素 RGBA 变化、变化比例、最大通道差、平均绝对差；有掩膜时另算 `inside_changed_ratio` 与 `outside_changed_ratio`。
- 判定（默认阈值，可用参数覆盖）：
  - 尺寸不一致 → `DIMENSION_MISMATCH`（失败）。
  - 需要变化但整图无变化 → `NO_CHANGE`；掩膜内无变化 → `EDIT_NO_EFFECT`。
  - `outside_changed_ratio > 0.05` → `PROTECTED_VIOLATION`（失败）；`> 0.01` → `PROTECTED_DRIFT`（警告）。
- 处置顺序：① 重试生图（把违规比例、目标区域、保护清单加入提示）；② 预算不足或持续漂移时用 `composite`：掩膜内取模型输出、掩膜外严格取指定底图，再 `diff`。`--feather R` 可选羽化：先膨胀 R 像素并用盒式权重混合，仅影响目标边缘 R 像素带，报告需分别给出原掩膜外的变化；严格保护场景保持 `feather=0`。
- 继承检查：对第 N 轮最终图与底图，在前序轮次目标掩膜（减去本轮目标掩膜）上统计变化，应为 0；`audit.json` 的 `inherited_check` 记录该值。
- 只支持 8 位非隔行 PNG 解码；其它格式报 `PNGError` 并给出可读原因，不崩溃。

## 4. 不确定性与状态

- `plan.status`：有任一阻塞 → `blocked`；有 needs_confirmation 或警告 → `partial`；否则 `ok`。
- `result.status`：计划阻塞 → `blocked`；所有轮次完成且审计无失败判定且无未解决确认 → `ok`；其余 → `partial`（并列出原因）。
- 不可用信息一律显式列出：未找到的底图、未做像素校验的轮次、缺失的契约字段、环境缺少生图工具等。
