# graphics-battery 契约参考（contract.md）

本文件给出可执行入口 `plot_cycles.py` 的调用方式、输入字段、输出文件、SVG 元素命名与
错误处理。实际实现集中在一个文件 `/skills/graphics-battery/plot_cycles.py`（核心数值逻辑仅用
Python 标准库，主渲染器为 matplotlib，内置标准库 SVG 回退渲染器）。

## 1. 调用方式

```bash
python -X utf8 plot_cycles.py <数据.csv> <要求.json> <输出目录>
```

- 评测器会在提交包内直接查找并运行 `plot_cycles.py`（根目录，与 `SKILL.md` 同级），**不会**
  在运行时让 AI 另写脚本。
- 不依赖当前工作目录；不访问网络；不写输入文件；不读取环境凭据。
- 单案例限时 120 秒（实测自造样例单次 2–5 秒，见 `SUBMISSION.md`）。
- 环境变量 `PLOT_CYCLES_RENDERER=stdlib` 可强制使用内置标准库 SVG 渲染器（不需要
  matplotlib）；未设置时优先 matplotlib，若导入或渲染失败自动回退并在 `warnings` 记录。

## 2. 输入 `<要求.json>`

| 字段 | 类型/取值 | 缺省与校验 |
|---|---|---|
| `active_mass` | 正数 | 必填；缺失或 ≤ 0 → 退出码 2 |
| `active_mass_unit` | `"mg"` 或 `"g"`（另兼容 `ug`/`kg`/英文全称/中文） | 缺失按 `mg` 并告警；非法单位 → 退出码 2 |
| `cycles` | 整数列表 | 缺失则取数据中最早与最晚的有效圈并告警；非列表或非法项 → 退出码 2；重复项去重保序 |
| `retention_base_cycle` | 整数 | 缺省 1；无法解析按 1 并告警 |
| `retention_of` | `"discharge"` 或 `"charge"` | 缺省 `discharge`；无法识别按 `discharge` 并告警 |
| `coulombic_efficiency` | `"discharge/charge"` 或 `"charge/discharge"` | 缺省 `discharge/charge`；无法识别按 `discharge/charge` 并告警 |
| `width_cm` | 数值（题目范围 `8.3` 或 `17.1`） | 缺省 8.3；非法按 8.3 并告警；其它正值按实际宽度排版 |

`active_mass` 与单位换算为 `mass_g`；比容量统一输出为 `mAh g⁻¹`（= 容量 mAh ÷ mass_g）。

## 3. 输入 CSV 变体

- UTF-8（可带 BOM；另兼容 GB18030 读取），首行表头，列顺序任意；分隔符 `,`/`;`/`\t` 嗅探。
- 圈号列：`Cycle ID`、`Cycle_Index`、`cycle number`、`Cycle`、`循环号` 等；缺失时整表按
  第 1 圈处理。
- 工步列：`Step Type`/`工步状态` 等，取值如 `CC_Chg`/`CV_Chg`/`CC_DChg`/`Rest`、
  `Charge`/`Discharge`/`Rest`、`恒流充电`/`恒压充电`/`恒流放电`/`静置`；缺失或无标签时按
  电流符号（放电为负、充电为正、静置为 0）。
- 单位写在列名中：`(mAh)`、`/mAh`、`[Ah]`、`/mA.h`、`（mV）` 等括号/斜杠/下划线形式；
  支持 `V`/`mV`/`uV`、`A`/`mA`/`uA`、`mAh`/`Ah`/`uAh`、`mAh/g`、`Ah/g`。
- 容量列：单列（每工步归零，放电可能记为递减负值）或充/放双列（每圈归零累计）。
- 缺失记号（`NA`/`NaN`/`--`/空串等）保持缺失；缺圈、缺半圈、缺单点按 `references/rules.md`
  跳过，不插值补造。

## 4. 输出目录文件

| 文件 | 必需 | 说明 |
|---|---|---|
| `figure.svg` | 是 | 可编辑文本 SVG，`svg.fonttype='none'`，Arial，文字 5–7 pt，线性坐标轴 |
| `figure.png` | 否 | matplotlib 可用时附带的 300 dpi 预览；纯标准库渲染时不生成 |
| `metrics.json` | 建议（本实现总是写出） | 运行配置、列映射、曲线与指标、跳过圈与告警的结构化报告 |

脚本标准输出为一行 JSON 摘要（`status`、`renderer`、`plotted_cycles`、`warnings` 数量等）；
标准错误仅在参数/输入错误时输出 JSON 错误说明。

### 4.1 SVG 必填元素与 `gid`

| 元素 | 必填 `gid` | 约定 |
|---|---|---|
| 第 `n` 圈充电曲线 | `chg-<n>` | 一个半圈一条折线（matplotlib 为一条 `Line2D`，标准库回退为单 `<path>`） |
| 第 `n` 圈放电曲线 | `dchg-<n>` | 同上；与同圈充电同色，放电为虚线 |
| 第 `n` 圈圈号文字 | `cyclabel-<n>` | 图例中的同色圈号 `<text>`（或直接标注），仅对已绘圈存在 |
| 第 `n` 圈引线 | `cyclead-<n>` | 可选，本实现不使用 |
| 容量保持率数据点 | `retention` | 连线 + 标记点组；所有有效点位于坐标范围内 |
| 库仑效率数据点 | `ce` | 连线 + 标记点组；所有有效点位于坐标范围内 |

- 面板结构：`<g id="axes_1">`（充放电曲线）、`<g id="axes_2">`（容量保持率）、
  `<g id="axes_3">`（库仑效率）；每个面板的裁剪矩形由 `<clipPath>` 定义。
- 文字必须为可编辑 `<text>`（不转曲）；轴标签：`Specific capacity (mAh g⁻¹)`、`Voltage (V)`、
  `Cycle number`、`Capacity retention (%)`、`Coulombic efficiency (%)`。
- 图例位于 (a) 面板内（标准库 id 为 `legend_cycle`，matplotlib 为 `legend_1`），标题 `Cycle`。
- 版式：`width_cm=8.3` 竖排堆叠（宽 8.3 cm，高约 10.8 cm）；`width_cm=17.1` 宽排三列
  （宽 17.1 cm，高约 6.07 cm）。画布 `width`/`height` 单位 pt（1 cm = 72/2.54 pt）。
- 曲线与刻度由同一几何模型生成：显式刻度值、显式坐标范围、线性映射；所有曲线点位于
  坐标轴范围内。

### 4.2 `metrics.json` 字段

| 字段 | 内容 |
|---|---|
| `status` | `ok`（无告警）或 `partial`（有告警）；输入错误时为 `error` |
| `renderer` | `matplotlib` 或 `stdlib` |
| `version` | `1.0.0` |
| `config` | 归一化后的请求配置（含 `mass_g`、请求圈号、口径、图宽） |
| `inputs` | 输入文件名（仅 basename） |
| `columns` | 识别到的圈号/工步/电压/电流/时间/容量列与换算系数 |
| `cycles_present` | 数据中出现的圈号列表 |
| `plotted` | `cycles`、`chg`、`dchg` 三个已绘圈号列表 |
| `curves` | 每个已绘 `gid`：`cycle`、`kind`、`points`、`start`、`end`、`color` |
| `cycle_metrics` | 每圈 `charge_capacity_mAh_g`、`discharge_capacity_mAh_g`（无效为 `null`） |
| `retention` | `base_cycle`、`of`、`base_capacity_mAh_g`、`points`（`cycle`/`value`） |
| `coulombic_efficiency` | `definition`、`points`（`cycle`/`value`） |
| `skipped_cycles` | `{cycle, reason}`，`reason` 为 `absent_in_data` 或 `no_valid_half_curve` |
| `missing` | 行数、静置行数、缺电压/缺容量行与丢点数统计 |
| `warnings` | 中文告警列表（任何告警使 `status=partial`） |
| `outputs` | `svg`（固定 `figure.svg`）、`png`（`figure.png` 或 `null`） |

指标数值四舍五入到 4 位小数。

## 5. 平台结果 `/app/output/result.json`

- 该文件由 AI 在平台测试时按统一契约生成：保留题目给定的字段与 `case_id`，把本次运行实际
  产出的图稿与数值结果写入对应字段，不要改写评分字段、不要编造数值。
- `result.json` 与技能包内的 `metrics.json` 不是同一文件：前者是平台统一契约，后者是本
  脚本的可选自检报告；`SUBMISSION.md` 只是提交说明，不替代 `result.json`。

## 6. 错误与降级

| 情形 | 行为 |
|---|---|
| 参数不足 | 标准错误输出 usage JSON，退出码 2 |
| CSV 不存在 / JSON 不存在或非法 / 非对象 | 写 `status: error` 的 `metrics.json`，退出码 2 |
| 缺电压列或容量列 | `InputError` 列出候选列名与可用表头，写 error metrics，退出码 2 |
| `active_mass` 非法 / `cycles` 非法 / 单位非法 | `InputError`，写 error metrics，退出码 2 |
| 缺圈/缺半圈/缺测点/基准缺失 | 正常退出 0，跳过对应输出并写入 `warnings`，`status=partial` |
| matplotlib 不可用或渲染异常 | 自动回退标准库 SVG 渲染器，追加告警，退出码 0 |

## 7. 确定性

- matplotlib 固定 `svg.hashsalt='graphics-battery-v1'` 并去除保存日期元数据；
- 标准库渲染器无随机数与时间戳；数值计算不依赖字典/集合遍历顺序的随机性；
- 同一输入、同一渲染器两次独立运行得到字节一致的 `figure.svg` 与 `metrics.json`。
