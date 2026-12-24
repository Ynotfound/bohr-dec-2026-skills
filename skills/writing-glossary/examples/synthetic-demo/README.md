# synthetic-demo example output

Fictional, self-made example generated from `assets/synthetic_case.json`
(case id `synthetic-demo-maintain`). It is not official challenge data and
does not represent any official score.

Reproduce from the skill directory:

    python -B -X utf8 scripts/tg_cli.py build --case assets/synthetic_case.json --out examples/synthetic-demo

Counts in this example: 7 terms, 3 pending items, 7 sources (8 raw entries,
1 merged route), 19 evidence records, 10 changes, 3 audit issues, 16 gloss pairs.
Self-check: ok = True, checks_run = 15, passed = 15, failed = 0.

Files:
- result.json: complete result object, including verification report, run_log, baseline, library_info, uncertainty
- terms.json / pending.json / sources.json / evidence.json / changes.json / run-log.json: side files identical to the matching keys of result.json
- summary.md: human-readable summary with 术语表 / 待补证表 / 来源卡 / 变更记录 / 既有词库资源说明 / 不确定性与未完成项
