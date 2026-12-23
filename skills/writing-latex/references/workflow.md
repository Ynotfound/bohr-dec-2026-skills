# writing-latex workflow for LaTeX authoring and compilation tasks

This skill targets tasks where an agent must author, fix, compile or deliver LaTeX sources under a task book and an output contract. Everything below is offline and needs only the Python 3.10+ standard library; no TeX installation is assumed.

## 1. Read the task inputs first

- Locate the task description, the input directory (commonly `/input`) and any resource manifest (for example `environment/resources.yaml`). Read them before running tools.
- Identify: main `.tex` file, template/spec requirements (required sections, packages, environments, commands, files, forbidden packages), engine hints (magic comment `% !TEX program = ...`, or `fontspec`/`xeCJK`/`unicode-math` implying `xelatex`), bibliography backend, required passes, and the fields the task wants in `result.json`.
- If requirements live in a spec-like JSON, pass it with `--spec`. If they only appear in prose, encode only the checkable parts as a spec JSON using the keys listed in `references/rules.md`; never edit the original task text.

## 2. Map the output contract

List every field the task wants in `result.json`. `emit` detects common contract keys (`output_contract`, `outputs`, `output`, `expected_output`, `expected_outputs`, `deliverables`, `result_schema`, `contract`) and auto-fills fields whose names match the keyword table in `references/rules.md`. Anything it cannot map stays `null`, is listed in `unfilled_contract_fields` and is appended to `uncertainty`. Supply `--fields extra.json` for task-specific values or custom field names; explicit fields outside the contract are added with a warning.

## 3. Run the pipeline

```sh
python /skills/weekly-skill/scripts/latexcheck.py inspect --project /input/project --spec /tmp/spec.json
python /skills/weekly-skill/scripts/latexcheck.py check   --project /input/project --spec /tmp/spec.json
python /skills/weekly-skill/scripts/latexcheck.py repair  --project /input/project --spec /tmp/spec.json --out /tmp/writing-latex-out --verify
python /skills/weekly-skill/scripts/latexcheck.py log     --log /input/build/main.log --project /tmp/writing-latex-out/repaired
python /skills/weekly-skill/scripts/latexcheck.py plan    --project /tmp/writing-latex-out/repaired --spec /tmp/spec.json --json /tmp/writing-latex-out/plan.json
python /skills/weekly-skill/scripts/latexcheck.py emit    --case /input/case.json --out /tmp/writing-latex-out/result.json --repair-out /tmp/writing-latex-out --plan /tmp/writing-latex-out/plan.json --log /input/build/main.log --spec /tmp/spec.json
```

Order matters: write `plan.json` before `emit` if the contract includes a build plan; `emit` lists `plan.json` in `target_artifacts` whenever a plan is supplied. `repair --out` must point to a new or empty directory outside the project tree. Exit codes: `0` success, `1` blocking errors remain (`check`), `3` warnings present with `--fail-on warning` (`check`) or errors present with `--fail-on-errors` (`log`), `2` bad input (message on stderr).

## 4. What to do with the output

- Trust auto-repairs only after `verify` reports `ok: true` (manifest sha256, reverse replay, no remaining fixable issue, no introduced error). Inspect `changes.json` for the exact lines touched.
- Hand-fix remaining errors from `manual_review` or the post-repair audit: each issue gives file, line, message and the source evidence. Re-audit the hand-fixed project (`check`) until the gate is not blocked; re-run `repair` only if the fix introduced new fixable issues.
- If a TeX toolchain is actually available (see `tools_available` in the emitted environment block, or `which pdflatex`), run the plan steps in order (`diagnose`, `bibtex`/`biber`, `build -halt-on-error`, `resolve-references` twice), then feed the real log to `log` and re-emit so `log_findings` reflects the real build. Never claim compilation succeeded without a compiler log or a zero exit code.
- Respect `status`: `blocked` means do not claim the task is done; `partial` means a repair is unverified or a contract field is unfilled; `complete` means the gate is not blocked and every contract field is non-null. Explain remaining gaps in the `uncertainty` field rather than inventing values.
- Keep output paths relative to the output directory; do not embed machine-specific absolute paths in deliverables.

## 5. Verification checklist before finishing

- `check` on the final project exits `0` (gate `clean` or `warnings`).
- `verify` on the repair directory reports `ok: true`; all entries in `unapplied` are explained.
- Every contract field is non-null or covered in `uncertainty` / `manual_review`.
- Determinism: running `repair` again into a fresh directory produces byte-identical `changes.json`, `manifest.json` and `report.json`.
- File hygiene: UTF-8 without BOM for JSON outputs, LF newlines, sorted JSON keys, no `__pycache__` or temp files in deliverables.

## 6. Limits and failure modes

- Static analysis only: a clean static gate does not prove the document compiles; likewise a log is only as good as the run that produced it.
- Package and command tables are finite; `CMD_UNKNOWN` and `PKG_UNKNOWN_FOR_ENV` are advisories and may be false positives.
- Repair scope is deliberately narrow (four rules); structural, math, table and reference errors need manual edits.
- Log parsing covers classic `! ...` + `l.NN` output and `-file-line-error`; hard-wrapped lines are rejoined at 79 characters; cascade detection is heuristic and unusual multi-file job names may need manual inspection.
- Non-UTF-8 project files raise `SOURCE_NOT_UTF8` and are left untouched by repair until converted to UTF-8.
- The bundled `assets/sample_project`, `assets/sample_log.txt` and `assets/spec.json` are fictional synthetic examples for self-tests and demos; they are not an official task or scoring set. The sample bibliography ships as plain text `assets/sample_project/refs_bib.txt` (a `.bib` database kept with a `.txt` extension because the submission package only accepts whitelisted text file types); `demo` and the tests copy the sample to a temporary directory and restore it as `refs.bib` there before auditing, so copy and rename it yourself before running `check` directly on the bundled directory.
