# writing-latex workflow for LaTeX authoring and compilation tasks

This skill targets tasks where an agent must inspect, repair, verify, build or deliver LaTeX sources under a task book and an output contract. Everything is offline, needs only Python 3.8+ standard library and works from any current directory; no TeX installation is assumed.

## 1. Runtime layout

When installed as a skill, `SKILL_DIR` is the directory containing `SKILL.md` (official location `/skills/weekly-skill`; in this repository `skills/writing-latex`). Fixed harness paths: `/input/case.json` (runtime input, may also be `/input/task.md` or extra files), work directory `/app/work`, output directory `/app/output`. The zero-argument command is:

```sh
python3 "${SKILL_DIR}/scripts/latexcheck.py" run
```

It reads `/input/case.json` (and `/input/task.md` when present), works under `/app/work`, and writes `/app/output/result.json` plus `report.md`, `audit.json`, `plan.json`, `compile.json`, `log_report.json`, `references.json` and the delivered `repaired/` tree. All paths can be overridden with `--case`, `--task`, `--output`, `--work`, `--project`, `--spec`, `--main`, `--log`, `--fields`, `--input-dir`, `--no-compile`, `--compile-timeout`.

## 2. What `run` does, in order

1. Creates the output directory and immediately writes an honest early `result.json` (`status: partial`, `summary.early: true`) so a valid partial artifact exists even if later work is interrupted.
2. Loads `case.json` tolerantly: invalid JSON or a non-object root is recorded as an input error and the run continues to a final `blocked` result that explains it.
3. Discovers the project (`tex_case.discover`): embedded file contents or logs in case fields, the `output_contract` spec, a project directory referenced by path fields, `environment/resources.yaml` relative to its own directory (and its parent), a `main.tex` hint, `*.tex` sources scanned in `/input`, and a `.tex`/log outside `/input`. Embedded files are materialized under `/app/work/embedded_files/` and embedded logs under `/app/work/embedded_logs/`.
4. Copies the discovered project files (text, `.tex`, `.bib`, graphics, data; case/task/resources files excluded) to `/app/work/project` and audits them with the optional template spec.
5. Runs automatic repair into `/app/work/repair` (only when a main document was found) and delivers `repaired/`, `changes.json`, `manifest.json`, `report.json`. When no input project is found but `/app/output/repaired/` already holds authored `.tex` files (or `/app/output` top-level `.tex`/`.bib`/`.sty`/`.cls`/`.bst`/`.def`/`.clo` files are copied there), that tree is adopted as `authored_deliverables`: it is audited, `manifest.json`/`changes.json`/`report.json` are generated for it, and the delivery mode is recorded under `inputs.delivery_mode`.
6. Adopts manual edits: if `/app/output/repaired/` already exists from an earlier run, differing files are preserved, `hand_edits.json` records unified diffs (`hand-edits/1`), `manifest.json` is regenerated from the delivered tree, and extra delivered files are recorded. Restoration is never silent: missing baseline files are restored and listed.
7. Re-audits the delivered tree and verifies it (five checks for hand-edited trees, the four standard checks otherwise, or `verification_ran`/`delivered_project_audited`/`no_remaining_fixable`/`no_blocking_errors`/`manifest_generated` for authored deliverables).
8. Gathers material text from the input directory (excluding case/task/output/work), extracts word/character limits from `case.json` and `task.md`, parses the supplied or discovered compiler log and correlates errors with source lines and `kind`/`hint`, builds the references report and the build plan, and writes `writing_report.json` (title/abstract text, word counts excluding bibliography blocks, constraint checks from nested/list/range/Chinese phrasings, structure/citation/number-provenance checks, and itemized `source_mapping` maps).
9. Attempts a real compile only when the planned engine (or a same-family fallback such as `xelatex`/`lualatex`/`pdflatex`) exists on `PATH` and `--no-compile` is not given; otherwise `compile.attempted` is false with an explicit reason such as `real compilation was skipped (--no-compile)` or `tools not found in PATH: pdflatex`. The helper runs diagnose first (stops early when the log already has errors), runs bibtex/biber only when available (missing tools are noted in `bib_note` and do not fail the run), builds, and resolves references only when the log suggests a rerun (at most three passes, default 60 s timeout per step). `compile.succeeded` requires a real attempt, a clean log (0 errors) and a produced PDF; child processes get an empty stdin so TeX cannot hang on prompts; the engine version is parsed from the log banner into `compile.engine_version` and `environment.engine_version`; `compile.json` records no wall-clock timings so repeated runs are byte-identical. A failed compile makes the status `blocked`; a successful one records `build/` artifacts.
10. Emits the final `result.json`: case_id preserved, all detected `output_contract` fields preserved and auto-filled, unfilled fields left `null` and explained in `uncertainty`, and `report.md` rendered from the same data.

Any unexpected exception inside the pipeline is caught: the run still writes a valid `blocked` `result.json` whose `error` names the failure and whose `uncertainty` explains it.

## 3. Mapping the output contract

`emit_result` searches `case.json` (including nested `case`/`task`/`input`/`data`/`instance`/`problem` objects) for contract keys `output_contract`, `outputs`, `output`, `expected_output`, `expected_outputs`, `deliverables`, `result_schema`, `contract`. Contract values may be a dict, list, comma/semicolon string, or a JSON-Schema-style wrapper (`properties`/`required`/`fields`/`optional`). Fields whose names match the keyword table in `references/rules.md` are filled automatically (summary, verification, changes, artifacts, repaired project, log report, references, issues, plan, compile, environment, sources, manual review, uncertainty, delivered TeX). The rest stay `null` with a warning in `unfilled_contract_fields`.

Fill gaps explicitly with:

```sh
python3 "${SKILL_DIR}/scripts/latexcheck.py" fill --fields values.json
```

`fill` patches `/app/output/result.json` by default (or `--result path`), keeps `case_id` even if the patch tries to change it, adds unknown keys to `contract_fields` with a warning, and recomputes `contract_fill`, `unfilled_contract_fields`, `status`, `summary` and `report.md` when it sits next to the result.

## 4. Fixing remaining issues and finishing

- Trust automatic edits only when `verification.ok` is true and the checks (`manifest_match`, `replay_match`, `no_remaining_fixable`, `no_introduced_errors`) pass. `changes.json` lists each line touched; `changes_applied` equals `len(changes)`.
- Fix remaining errors from `manual_review` or the audit directly in `/app/output/repaired/`. Typical manual fixes:

| issue | example | fix |
| --- | --- | --- |
| DOUBLE_SCRIPT | `x__i = 1` | brace the subscript: `x_{i} = 1` |
| MATH_DOLLAR_ODD | `$E = mc^2.` | close the math shift: `$E = mc^2$` |
| TABULAR_TOO_MANY_COLS | extra `&` cell in a row | drop or merge the extra cell |
| CITE_UNDEFINED / REF_UNDEFINED | key missing from `.bib` or label missing | add the entry/label or correct the key |
| BIB_MISSING | `.bib` file not found | add the file or fix `\bibliography` |

- Re-run the zero-argument `run` command (or `latexcheck run --case ... --output ... --work ...`). The existing `repaired/` tree is treated as adopted hand edits: differences are diffed into `hand_edits.json`, the manifest is regenerated, verification re-audits the delivered tree, and the status becomes `complete` once the gate is not blocked and all contract fields are filled.
- Compilation honesty: never state that a PDF was produced unless `compile.succeeded` is true with `pdf_produced: true` and `pdf_file` points to a real artifact. When no TeX distribution is available, the result stays static-verified with `compile.attempted: false` and the reason recorded in `compile.reason` and `uncertainty`.

## 5. Verification checklist before finishing

- `status` reflects reality: `blocked` with a reason, `partial` with unfilled fields listed, or `complete` with every contract field non-null.
- `report.md` sections match `result.json` (Audit, Automatic changes, Manual review, Compiler log, Build plan, References, Writing checks, Real compilation, Artifacts, Sources, Uncertainty). The Writing checks section lists word counts, constraint checks with observed/limit/pass, failed checks, number verification and traceability counts, or states that no writing report was built.
- `result.json` preserves original `case_id` and every `output_contract` field name (types from the contract object are kept for filled values).
- Deliverable paths in `target_artifacts` exist under the output directory; JSON is UTF-8 without BOM, LF newlines, sorted keys.
- Determinism: re-running `repair` into a fresh directory yields byte-identical `changes.json`, `manifest.json` and `report.json`.
- File hygiene: no `__pycache__`, `.pyc` or temp files in deliverables.

## 6. Other subcommands

For step-by-step inspection or debugging the library directly:

```sh
python3 "${SKILL_DIR}/scripts/latexcheck.py" brief   --case /input/case.json --task /input/task.md --input-dir /input
python3 "${SKILL_DIR}/scripts/latexcheck.py" compose --plan plan.json --out /app/output/repaired
python3 "${SKILL_DIR}/scripts/latexcheck.py" writing --project /app/output/repaired --materials materials.txt --case /input/case.json --task /input/task.md
python3 "${SKILL_DIR}/scripts/latexcheck.py" inspect --project /path/to/project --spec spec.json
python3 "${SKILL_DIR}/scripts/latexcheck.py" check   --project /path/to/project --spec spec.json
python3 "${SKILL_DIR}/scripts/latexcheck.py" repair  --project /path/to/project --spec spec.json --out /tmp/wl-out --verify
python3 "${SKILL_DIR}/scripts/latexcheck.py" verify  --out /tmp/wl-out --spec spec.json
python3 "${SKILL_DIR}/scripts/latexcheck.py" log     --log build.log --project /tmp/wl-out/repaired
python3 "${SKILL_DIR}/scripts/latexcheck.py" plan    --project /tmp/wl-out/repaired --spec spec.json --json /tmp/wl-out/plan.json
python3 "${SKILL_DIR}/scripts/latexcheck.py" emit    --case /input/case.json --out /tmp/wl-out/result.json --repair-out /tmp/wl-out --plan /tmp/wl-out/plan.json --log build.log --spec spec.json
python3 "${SKILL_DIR}/scripts/latexcheck.py" compare --project /tmp/wl-out/repaired --log build.log
python3 "${SKILL_DIR}/scripts/latexcheck.py" demo --workdir /tmp/wl-demo
```

Exit codes: `0` success, `1` blocking errors remain (`check`) or the `run` pipeline ended in an unexpected failure, `2` bad input (message on stderr), `3` warnings present with `--fail-on warning` (`check`) or errors present with `--fail-on-errors` (`log`).

## 7. Limits and failure modes

- Static analysis only: a clean static gate does not prove the document compiles; a log is only as good as the run that produced it.
- Discovery is heuristic: it covers the common harness layouts above, but a case that hides sources behind unusual field names or non-standard wrappers should be supplied with `--project`/`--spec`/`--main`. The result records `notes` and `warnings` explaining what was chosen.
- Package and command tables are finite; `CMD_UNKNOWN` and `PKG_UNKNOWN_FOR_ENV` are advisories and may be false positives.
- Repair scope is deliberately narrow (six rules); structural, math, table and reference errors need manual edits as in the table above.
- Log parsing covers classic `! ...` + `l.NN` output and `-file-line-error`; hard-wrapped lines are rejoined at 79 characters; cascade detection is heuristic and unusual multi-file job names may need manual inspection.
- Non-UTF-8 project files raise `SOURCE_NOT_UTF8` and are left untouched by repair until converted to UTF-8.
- Word counts and number provenance are heuristic review aids: word counts strip comments, command arguments and bibliography environments (`thebibliography`, bibliography commands); small structural integers (equation or table indices) may appear as unverified numbers; they are not proof of fabrication. Section-level word counts cover the raw section span.
- The bundled `assets/sample_project`, `assets/sample_log.txt`, `assets/spec.json`, `assets/sample_authoring_plan.json` and `assets/sample_min/` (`case.json`, `task.md`, `materials.txt`, `plan.json` for the minimal call example) are fictional synthetic examples for self-tests and demos; they are not an official task or scoring set. The sample bibliography ships as plain text `assets/sample_project/refs_bib.txt` (a `.bib` database kept with a `.txt` extension because the submission package only accepts whitelisted text file types); `demo` and the tests copy the sample to a temporary directory and restore it as `refs.bib` there before auditing, so copy and rename it yourself before running `check` directly on the bundled directory.

## 8. Authoring from materials (route B)

When the case supplies materials and a task instead of a broken project, write the deliverable directly under `/app/output/repaired/` and let `run` adopt it.

1. `brief` prints a compact digest: contract fields and `case_id`, the task excerpt, discovered project files and logs, `spec`, material files with character counts, extracted length constraints, and next steps. Save it with `--json` when needed.
2. Draft the manuscript. Hand-written LaTeX is fine; `compose --plan plan.json --out /app/output/repaired` renders a deterministic scaffold from a structured plan:
   - top-level keys: `main`, `documentclass`/`class`, `class_options`, `language` (`en`/`zh`/...), `title`, `author`/`authors`, `abstract` (string or `{lang: text}`), `keywords`, `packages`, `preamble`, `raw_end`, `escape_text`;
   - `sections`: list of objects with `title`, `paragraphs` (strings or `{text, escape}`), optional `subsections` (recursive), `equations` (`latex`, `env`, `label`), `tables` (`caption`, `label`, `header`, `rows`, `colspec`, `booktabs`, `placement`, `size`, `resize`/`wide`), `figures` (`path`, `caption`, `label`, `width`, `placement`);
   - `bibliography`: list of entries, raw `bib_text`, or `{backend: bibtex|biber, style, file, entries}`; `compose` writes `<file>.bib` beside the main file and only accepts relative main paths inside the output directory.
   - `assets/sample_authoring_plan.json` is a small fictional plan you can copy and adapt.
3. Run `run` again. With no input project, the authored tree becomes `inputs.delivery_mode: authored_deliverables`; audit, plan, compile, references, writing report and result emission proceed exactly as in route A. Fixed contract fields include `main` (file name), `main_tex`/`tex`/`source_tex`/`manuscript_content` (delivered content, matched before generic `sources`), `fact_source_map`/`source_trace`/`provenance` (itemized `source_mapping`), `word_count` (total words; abstract count when the field name mentions abstract; `word_count_details` returns total+abstract+chars+sections; `section_word_counts`/`words_per_section` return the section list), `constraint_checks`/`requirements`, `constraint*`/`writing_report` fields (compact writing report), `title`/`abstract`/`language`/`metadata`/`sections`/`tables`/`figures`/`equations`, `document_class`/`packages`/`engine_version`/`pdf_file`/`warnings`/`checklist`. Fields that depend on a writing report or compile result stay `null` when that data is absent instead of guessing.
4. Read `writing_report.json` (or the compact `result.json` `writing` block) and fix what failed:
   - `constraint_checks` show `observed` vs `limit` per scope (`total`/`abstract`) and source; `case.json` limits may be plain, nested (`{"words": {"max": 120, "min": 80}}`) or list items (`constraints`), and task text may use ranges (`80-120 words`) or Chinese `不超过/不少于/至少/字数：N 字` phrasing; trim or extend the text as needed;
   - `checks` cover title, abstract, sections, `\end{document}`, template issues, required sections, citation definitions and every constraint;
   - `numbers.unverified` lists numbers not found in the materials/task/case text; verify each against the source or remove it, and record mapping in the contract field if requested; `source_mapping` gives itemized `number_map` (number -> verified, material labels, manuscript occurrences), `citation_map`, `section_map` and table/figure/equation locations (full lists in `writing_report.json`, capped lists in `result.json.writing`);
   - `citations.undefined` lists cite keys without a matching `.bib` entry or `\bibitem`.
5. Edit `/app/output/repaired/` and rerun `run` until `status` is `complete` and `compile.succeeded` is honestly reported (`attempted: true`, clean log, `pdf_produced: true` only when TeX really ran). Use `writing` alone for quick checks without a full run.
6. Determinism: composed files, `writing_report.json`, `compile.json` and `result.json` contain no timestamps or random values; two runs on identical trees produce byte-identical `result.json`.
