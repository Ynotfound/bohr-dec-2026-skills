# examples

- `synthetic-demo/`：来自虚构输入 `assets/synthetic_case.json` 的 maintain 模式输出（自造样例，不代表官方评分）。复现：`scripts/tg_cli.py build --case assets/synthetic_case.json --out examples/synthetic-demo`
- `public-build/`：build 模式的公开建表任务，含 `input.json`、`brief.json`、`sources.json`、`source-cards/` 与生成输出 `output/`（自造样例，不代表官方评分）。复现：`scripts/tg_cli.py build --case examples/public-build/input.json --out examples/public-build/output`
