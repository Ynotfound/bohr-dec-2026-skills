# 逐步改写示例（自造虚构样例，不代表官方评分）

以下片段全部为自造虚构文本，仅用于展示“保护项 → 删除/重写 → 核对 → edit_map”的流程。格式与字段见 `references/contract.md`，规则编号与失败码见 `references/rules.md`。

## 示例 1（中文）：中文数词与单位等价、删除开场标签

原稿（E01，虚构）：

> E01: 值得注意的是，三座温室的两座小区未施用生物炭，有效态镉为 0.43 mg·kg-1。

改写稿：

> 3 座温室中的 2 座小区未施用生物炭，有效态镉为 0.43 mg/kg。

核对要点：

- `值得注意的是，` 命中 `zh_worth_noting`（可删）→ 删除，`edit_map.edits[0]` 为 `op=delete`、`original_span=[0,7]`、`rules=["zh_worth_noting"]`、`reason` 为“处理 AI 特征[zh_worth_noting]：删除开场标签，直接给出命题”。
- 中文数词 `三座`、`两座` 归一为 `3座`、`2座`，与改稿 `3 座`、`2 座`（阿拉伯数字+量词）匹配；已匹配的阿拉伯数字不再触发 `F_NUMBER_ADDED`。
- 单位 `mg·kg-1` 与 `mg/kg` 归一为同一单位，指数 `1` 不计为数字。
- 原稿的否定“未施用”保留，方向“为”无变化；`verdict=pass`。
- 若把 `两座` 删掉 → `F_CN_NUM_MISSING`；若平白多出 `两个小区` → `F_CN_NUM_ADDED`。

## 示例 2（中文）：过度断言降级、条件与序次

原稿（E02，虚构）：

> E02: 若土壤含水率保持在 60% 左右，该结论可推广到所有酸性土壤；处理流程分三步：首先，过筛；其次，加液；最后，振荡。

改写稿：

> 若土壤含水率保持在 60% 左右，该结论可推广到供试的酸性土壤；处理流程分三步：过筛；加液；振荡。

核对要点：

- `zh_generalize`（可推广到所有…）为 `deletable=false`：整句降级为“可推广到供试的酸性土壤”是允许的；丢失类比较对原稿屏蔽了过度断言区间，所以不报 `F_SCOPE_DROPPED`。但若新增原文没有的 `所有` 等词，仍报 `F_SCOPE_ADDED`。
- 条件“若…保持在 60% 左右”必须保留，删去“若”即 `F_CONDITION_DROPPED`；新增条件仅告警 `W_CONDITION_ADDED`。
- 删去“首先，其次，最后”是机械修饰清理，序次从 `[1,2,3]` 变为 `[]` 且未颠倒 → 不失败；若写成“最后…其次…首先…”则 `F_ORDER_REVERSED`；若只保留“首先”则 `W_ORDER_SIMPLIFIED`。
- 数字 `60%` 在删改前后保持一致，`verdict=pass`。

## 示例 3（中文）：引语、引文锚点与定义

原稿（E03，虚构）：

> E03: 定义有效态镉为 0.01 mol/L CaCl2 提取的组分；Liu 等（2019）指出“生物炭通过提高 pH 降低镉有效性”，相关归属见（图 S2）。

改写稿：

> 有效态镉指 0.01 mol/L CaCl2 提取的组分；Liu 等（2019）指出“生物炭通过提高 pH 降低镉有效性”，相关归属见（图 S2）。

核对要点：

- 把“定义…为”改写为“指…”会丢失定义结构 → `F_DEFINITION_DROPPED`，应改为保留“定义…为”或“定义为/是指”结构（如“有效态镉定义为 0.01 mol/L CaCl2 提取的组分”）。
- 引号内文本必须逐字保留 → 改动一字即 `F_QUOTE_CHANGED`；引文 `Liu 等（2019）` 与定位 `图 S2` 必须保留（`F_CITATION_MISSING`、`F_LOCATOR_MISSING`）。
- 引文须留在原分句内、紧邻所支持的论断：把 `Liu 等（2019）` 挪到“相关归属见（图 S2）”这一新分句或句末别处，锚点重合率 < 0.34 → `F_CITATION_MOVED`。
- 正确改法：仅删除可删套话/调整连接词，保留定义结构、逐字引语、引文位置与 `0.01 mol/L`、`CaCl2` 等术语。

## 示例 4（英文）：示例状态、比较基准与引文锚点

原稿（E04，虚构）：

> E04: It is generally believed that, compared with the blank control, the constructed example shows that code-switching reduces off-task talk, a pattern reported by Liu (2021).

改写稿：

> Compared with the blank control, the constructed example shows that code-switching reduces off-task talk, a pattern reported by Liu (2021).

核对要点：

- `It is generally believed that` 命中 `en_hedge_frame`（可删）→ 删除空泛引述框架，保留有依据的命题。
- `Compared with the blank control` 是比较基准（`comparator`），删去即 `F_COMPARATOR_DROPPED`；新增比较基准仅告警 `W_COMPARATOR_ADDED`。
- `constructed example` 表明示例为构造/假设材料，删去它把示例写成真实观察 → `F_EXAMPLE_ERASED`。
- `reduces` 是方向词 `down`，须保留；把 `reduces` 换成 `affects` 或 `increases` → `F_DIRECTION_DROPPED` / `F_DIRECTION_ADDED`。
- `Liu (2021)` 留在 `a pattern reported by Liu (2021)` 分句中，与 `pattern`、`reported` 等锚点单元重合 ≥ 0.34；把它挪去句首修饰别的论断或另起“as noted elsewhere, Liu (2021)”分句 → `F_CITATION_MOVED`。

## 用 CLI 复现与查看 edit_map

```bash
# 对任意上述改写做核对（drafts.json: {"E01": "..."}）
python3 -B /skills/weekly-skill/scripts/rewrite.py verify /input/case.json /app/work/drafts.json
python3 -B /skills/weekly-skill/scripts/rewrite.py assemble /input/case.json /app/work/drafts.json /app/output/result.json --fallback guarded
# 查看完整演示（四个自造样例 + DOCX 往返检查）
python3 -B /skills/weekly-skill/scripts/rewrite.py demo /app/work/demo
```

`result.json` 中每个目标的 `edit_map` 给出逐处改动的原/改区间、规则与理由；`edits` 超过 `edit_map_limit`（默认 40）条时截断并置 `truncated=true`，`edits_total` 仍为真实总数。若某处改动触及保护项，`protected_kinds` 会标出类型（如 `numbers`、`citation`、`quote`、`terms`、`locked`），请结合 `unresolved` 复核。
