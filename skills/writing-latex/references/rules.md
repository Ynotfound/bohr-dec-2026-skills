# writing-latex reference: rules, spec, log and result codes

Every audit issue carries: `id` (I001...), `code`, `severity` (error | warning | info), `category`, `file` (project-relative POSIX path, `.` for project-level), `line` (1-based, `0` = file-level), `message`, `evidence` (source excerpt), `fixable`, `fix` (rule name or null), and optional `detail`. Issues are sorted main-file first, then line, severity (error, warning, info), code, message.

Gate: `blocked` if any error remains, `warnings` if only warnings/info remain, `clean` otherwise. `summary.manual_errors` counts non-fixable error issues; `summary.fixable` counts fixable issues of any severity.

## Static rule catalog (45 codes)

| code | severity | category | fixable | meaning |
| --- | --- | --- | --- | --- |
| ALIGN_TAB_OUTSIDE | error | table | no | alignment tab & outside any alignment environment |
| BIB_DUPLICATE_KEY | error | bib | no | BibTeX key is defined more than once |
| BIB_ENTRIES_UNUSED | info | bib | no | bibliography entries are never cited |
| BIB_MISSING | error | bib | no | bibliography database file not found |
| BIB_SYNTAX | error | bib | no | BibTeX entry cannot be parsed |
| BRACE_EXTRA_RBRACE | error | structure | no | extra closing brace |
| BRACE_UNCLOSED | error | structure | no | opening brace never closed |
| CITE_UNDEFINED | warning | refs | no | citation key is not present in any bibliography source |
| CMD_UNKNOWN | warning | packages | no | control sequence is not in the built-in table; may need a package or is a typo |
| CONTENT_AFTER_END_DOCUMENT | info | structure | no | tokens appear after \end{document}; TeX ignores them |
| DISPLAY_DOLLAR | info | math | no | $$...$$ display math; prefer \[...\] |
| DOUBLE_SCRIPT | error | math | no | double subscript or superscript on the same atom |
| ENV_MISMATCH_END | error | structure | no | \end{...} closes a different environment than the open one |
| ENV_NEEDS_PKG | error | packages | yes | environment is provided by a package that is not loaded |
| ENV_UNCLOSED | error | structure | no | environment opened but never closed |
| ENV_UNMATCHED_END | error | structure | no | \end{...} closes an environment that was never opened |
| FILE_MISSING | error | files | no | \input, \include or \subfile target not found |
| GRAPHICS_MISSING | error | files | no | \includegraphics target not found (tries graphicx extensions) |
| HARDCODED_REF | info | refs | no | number written directly in text instead of \ref/\label |
| INPUT_CYCLE | error | files | no | cyclic \input/\include chain |
| LABEL_DUPLICATE | warning | refs | no | label key is defined more than once |
| LABEL_UNUSED | info | refs | no | label is never referenced |
| MAIN_NOT_FOUND | error | structure | no | no .tex file with \documentclass was found |
| MATH_DELIM_MISMATCH | error | math | no | math delimiter used inside another math context |
| MATH_DELIM_UNCLOSED | error | math | no | \( or \[ math delimiter never closed |
| MATH_DOLLAR_ODD | error | math | no | unbalanced $ math delimiter |
| MISSING_BEGIN_DOCUMENT | error | structure | no | main file has no \begin{document} |
| MISSING_DOCUMENTCLASS | error | structure | no | main file has no \documentclass |
| MISSING_END_DOCUMENT | error | structure | yes | main file has no \end{document} |
| MULTIPLE_MAIN | warning | structure | no | several candidate main files; the chosen one is recorded |
| NO_BIB_SOURCE | warning | refs | no | citations are used but no bibliography source exists |
| PKG_DUPLICATE | info | packages | yes | package is loaded more than once with compatible options |
| PKG_MISSING_FOR_CMD | error | packages | yes | command is provided by a package that is not loaded |
| PKG_OPTION_CLASH | error | packages | no | package is loaded twice with different options |
| PKG_ORDER_CLEVEREF | error | packages | yes | cleveref must be loaded after hyperref |
| PKG_UNKNOWN_FOR_ENV | warning | packages | no | environment may need an unlisted package |
| REF_UNDEFINED | warning | refs | no | \ref family points to a label that is never defined |
| SOURCE_NOT_UTF8 | error | structure | no | project file cannot be decoded as UTF-8 |
| TABULAR_TOO_MANY_COLS | error | table | no | table row has more cells than the column specification allows |
| TEMPLATE_FORBIDDEN_PACKAGE | error | template | no | package forbidden by the task spec is loaded |
| TEMPLATE_INVALID | error | template | no | spec file is malformed (the audit still runs without it) |
| TEMPLATE_REQUIRED_MISSING | error | template | no | a requirement from the task spec is missing |
| TEXT_SPECIAL_CHAR | error | math | no | raw _ or ^ in text mode (Missing $ inserted family) |
| UNREACHABLE_TEX | info | files | no | .tex file in the project is not reachable from the main file |
| VERB_UNTERMINATED | warning | structure | no | \verb delimiter is not closed on the same line |

The lexer masks comments, \verb|...|, \url{}, verbatim-like environments, escaped characters (\%, \&, \_, \#, \$, \{, \}) and inline/display math before checking text-mode special characters, so verbatim and URL content does not raise false positives.

## Template spec (`--spec` or `assets/spec.json`)

Recognised keys: `required_sections` (compared after stripping TeX commands, braces, `~` and lowercasing), `required_packages`, `required_envs`, `required_commands`, `required_files`, `forbidden_packages`, `engine`, `bib_backend`, `main`. Each list key may be a string or list of strings; extra keys (for example `schema`, `note`) are ignored. Wrong types raise `ValueError`, which the CLI reports on stderr with exit code 2; through `audit_project` the audit records one `TEMPLATE_INVALID` issue and continues without spec checks.

## Repair rules (`tex_repair`)

Source-preserving line edits on the original 1-based inclusive line coordinates: a pure insertion at gap g is encoded `start = g + 1`, `end = g`. Edits are applied in descending (start, end, seq) order; `new` is the inserted lines and `orig` the replaced lines, so replaying in ascending order with `orig` restores the original. BOM and newline style (LF or CRLF) are preserved per file; binary/non-text files are copied unchanged and listed in `manifest.json`.

| rule | fixes | notes |
| --- | --- | --- |
| remove_duplicate_package | PKG_DUPLICATE | deletes the later duplicate line |
| move_after_hyperref | PKG_ORDER_CLEVEREF | only when hyperref appears after cleveref in the original; otherwise left unapplied |
| add_package | PKG_MISSING_FOR_CMD, ENV_NEEDS_PKG | one inserted line per package after the last \usepackage, else after \documentclass, else before \begin{document}; later issues for the same package are recorded as already satisfied |
| append_end_document | MISSING_END_DOCUMENT | appends \end{document} at end of main file |

Order of application: removals and appends first, then package insertions sorted by (package rank, package name), then the cleveref move. `changes.json` holds `changes` (C001...: rule, file, line, before, after, resolves issue id, reason) and `edits` grouped per file. `unapplied` lists candidates that were skipped with reasons; they are never silently dropped.

`verify` re-checks: `manifest_match` (sha256/size of every repaired file), `replay_match` (reverse replay reproduces originals), `no_remaining_fixable` (post-audit has no fixable issue), `no_introduced_errors` (no new error signature absent from the pre-audit).

## Compiler log codes (`tex_log`)

Errors: classic `! message` followed by `l.NN`, and `-file-line-error` `path:NN: message`. File attribution follows the parenthesis `(file ...)` stack of the log; lines are unwrapped at 79 characters first. Each error: `id` (E001...), `message`, `file` (or null), `raw_file`, `line` (or null), `source` (log | file-line | none), `cascade`, `cascade_of` (previous root error id or null), `context`. Cascade heuristic marks follow-up errors (for example `Missing $ inserted`, `Emergency stop`, `Fatal error occurred`, `\begin{document}` ended inside group, extra `}`) as cascades of the last root cause. `correlate_errors` adds `source_line` from the project files and `line_verified` (true/false/null).

Warnings: `REF_UNDEFINED`, `CITE_UNDEFINED`, `LABEL_DUPLICATE`, `UNDEFINED_REFERENCES`, `MULTIPLY_DEFINED`, `RERUN`, `PACKAGE_WARNING`, `FONT_WARNING`, `OVERFULL`, `UNDERFULL`, `NO_BBL`, `LATEX_WARNING`. Counts per code are in `warning_by_code`; `rerun_suggested` and `bibtex_suggested` are booleans; `first_error` and `first_root_cause` point at the first ids.

## Result statuses (`tex_build.emit_result`)

- `blocked`: no audit was supplied, the final audit gate is `blocked` (an error remains after repair), or repair verification failed.
- `partial`: repairs exist without verification, or at least one contract field could not be filled automatically.
- `complete`: gate is not blocked, verification passed (or no repair was requested), and every contract field is non-null.

Contract detection keys in the case JSON: `output_contract`, `outputs`, `output`, `expected_output`, `expected_outputs`, `deliverables`, `result_schema`, `contract`. Values may be a dict (field names are keys), a list of strings, a list of dicts with `name`/`field`/`key`/`id`, or a wrapper dict with `fields`/`required`/`properties`. `case_id` is read from `case_id`, `id`, `task_id`, `caseId`, or a nested `case` object. Explicit `--fields` JSON overrides values; canonical computed keys (`schema`, `status`, `verification`, `changes`, `case_id`) keep the computed value and emit a collision warning.

Auto-fill matches field names by lowercase keyword (non-alphanumerics removed): `manualreview`/`humanreview`/`remainingissues` -> manual_review; `uncertainty`/`limitation`/`caveat`/`risk`/`assumption` -> uncertainty; `verif`/`selftest`/`checkresult` -> verification; `change`/`modification`/`diff`/`editlog`/`patch` -> changes; `artifact`/`deliverable`/`filelist`/`produced` -> target_artifacts; `repair`/`fixedproject`/`fixedfile`/`corrected`/`projectdir` -> repaired project summary; `source`/`input`/`original` -> sources; `buildplan`/`plan`/`commands`/`reproduce`/`reproducibility`/`build`/`passes` -> build plan; `log`/`diagnostic`/`compileroutput` -> compiler log report; `environment`/`toolchain`/`version`/`engine` -> environment; `status`/`outcome` -> status; `summary`/`overview` -> summary; `result`/`report` -> result envelope. Unmatched fields are set to null, listed in `unfilled_contract_fields`, and appended to `uncertainty`.

## Schema identifiers

`writing-latex/audit/1`, `writing-latex/repair-report/1`, `writing-latex/changes/1`, `writing-latex/manifest/1`, `writing-latex/verify/1`, `writing-latex/build-plan/1`, `writing-latex/log-report/1`, `writing-latex/result/1`, `writing-latex/compare/1`.
