# graphics-curve 提交说明（v3 改进版）

题目：科研绘图·曲线图片的数据恢复与可编辑重绘（challenge-c429b75d）。
运行方式：读取 `meta.json` 与曲线/柱状图片，输出 `data.csv`、`figure.svg`、`result.json` 三件产物；不覆盖平台统一约定的 `result.json`。

## 本次改进（v3）：根因诊断与修复

v1、v2 两次提交（attempt 179384、179461）均为 16.7 分 failed，反馈为评分器没有找到完整、真正推导出的解答。逐行复核旧实现后定位到以下根因，并在 v3 重写为确定性的纯标准库实现（`scripts/curve_core.py` 约 89 KB，替换原来的 `curvelib.py` 约 103 KB + `synthviz.py`，删除 `assets/demo_specs.json`）：

1. **刻度对齐搜索不完整、不区分主次刻度**：旧逻辑在 log 轴（主刻度 4 个、次刻度 24 个，共 28 个）下只覆盖小间隔索引组合，等距次刻度形成的假对齐（残差约 0.2 px）会压过真实主刻度对齐，导致整轴标定平移，而自检仍报 OK（静默错值，最大误差 37.6%）。v3 改为：检测刻度时记录"刻度强度"（墨迹长度，主刻度 4-5 px、次刻度 2-3 px），匹配时枚举均匀索引步长 / 直接对应 / 滑动偏移 / 锚点对四种候选，以 `(匹配数, 强度权重和, -残差, -区间先验罚, 跨度)` 评分并支持提前退出；log 轴误差从 37.6% 降到 0.38%。
2. **网格线渗入曲线掩码**：浅灰网格线（#cccccc）落在"背景→数据色"混合线段容差内，被当作曲线像素，导致曲线追踪出现水平平台（最大误差 26%）。v3 在掩码判定中加入相对残差上限 `res <= max(14, 0.30·t·|d|)`；网格样例误差从 26% 降到 0.69%，与无网格样例逐点一致（纯 PNG）。
3. **柱状图图例列并入柱分组**：旧实现按列连通块分组，把与柱子同色的图例色块列算进柱子，柱数/柱位出错。v3 只接受"下沿触及基线（±4 px）、高 ≥2 px、连续列宽 ≥2"的分组并取中位数，与图例的上下位置和列重叠无关；x 位置取组内列中心并就近吸附到刻度。
4. **SKILL.md 流程臃肿**：v1/v2 的说明面向旧子命令（inspect/demo/auto/override、`/skills/...` 等路径），AI 执行者难以照做。v3 精简为三步最小流程：探测输入 → 一条默认命令 → 校验并汇报。

## 好任务

- 任务定义清晰、可自动核验：输入图片 + `meta.json`，要求恢复每个系列的数据点并重绘为"文本与数据对象真正可编辑"的 SVG，同时给出 `data.csv` 与平台契约的 `result.json`，四个评分维度（系列分离与坐标标定、数据合理性、SVG 对应关系、可编辑性）都能由产物客观检查。
- 支持范围明确：2D 折线图（含图例、网格、对数 y 轴、多条曲线）与竖向柱状图（分组柱）；轴标定支持 linear / log / 框高比例三种 y 轴类型，并兼容多种 meta 字段别名。
- 任务有真实科研场景价值：论文插图只有位图时，需要把数据点和图重新变成可编辑对象；纯视觉恢复存在像素级不确定性，`result.json` 的 `uncertainties` 如实声明来源与误差量级。

## 好作品

- 交付包（11 个文件，约 0.15 MB，全部为文本文件）：`SKILL.md`、`SUBMISSION.md`、`digitize.py`（包根入口，与 `scripts/digitize.py` 等价）、`scripts/digitize.py`（CLI 与自动发现）、`scripts/curve_core.py`（检测/标定/提线/提柱/SVG 生成/自检）、`scripts/imgio.py`（PNG/JPEG 解码，优先 Pillow，否则纯标准库）、`references/contract.md`（CLI 与字段契约）、`references/algorithms.md`（算法说明）、`agents/openai.yaml`、`GITHUB_URL.txt`、`LICENSE.txt`。
- 零第三方依赖即可运行（仅标准库：zlib/struct/json/math/re/等），离线、确定性输出（两次运行三件产物逐字节一致），Python 3.10 语法兼容，可从任意 cwd 调用。
- 默认行为稳健：`python3 -B <skill>/digitize.py <图片> <meta.json> <输出目录>` 始终可用；无参数时自动在 `GC_INPUT_DIR`、`/input`、`/app/input`、`/data/input`、`./input`、当前目录寻找图片与 meta，并写入 `--out`、`GC_OUTPUT_DIR`、`/app/output` 或 `./output`；任何缺失、损坏图片或非法 meta 仍写出三件产物（`status: "error"`）并退出 0。
- 自检：内置 `verify <输出目录>` 往返核验：CSV 表头固定 `series,x,y`、数值有限、SVG 为合法 XML、无 `<image>`/base64、每个系列的矢量对象数量与 CSV 行数一致。
- 测试：`repo/tests/test_graphics_curve_skill.py` 用纯标准库 PNG 写出器 + 5×7 点阵字模生成虚构合成图（不依赖 matplotlib / Pillow），共 **16 个用例**，在 `repo` 目录下执行 `python -B -X utf8 -m unittest discover -s tests -p "test_graphics_curve_skill.py" -v` **全部通过（16/16，约 33 秒）**。覆盖：包根与 scripts 两个入口、显式三参数/交换参数/目录参数/`--input-dir --out`/无参数自动发现、线性折线、含次刻度对数折线、网格折线、分组柱状图（图例色块与柱列重叠回归）、框高比例 y 轴、SVG 可编辑性（`<text>` 含刻度/轴名/标题/图例、polyline/rect 数与 CSV 行数一致、无 `<image>`）、CSV 一致性、两种不同图表输出显著不同、meta 别名与颜色格式变体、确定性、缺失/损坏图片与非法 meta 兜底、`verify` 返回码 0/3、`--help`/`--quiet`。
- 文档与描述符合规范：`SKILL.md` YAML frontmatter 可严格解析（name + 中文 description 引号包裹）；安全与整洁：不含绝对盘符路径、账号信息或二进制文件。

## 好效果

自造样例，不代表官方评分。以下所有样例图片均由合成数据渲染（虚构），不来自官方评测集。

**A. 纯标准库合成图（虚构，随测试一起生成；从无关目录、只读式挂载副本运行包根 `digitize.py`）**

| 样例（虚构） | 尺寸 | 标定方法（x / y） | 恢复系列 | 最大归一化误差 | 平均误差 | 最低覆盖率 | 单次耗时 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 线性折线（2 系列 + 图例） | 640×420 | detected_ticks / detected_ticks | 2（各 517 点） | 0.32% | 0.08% | 100% | 1.47 s |
| 同上 + 灰色网格 | 640×420 | detected_ticks / detected_ticks | 2（各 517 点） | 0.32% | 0.08% | 100% | 1.36 s |
| 对数 y 轴折线（4 主刻度 + 24 次刻度） | 640×420 | detected_ticks / detected_ticks(log) | 2（各 517 点） | 0.70% | 0.14% | 100% | 1.45 s |
| 分组柱状图（2 系列 × 5 柱，图例与柱列重叠） | 800×500 | detected_ticks / detected_ticks | 2（各 5 柱） | 0.24% | 0.15% | 100% | 1.73 s |

说明：误差定义 = |恢复值 − 真值| / 坐标轴量程（log 轴取 log10 量程）；覆盖率 = 真值采样点中在 x 容差内找到对应恢复点的比例。柱状图 10 根柱的 x 全部吸附到正确刻度、数值最大偏差 0.24%。框高比例 y 轴用例（`frame_height_ratio`）通过同一测试文件的断言（最大误差 <2%）。

**B. matplotlib 渲染探针（虚构，13 例，含 PNG 与 JPEG 质量 85、150 dpi、隐藏上/右边框、百分比刻度、2 刻度窄 log 轴等）**

- 折线/网格/JPEG：最大误差 0.69%（`line-linear`、`line-linear-grid`、`line-linear-jpg` 同为 0.69%，覆盖率 100%）。
- 对数轴：`line-log` 0.38%（覆盖率 100%）；`line-log-jpg` 0.71%（覆盖率 98.8%）；仅 2 个主刻度标签的窄 log 轴 0.94%。
- 柱状图：`bar-linear` 0.23%（5+5 柱全部正确）；3 系列分组柱 ≤0.25%（3×3 柱全部正确）；框高比例柱状图 0.27%。
- 多系列与遮挡：3 系列折线 ≤0.87%；4 系列百分比刻度 ≤0.79%（图例遮挡处曲线覆盖率 81–100%）；隐藏上/右边框且曲线在图例处被遮挡的 `line-nospines` ≤2.22%（覆盖率 93.5%）；无刻度仅 meta 范围 0.47%。

**C. 产物与稳定性检查**

- SVG：`viewBox` 与图片尺寸一致；`<text>` 元素包含刻度标签、轴名、标题、图例名（线性折线 17 个文本元素，柱状图 16 个）；数据对象为 `<polyline>`/`<rect>` 并带 `data-series`；不含 `<image>`、`data:image`、`base64`。
- 坏输入：缺失图片、损坏图片（非 PNG 字节）、非法 JSON meta 三种情况均退出 0，写出三件产物，`result.json` 的 `status` 为 `error`、`error` 与 `uncertainties` 非空，`data.csv` 仅表头，`figure.svg` 仍为合法可编辑 SVG。
- 无参数自动发现（`GC_OUTPUT_DIR` 指向输出目录、cwd 含 `input/`）：退出 0，`status: completed`，写出三件产物。
- 确定性：同一输入两次运行 `data.csv`、`figure.svg`、`result.json` 逐字节相同；折线图与柱状图两份输出（CSV/SVG/result.json 的系列名、对象类型、点数）明显不同。
- `verify`：正常产物返回码 0 且 `ok: true`；空目录返回码 3 且列出问题。

## 使用方式（SKILL.md 摘要）

1. 探测：`ls -la /input`，读取 `meta.json`（或 `case.json`）了解系列、颜色与坐标轴。
2. 执行一条命令：`python3 -B "<skill>/digitize.py" /input/chart.png /input/meta.json /app/output`（或 `--input-dir /input --out /app/output`；无参数时自动发现）。
3. 校验并汇报：`python3 -B "<skill>/digitize.py" verify /app/output`，阅读 `result.json` 的 `status`、`axes`、`series`、`uncertainties`。

## 已知限制

- 数据为像素级视觉估计：一般误差约 0.5–1 px 对应量（典型 <1% 量程），在图例完全遮挡曲线、曲线贴合边框等情况下局部误差可达约 2%。
- 仅支持 2D 折线图与竖向柱状图；仅支持 x 线性轴；堆积柱、水平柱、3D、带误差棒/散点标记的图不在支持范围内。
- 图例遮挡区域无法恢复真实曲线，只能按缺口插值或以已恢复列近似；JPEG 压缩会带来少量边缘像素丢失（覆盖率可能略低于 100%）。
- 标定依赖已识别的刻度或坐标框；若坐标框缺失且无刻度、meta 也无范围，则退化为归一化标定并在 `uncertainties` 中声明。
