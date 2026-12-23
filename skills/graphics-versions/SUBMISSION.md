# graphics-versions · 科研绘图·局部修改与连续版本保护

- slug: `graphics-versions`
- challenge id: `challenge-0000dcf9`
- 定位: 面向连续多轮科研绘图的局部修改，从材料里解析版本链、锁定每一轮应使用的底图，并把改动约束在目标区域内，最后生成可核对、可追溯的交付物。

## 好任务

科研绘图很少一次定稿：作者通常围绕一张主图连续提出局部修改（改配色、改图例、换标注、加子图），且每轮描述散落在中文叙述、文件名与版本号（原图 / 上一版 / v2 / 第2版 / fig2.png）里。真实风险有三类：

1. 底图选错：拿旧版本或跳轮版本当底图，前面已确认的修改被悄悄回退。
2. 保护失效：整图重绘或模型自由发挥，目标区域之外的坐标轴、数据、标注发生漂移。
3. 版本链断裂：交付物说不清每轮改了什么、基于哪一版的哪个哈希、最终图由哪几步得到。

本 skill 把流程固化为确定性离线工具链：读取 `/input/case.json`（轮次、目标区域、修改与保护要求），输出 `/app/output/result.json` 以及 `changelog.md`、`compare.png` 与每轮成品图。触发场景：用户给出多轮修图/改图记录、要求保护未提及区域、或需要核对当前底图是否最新。

## 好作品

- `SKILL.md`：触发条件、读材料与定底图的工作流、工具映射、输入输出契约、限制与合成示例。
- `references/rules.md`：版本引用别名规则、版本链判定、分支与需确认状态、判定码（`DIMENSION_MISMATCH` / `NO_CHANGE` / `EDIT_NO_EFFECT` / `PROTECTED_VIOLATION` / `PROTECTED_DRIFT`）。
- `references/contract.md`：`result.json` 字段、同义词映射、输出契约提取与 `missing_contract_fields` 约定。
- `references/prompts.md`：七段式修图提示词包（底图、目标区域、修改、保护、一致性上下文）。
- `scripts/gv_png.py`：纯标准库 PNG 编解码（8 位、非隔行、颜色类型 0/2/3/4/6、滤波 0–4）、区域栅格化（bbox / 多边形 / 圆 / 椭圆，像素或归一化单位）、掩膜膨胀、掩膜合成与像素级 diff 统计。
- `scripts/gv_case.py`：轮次与版本解析，别名/轮号/版本号/文件名词干解析，环与歧义检测，继承轮次计算，SHA-256 底图核验，计划与提示词包构建。
- `scripts/gv_verify.py`：结果组装、契约字段提取、对比图与 changelog 生成、`verify_result` 自检。
- `scripts/gv_demo.py` 与 `scripts/gv.py`：合成自测与统一 CLI（`inspect` / `plan` / `prompt` / `mask` / `diff` / `composite` / `finalize` / `verify` / `demo`）。
- `assets/demo_case.json`、`assets/branch_case.json`：标注为虚构的合成样例（三轮连续修改；含被丢弃的已确认修改与显式分支）。
- `tests/test_graphics_versions_skill.py`：20 个 unittest，覆盖像素工具、版本链、契约字段、CLI 退出码、确定性与篡改检测，全部通过。

复现命令：`python3 -B /skills/weekly-skill/scripts/gv.py demo /tmp/gv-demo`。

## 好效果

以下数字来自本仓库自造的合成样例（240×160，38400 像素，三轮修改）在同机上的自测运行；自造样例，不代表官方评分。

- 完整性：demo 的 `verify` 69/69 项通过，`status = ok`，三轮 `base_ref_how` 分别为 alias（原图）、previous-word（上一版）、alias（v2）。
- 局部性：三轮掩膜 3136 / 4092 / 768 像素，掩膜内变更比例 0.571747 / 0.765396 / 0.291667，掩膜外变更比例均为 0.0；作为对照，整图重绘路径掩膜外变更比例 1.0，触发 `PROTECTED_VIOLATION` 3/3 轮。
- 版本保护：故意用旧版当底图时，上一轮已确认修改区域有 1793/3136 像素被改回（0.571747，`inherited_ok = false`）；把同样改动合成到正确底图上，掩膜外仍有 0.052262 的漂移，同样判 `PROTECTED_VIOLATION`。
- 确定性：连续两次运行 demo 产出 18 个文件逐字节一致；原图 SHA-256 前缀 `bd0230df`，三轮成品前缀 `485fb889` / `2c6addc3` / `bc2e3994`。
- 分支判定：`assets/branch_case.json` 中 r3（显式基于 v1）报 `needs_confirmation` / `DROPPED_CONFIRMED_EDITS`（缺失 r2），r4 带分支意图词时判 `ok_branch`（缺失 r2、r3）。

已知限制：内置编解码只读写 PNG，JPG/WebP 等仅在计划阶段按文件名提示；demo 的像素差异为本地合成模拟，不含真实图像生成模型调用；别名解析是启发式规则，遇到多义引用会给出 `AMBIGUOUS_BASE_REF` 而不是猜测。
