# assets 说明（全部为虚构自造样例）

本目录下所有 CSV 与 JSON 均由 `scripts/make_samples.py` 生成，**全部数据为虚构合成值**，
不对应任何真实电池实验或官方测试材料，仅用于演示调用与自测：

| 文件 | 生成场景 | 特点 |
|---|---|---|
| `example.csv` | `example` | 英文表头、单列容量每工步归零（CC+CV 拼接）、含静置行、1 圈缺放电半圈、若干 `NaN`/`--` 缺测点 |
| `example_request.json` | `example` | 3.27 mg、请求圈 `[1, 2, 5, 9]`（9 不存在）、保持率基准 1（放电）、`discharge/charge`、8.3 cm |
| `example_dual.csv` | `dual_chinese_wide` | 中文表头与全角括号单位（`电压（mV）`、`充电容量（Ah）` 等）、充/放双列累计、第 4 圈缺充电半圈 |
| `example_dual_request.json` | `dual_chinese_wide` | 2.5 mg、请求圈 `[1, 2, 5, 7]`（7 不存在）、保持率基准 2（充电）、`charge/discharge`、17.1 cm |

- 其余 4 个自测场景（无工步列按电流符号、负值放电与 mV/Ah、局部缺失与单行充电、充电保持率
  基准 2）不随包存放 CSV，可用脚本即时生成：

  ```bash
  python -X utf8 scripts/make_samples.py list
  python -X utf8 scripts/make_samples.py write partial_missing /tmp/gb_samples
  python -X utf8 scripts/make_samples.py all /tmp/gb_samples
  ```

- `示例出图/figure.svg` 与 `示例出图/metrics.json` 是用本目录 `example.csv` +
  `example_request.json` 预生成的展示输出（同样属于自造样例）。
- 数值单位与规则见 `references/rules.md` 与 `references/contract.md`。
