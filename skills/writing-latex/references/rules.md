# writing-latex reference: rules, spec, log and result codes

Every audit issue carries: `id` (I001...), `code`, `severity` (error | warning | info), `category`, `file` (project-relative POSIX path, `.` for project-level), `line` (1-based, `0` = file-level), `message`, `evidence` (source excerpt), `fixable`, `fix` (rule name or null), and optional `detail`. Issues are sorted main-file first, then line, severity (error, warning, info), code, message.

Gate: `blocked` if any error remains, `warnings` if only warnings/info remain, `clean` otherwise. `summary.manual_errors` counts non-fixable error issues; `summary.fixable` counts fixable issues of any severity.

## Static rule catalog (45 codes)

| code | severity | category | fixable | meaning |
| --- | --- | --- | --- | --- |
| ALIGN_TAB_OUTSIDE | error | table | yes | alignment tab & outside any alignment environment |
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
| TEXT_SPECIAL_CHAR | error | math | yes | raw _ or ^ in text mode (Missing $ inserted family) |
| UNREACHABLE_TEX | info | files | no | .tex file in the project is not reachable from the main file |
| VERB_UNTERMINATED | warning | structure | no | \verb delimiter is not closed on the same line |

The lexer masks comments, \verb|...|, \url{}, verbatim-like environments, escaped characters (\%, \&, \_, \#, \$, \{, \}) and inline/display math before checking text-mode special characters, so verbatim and URL content does not raise false positives.

## Template spec (`--spec` or `assets/spec.json`)

Recognised keys: `required_sections` (compared after stripping TeX commands, braces, `~` and lowercasing), `required_packages`, `required_envs`, `required_commands`, `required_files`, `forbidden_packages`, `engine`, `bib_backend`, `main`. Each list key may be a string or list of strings; extra keys (for example `schema`, `note`) are ignored. Wrong types raise `ValueError`, which the CLI reports on stderr with exit code 2; through `audit_project` the audit records one `TEMPLATE_INVALID` issue and continues without spec checks.

## Repair rules (`tex_repair`)

Source-preserving line edits on the original 1-based inclusive line coordinates: a pure insertion at gap g is encoded `start = g + 1`, `end = g`. Edits are applied in descending (start, end, seq) order; `new` is the inserted lines and `orig` the replaced lines, so replaying in ascending order with `orig` restores the original. BOM and newline style (LF or CRLF) are preserved per file; binary/non-text files are copied unchanged and listed in `manifest.json`.

| rule | fixes | notes |
| --- | --- | --- |
| escape_text_special | TEXT_SPECIAL_CHAR | escapes raw `_`, `^`, `&` found by the lexer at its exact column in text mode; one reversible line edit per line, multiple issues on the same line reference the first change |
| escape_alignment_tab | ALIGN_TAB_OUTSIDE | escapes a stray alignment tab `&` outside any alignment environment at its lexer column |
| remove_duplicate_package | PKG_DUPLICATE | deletes the later duplicate line |
| move_after_hyperref | PKG_ORDER_CLEVEREF | only when hyperref appears after cleveref in the original; otherwise left unapplied |
| add_package | PKG_MISSING_FOR_CMD, ENV_NEEDS_PKG | one inserted line per package after the last \usepackage, else after \documentclass, else before \begin{document}; later issues for the same package are recorded as already satisfied |
| append_end_document | MISSING_END_DOCUMENT | appends \end{document} at end of main file |

Order of application: lexer-offset escape fixes first (grouped per file and line, right-to-left), then removals and appends, then package insertions sorted by (package rank, package name), then the cleveref move. Non-source project files (graphics, data, docs) are copied verbatim into `repaired/` and listed in `manifest.json` with `copied_verbatim: true`. `changes.json` holds `changes` (C001...: rule, file, line, before, after, resolves issue id, reason) and `edits` grouped per file. `unapplied` lists candidates that were skipped with reasons; they are never silently dropped.

`verify` re-checks: `manifest_match` (sha256/size of every repaired file), `replay_match` (reverse replay reproduces originals), `no_remaining_fixable` (post-audit has no fixable issue), `no_introduced_errors` (no new error fingerprint absent from the pre-audit). Fingerprints combine `code|file|key` where `key` comes from issue `detail` (`key`/`cmd`/`env`/`value`/`package`).

When `latexcheck run` finds an existing `/app/output/repaired/` that differs from the fresh automatic baseline, it keeps those files as manual edits, records `hand_edits.json`, regenerates `manifest.json` from the delivered tree (marking `hand_edited_files` and `modified = sha256 != sha256_original`), augments `changes.json` with `hand_edited_files`/`hand_edits_file`, and verifies by re-audit: checks `verification_ran`, `hand_edits_adopted`, `no_remaining_fixable`, `no_introduced_errors`, `manifest_regenerated`. Reverse replay remains valid for the automatic baseline recorded in `changes.json`.

## Compiler log codes (`tex_log`)

Errors: classic `! message` followed by `l.NN`, and `-file-line-error` `path:NN: message`. File attribution follows the parenthesis `(file ...)` stack of the log; lines are unwrapped at 79 characters first. Each error: `id` (E001...), `message`, `file` (or null), `raw_file`, `line` (or null), `source` (log | file-line | none), `cascade`, `cascade_of` (previous root error id or null), `context`, `kind`, and `hint`. Cascade heuristic marks follow-up errors (for example `Missing $ inserted`, `Emergency stop`, `Fatal error occurred`, `\begin{document}` ended inside group, extra `}`) as cascades of the last root cause. `correlate_errors` adds `source_line` from the project files and `line_verified` (true/false/null).

`kind` is one of `missing_file`, `undefined_environment`, `undefined_command`, `math_mode`, `table`, `math_script`, `encoding`, `fatal`, `grouping`, `structure`, `unknown`, each with an actionable `hint` (for example `brace the first atom, for example x_{i}` or `load the package that defines the environment`). `error_by_kind` counts errors per kind; `latexcheck log` prints `file:line` and source verification notes.

Warnings: `REF_UNDEFINED`, `CITE_UNDEFINED`, `LABEL_DUPLICATE`, `UNDEFINED_REFERENCES`, `MULTIPLY_DEFINED`, `RERUN`, `PACKAGE_WARNING`, `FONT_WARNING`, `OVERFULL`, `UNDERFULL`, `NO_BBL`, `LATEX_WARNING`. Counts per code are in `warning_by_code`; `rerun_suggested` and `bibtex_suggested` are booleans; `first_error` and `first_root_cause` point at the first ids.

## References report (`tex_build.build_references_report`)

Schema `writing-latex/references/1`, computed from a static audit: `bib_files`, `bib_entry_count`, `bib_keys`, `bibitems`, `citation_count`, `citation_keys`, `label_count`, `label_keys`, `ref_count`, `ref_keys`, `undefined_citations`, `undefined_references`, `duplicate_labels`, `duplicate_bib_keys`, `missing_bib_files`, `unused_bib_entries`, `unused_labels`, and `consistent` (true only when there are no undefined citations/references, duplicate labels/keys or missing `.bib` files). Issue entries carry `id`, `code`, `severity`, `file`, `line`, `message`, `key`, `keys`.

## Result statuses (`tex_build.emit_result`)

- `blocked`: pipeline failure (`error`), no audit was supplied, the final audit gate is `blocked` (an error remains after repair), repair verification failed, or a real compilation was attempted (`compile.attempted`) and did not succeed.
- `partial`: repairs exist without verification, or at least one contract field could not be filled automatically. `run` also writes this status as the early honest placeholder before discovery starts.
- `complete`: gate is not blocked, verification passed (or no repair was requested), no compilation failed, and every contract field is non-null.

`fill_result` / `latexcheck fill` patches values into an emitted result: `case_id` is preserved (a differing patch value is ignored with a warning), unknown fields are added to `contract_fields` with a warning, `contract_fill` / `unfilled_contract_fields` / `uncertainty` are recomputed, and `status` is recomputed from the stored summary gate, verification, compile result and remaining null fields.

Contract detection keys in the case JSON: `output_contract`, `outputs`, `output`, `expected_output`, `expected_outputs`, `deliverables`, `result_schema`, `contract`. Contract and `case_id` fields are also searched inside nested `case`/`task`/`input`/`data`/`instance`/`problem` objects. Values may be a dict (field names are keys), a comma/semicolon string (path-like strings are rejected with a warning), a list of strings, a list of dicts with `name`/`field`/`key`/`id`, or a wrapper/schema dict with `fields`/`properties`/`required`/`optional` (JSON-Schema style `type`/`properties`/`required` is supported; properties are listed first, then any extra required names). Explicit `--fields` JSON overrides values; canonical computed keys (`schema`, `status`, `verification`, `changes`, `case_id`) keep the computed value and emit a collision warning.

Auto-fill matches field names by lowercase keyword (non-alphanumerics removed) in this priority order: `caseid` -> case_id; `manualreview`/`needsmanual`/`humanreview`/`manualfix`/`needsreview`/`tbd`/`manual`/`remainingissues`/`todos` -> manual_review; `uncertainty`/`limitation`/`caveat`/`risk`/`assumption`/`openquestion`/`unresolved` -> uncertainty; `verif`/`selftest`/`checkresult`/`validation`/`qualitycheck`/`checks`/`qa` -> verification; `handedit`/`adopted`/`manualpatch`/`manualdiff` -> hand_edits summary; `change`/`modification`/`diff`/`editlog`/`patch`/`delta`/`revision`/`editrecord` -> changes; `artifact`/`deliverable`/`outputfile`/`filelist`/`produced`/`generatedfile`/`outputpath`/`files`/`outputs`/`output` -> target_artifacts; `repair`/`fixedproject`/`fixedfile`/`corrected`/`projectdir`/`fixeddir`/`repaired` -> repaired project summary; `log`/`diagnostic`/`compileroutput`/`errorlog` -> compiler log report; `reference`/`citation`/`bibliograph`/`cite`/`bib`/`label`/`crossref` -> references report; `issue`/`problem`/`violation`/`defect`/`errors`/`linter` -> final issues list; `source`/`provenance`/`inputfile`/`inputs`/`input`/`original` -> sources; `tex`/`latex`/`maintex`/`finaltex`/`fixedtex`/`repairedtex`/`latexsource`/`texsource`/`sourcecode`/`document`/`manuscript`/`article`/`paper`/`draft`/`content`/`code`/`finaldocument`/`fixeddocument`/`revisedtex`/`outputtex` -> delivered main TeX content (when `run` supplied it); `buildplan`/`plan`/`commands`/`reproduce`/`reproducibility`/`build`/`buildcommand`/`buildcommands`/`passes`/`compilecommand`/`compilationsteps`/`steps` -> build plan; `compile`/`buildresult`/`buildstatus`/`buildlog`/`runstatus`/`execution`/`compiled`/`pdf`/`outputpdf`/`compilelog` -> compile record (falls back to log report); `environment`/`toolchain`/`version`/`engine`/`compiler` -> environment; `status`/`outcome`/`state`/`verdict` -> status; `summary`/`overview`/`abstract`/`notes`/`rationale`/`explanation`/`approach`/`method`/`solution`/`answer`/`analysis`/`description` -> summary; `result`/`report` -> result envelope. Unmatched fields are set to null, listed in `unfilled_contract_fields`, and appended to `uncertainty`.

Additional keys emitted by `run`: `inputs` (case/task/resources labels, project source and files, main, spec source, log labels), `hand_edits` (detected/count/file/files/lines), `tex` (delivered main file content, capped), `references`, `issues`, `compile` (`attempted`, `engine`, `succeeded`, `pdf_produced`, `steps_run`, `returncodes`, `log_file`, `pdf_file`, `log_summary`, `duration_seconds`, `reason`), `compile.json`, `report.md`, `audit.json`, `log_report.json`, `references.json`, `plan.json`, `hand_edits.json` (only when edits exist), `build/` (only when a build really ran).

## Schema identifiers

`writing-latex/audit/1`, `writing-latex/repair-report/1`, `writing-latex/changes/1`, `writing-latex/manifest/1`, `writing-latex/verify/1`, `writing-latex/build-plan/1`, `writing-latex/log-report/1`, `writing-latex/references/1`, `writing-latex/hand-edits/1`, `writing-latex/result/1`, `writing-latex/compare/1`.
