---
name: graphics-battery
description: "电池充放电与循环性能作图：读取电池测试长表 CSV 与 JSON 作图配置，自动识别充电/放电/静置工步、换算活性物质量与容量单位、按配置口径计算比容量、容量保持率与库仑效率，并运行确定性脚本 plot_cycles.py 生成带必填 gid（chg-<n>、dchg-<n>、cyclabel-<n>、retention、ce）的 figure.svg 与 metrics.json 自检报告；缺圈、缺半圈或缺失测量值一律跳过且不插值补造。Use when a battery charge/discharge CSV + request JSON must be turned into a publication-style cycle performance SVG via `python -X utf8 plot_cycles.py <数据.csv> <要求.json> <输出目录>`, or when auditing step recognition, unit conversion, retention/CE definitions, and missing-data handling. English keywords: battery cycling plot, charge discharge curve, specific capacity, capacity retention, coulombic efficiency, SVG gid, matplotlib, missing data."
---

# 电池充放电与循环性能作图（graphics-battery）

## 适用场景（触发条件）

- 输入是一份电池测试长表 CSV（列名、列序、单位、容量记录方式可能变化）和一份要求 JSON
  （活性物质量、目标圈号、保持率基准、容量类型、库仑效率定义、图宽）。
- 需要交付：电化学性能三联图 `figure.svg`（(a) 充放电电压–比容量曲线、(b) 容量保持率、
  (c) 库仑效率），并可选给出 `figure.png` 预览与 `metrics.json` 便于核对。
- 典型说法：“按配置画充放电与循环性能图”“这批 CSV 列名和单位不统一，别认错工步”
  “缺数据的圈不要补点，也不要在图例里留下残余标注”。
- 评测入口：平台直接运行技能根目录的 `plot_cycles.py`，**不需要 AI 现场另写绘图代码**。
- 不处理：材料机理与电化学结论、峰拟合/微分容量分析、任意测试仪私有二进制原始格式、
  也不替用户修改配置指定的指标口径。

## 包内文件分工

| 路径 | 作用 |
|---|---|
| `SKILL.md` | 入口说明：触发、工作流、输入输出与限制 |
| `plot_cycles.py` | **可执行入口**（根目录，单文件，Python 标准库核心 + matplotlib 主渲染器 + 内置标准库 SVG 回退） |
| `references/rules.md` | 工步识别、单位换算、容量累计、指标口径与缺失处理的完整规则表 |
| `references/contract.md` | 请求 JSON、CSV 变体、SVG 必填 gid、metrics.json 与错误码契约 |
| `scripts/make_samples.py` | 生成 6 组**虚构**自测样例（CSV/配置/期望值）；`assets/` 与 `示例出图/` 均由它产生 |
| `scripts/verify_figure.py` | 独立复核器（纯标准库）：解析 SVG 刻度反标定、gid 集合、字体字号、几何与指标一致性 |
| `scripts/demo_bench.py` | 离线自测基准：按评测器方式子进程运行、二次运行判确定性、与朴素基线对比逐项准确率 |
| `assets/` | 虚构示例输入：`example.csv`/`example_request.json` 与双列中文宽版 `example_dual.csv`/`example_dual_request.json` |
| `示例出图/` | 由 `assets/example.csv` + `example_request.json` 预生成的 `figure.svg` 与 `metrics.json`（自造样例输出） |
| `agents/openai.yaml` | 可选的界面元数据 |

## 工作流（AI 应遵循的步骤）

1. **读输入**：确认 `<数据.csv>` 与 `<要求.json>` 路径。不要改写输入文件。
2. **运行脚本**（在技能根目录或任意目录均可，脚本无相对路径依赖）：

   ```bash
   python -X utf8 plot_cycles.py <数据.csv> <要求.json> <输出目录>
   ```

   - 正常结束退出码 0，并在输出目录写出 `figure.svg`（以及可选的 `figure.png`、`metrics.json`）。
   - 输入无法解析（缺电压列/容量列、JSON 非法等）退出码 2，仍会尽量写出 `status: error` 的
     `metrics.json`，标准错误输出 JSON 说明。
3. **读自检结果**：查看输出目录的 `metrics.json`：`status`（`ok`/`partial`）、`plotted`、
   `curves`、`cycle_metrics`、`retention`、`coulombic_efficiency`、`skipped_cycles`、`warnings`。
   需要更强校验时运行：

   ```bash
   python -X utf8 scripts/verify_figure.py <输出目录> --expected <期望值.json>
   ```

   期望值可由 `python -X utf8 scripts/make_samples.py write <场景> <目录>` 生成（仅自测用）。
4. **写平台结果**：按平台统一约定把本次实际结果写入 `/app/output/result.json`，保留题目
   给定的原有字段与 `case_id`；数值必须来自本次运行的真实输出，不要手填估计值。
5. **汇报**：用中文简述状态、已绘圈号、被跳过的圈及原因、关键告警（如缺工步列、缺测点、
   基准圈缺失）。

## 最小调用示例（自造样例）

```bash
# 1) 以包内虚构样例直接出图
python -X utf8 plot_cycles.py assets/example.csv assets/example_request.json /tmp/out_example

# 2) 独立复核（对比 make_samples 的期望值）
python -X utf8 -c "import sys; sys.path.insert(0,'scripts'); import make_samples, json; open('/tmp/exp.json','w',encoding='utf-8').write(json.dumps(make_samples.scenario('example')['expected'], ensure_ascii=False))"
python -X utf8 scripts/verify_figure.py /tmp/out_example --expected /tmp/exp.json

# 3) 无 matplotlib 环境可显式用内置标准库渲染器（仍输出 figure.svg）
PLOT_CYCLES_RENDERER=stdlib python -X utf8 plot_cycles.py assets/example.csv assets/example_request.json /tmp/out_stdlib

# 4) 离线自测基准（子进程两次运行 + 校验 + 朴素基线对比）
python -X utf8 scripts/demo_bench.py
```

## 关键规则速查（详见 `references/rules.md`）

- **工步识别**：先看工步列（`Step Type`/`工步状态`：`CC_Chg`/`CV_Chg`/`CC_DChg`/`Rest`、
  `Charge`/`Discharge`/`Rest`、`恒流充电`/`恒压充电`/`恒流放电`/`静置` 等）；无工步列或
  工步无法判定时按电流符号：正为充电、负为放电、0 为静置。静置行严格剔除。
- **CC+CV 拼接**：同一圈恒流充电与恒压充电按数据行顺序拼成一条从 0 比容量起的连续曲线
  （单列容量每工步归零时按“回落/标签切换”切块累计：`本块绝对值 + 上一块末值`）。
- **容量列**：单列（每工步归零，放电可能为负值）取绝对值累计；充/放双列按圈内累计读对应列。
  双列中某一半缺失则只处理另一半。
- **单位换算**：列名单位（`V`/`mV`、`A`/`mA`、`mAh`/`Ah`、`mAh/g` 等）先换算到 V、A、mAh，
  再用活性物质量（`mg` 乘 0.001 得 g）换算比容量 `mAh g⁻¹`。
- **保持率**：严格按 `retention_of`（`discharge` 或 `charge`）取容量，以
  `retention_base_cycle` 那一圈的该半圈容量为 100%；基准圈缺失或无效则不给任何保持率点并告警。
- **库仑效率**：严格按 `coulombic_efficiency` 定义（`discharge/charge` 或 `charge/discharge`）；
  同一圈缺充电或放电半圈（或容量无效）时不给该圈库仑效率点。
- **缺失数据**：缺圈、缺半圈、缺单个测量值一律跳过对应点/曲线，**绝不插值、不补造**；
  请求列表中数据不存在的圈必须跳过，且图例/文字中不得残留该圈圈号。
- **SVG 契约**：`svg.fonttype='none'`、Arial、5–7 pt、线性坐标轴；必填 gid：`chg-<n>`、
  `dchg-<n>`（每个半圈一条 Line2D）、`cyclabel-<n>`（图例或直接标注）、`retention`、`ce`；
  可选引线 `cyclead-<n>`。图宽按 `width_cm`（8.3 竖排或 17.1 宽排）。

## 限制与边界

- 仅覆盖题目声明的 CSV 变体：UTF-8 文本、首行表头、逗号/分号/制表符分隔、常见充放电与静置
  工步标签、V/mV、A/mA、Ah/mAh、mAh/g 单位；不解析仪器私有二进制、不识别多通道/多电芯混表。
- 时间积分回退（`mAh = |I|·Δt/3.6`）只在既无容量列且有电流+时间列时使用，精度受采样影响。
- matplotlib 缺失或渲染异常时自动回退到内置标准库 SVG 渲染器（结构、gid、标签、几何一致），
  回退会写入 `warnings` 并将 `status` 记为 `partial`。
- 所有随包样例与基准数字均为**虚构自造样例**，不代表任何官方测试集或官方评分。
- 不写入、不读取任何账号、令牌或密钥；除输入与输出目录外不访问网络。
