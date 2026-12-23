"""Rule catalog and LaTeX knowledge tables for writing-latex."""
from __future__ import annotations

SCHEMA_AUDIT = "writing-latex/audit/1"
SCHEMA_SPEC = "writing-latex/spec/1"
SCHEMA_CHANGES = "writing-latex/changes/1"
SCHEMA_MANIFEST = "writing-latex/manifest/1"
SCHEMA_PLAN = "writing-latex/build-plan/1"
SCHEMA_LOG = "writing-latex/log-report/1"
SCHEMA_RESULT = "writing-latex/result/1"
SCHEMA_COMPARE = "writing-latex/compare/1"
SEVERITIES = ("error", "warning", "info")
SEVERITY_RANK = {"error": 0, "warning": 1, "info": 2}

# code: (severity, category, summary, fixable)
RULE_CATALOG = {
    "MAIN_NOT_FOUND": ("error", "structure", "no .tex file with \\documentclass was found", False),
    "MULTIPLE_MAIN": ("warning", "structure", "several candidate main files; the chosen one is recorded", False),
    "SOURCE_NOT_UTF8": ("error", "structure", "project file cannot be decoded as UTF-8", False),
    "MISSING_DOCUMENTCLASS": ("error", "structure", "main file has no \\documentclass", False),
    "MISSING_BEGIN_DOCUMENT": ("error", "structure", "main file has no \\begin{document}", False),
    "MISSING_END_DOCUMENT": ("error", "structure", "main file has no \\end{document}", True),
    "CONTENT_AFTER_END_DOCUMENT": ("info", "structure", "tokens appear after \\end{document}; TeX ignores them", False),
    "ENV_MISMATCH_END": ("error", "structure", "\\end{...} closes a different environment than the open one", False),
    "ENV_UNMATCHED_END": ("error", "structure", "\\end{...} closes an environment that was never opened", False),
    "ENV_UNCLOSED": ("error", "structure", "environment opened but never closed", False),
    "BRACE_EXTRA_RBRACE": ("error", "structure", "extra closing brace" , False),
    "BRACE_UNCLOSED": ("error", "structure", "opening brace never closed", False),
    "MATH_DOLLAR_ODD": ("error", "math", "unbalanced $ math delimiter", False),
    "MATH_DELIM_MISMATCH": ("error", "math", "math delimiter used inside another math context", False),
    "MATH_DELIM_UNCLOSED": ("error", "math", "\\( or \\[ math delimiter never closed", False),
    "DOUBLE_SCRIPT": ("error", "math", "double subscript or superscript on the same atom", False),
    "TEXT_SPECIAL_CHAR": ("error", "math", "raw _ or ^ in text mode (Missing $ inserted)", False),
    "ALIGN_TAB_OUTSIDE": ("error", "table", "alignment tab & outside any alignment environment", False),
    "TABULAR_TOO_MANY_COLS": ("error", "table", "table row has more cells than the column specification allows", False),
    "PKG_UNKNOWN_FOR_ENV": ("warning", "packages", "environment may need an unlisted package", False),
    "PKG_MISSING_FOR_CMD": ("error", "packages", "command is provided by a package that is not loaded", True),
    "ENV_NEEDS_PKG": ("error", "packages", "environment is provided by a package that is not loaded", True),
    "PKG_DUPLICATE": ("info", "packages", "package is loaded more than once with compatible options", True),
    "PKG_OPTION_CLASH": ("error", "packages", "package is loaded twice with different options", False),
    "PKG_ORDER_CLEVEREF": ("error", "packages", "cleveref must be loaded after hyperref", True),
    "FILE_MISSING": ("error", "files", "\\input, \\include or \\subfile target not found", False),
    "INPUT_CYCLE": ("error", "files", "cyclic \\input/\\include chain", False),
    "GRAPHICS_MISSING": ("error", "files", "\\includegraphics target not found", False),
    "UNREACHABLE_TEX": ("info", "files", ".tex file in the project is not reachable from the main file", False),
    "BIB_MISSING": ("error", "bib", "bibliography database file not found", False),
    "BIB_SYNTAX": ("error", "bib", "BibTeX entry cannot be parsed", False),
    "BIB_DUPLICATE_KEY": ("error", "bib", "BibTeX key is defined more than once", False),
    "REF_UNDEFINED": ("warning", "refs", "\\ref family points to a label that is never defined", False),
    "CITE_UNDEFINED": ("warning", "refs", "citation key is not present in any bibliography source", False),
    "NO_BIB_SOURCE": ("warning", "refs", "citations are used but no bibliography source exists", False),
    "LABEL_DUPLICATE": ("warning", "refs", "label key is defined more than once", False),
    "LABEL_UNUSED": ("info", "refs", "label is never referenced", False),
    "BIB_ENTRIES_UNUSED": ("info", "bib", "bibliography entries are never cited", False),
    "CMD_UNKNOWN": ("warning", "packages", "control sequence is not in the built-in table and may need a package or a typo fix", False),
    "VERB_UNTERMINATED": ("warning", "structure", "\\verb delimiter is not closed on the same line", False),
    "DISPLAY_DOLLAR": ("info", "math", "$$...$$ display math; prefer \\[...\\]", False),
    "HARDCODED_REF": ("info", "refs", "number written directly in text instead of \\ref/\\label", False),
    "TEMPLATE_REQUIRED_MISSING": ("error", "template", "requirement from the task spec is missing", False),
    "TEMPLATE_FORBIDDEN_PACKAGE": ("error", "template", "package forbidden by the task spec is loaded", False),
    "TEMPLATE_INVALID": ("error", "template", "spec file is malformed", False),
}

RAW_ENVS = {
    "verbatim", "verbatim*", "Verbatim", "Verbatim*", "lstlisting", "minted",
    "comment", "filecontents", "filecontents*",
}

MATH_ENVS = {
    "math", "displaymath", "equation", "equation*", "align", "align*", "alignat",
    "alignat*", "gather", "gather*", "multline", "multline*", "flalign", "flalign*",
    "eqnarray", "eqnarray*", "split", "aligned", "alignedat", "gathered", "cases",
    "matrix", "pmatrix", "bmatrix", "Bmatrix", "vmatrix", "Vmatrix", "smallmatrix",
    "subarray", "array",
}

# environments in which an alignment tab & is legal
AMP_ENVS = {
    "align", "align*", "alignat", "alignat*", "flalign", "flalign*", "eqnarray",
    "eqnarray*", "split", "aligned", "alignedat", "cases", "matrix", "pmatrix",
    "bmatrix", "Bmatrix", "vmatrix", "Vmatrix", "smallmatrix", "array", "tabular",
    "tabular*", "tabularx", "longtable", "tabulary", "supertabular", "tabu",
}

# environments that need a column specification and are checked row by row
TABULAR_ENVS = {"tabular", "tabular*", "tabularx", "tabulary", "longtable", "array"}
COLSPEC_TWO_ARGS = {"tabularx", "tabular*", "tabulary"}
COLSPEC_OPTIONAL_POS = {"array", "longtable", "tabular*"}

PACKAGE_ORDER = [
    "amsmath", "amssymb", "amsfonts", "mathtools", "amsthm", "bm", "graphicx", "geometry",
    "xcolor", "booktabs", "array", "longtable", "tabularx", "multirow", "makecell", "diagbox",
    "siunitx", "mhchem", "chemfig", "url", "natbib", "biblatex", "setspace", "caption",
    "subcaption", "threeparttable", "adjustbox", "wrapfig", "rotating", "pdflscape",
    "fancyvrb", "listings", "minted", "algorithms", "algpseudocode", "tikz", "pgfplots",
    "fontspec", "xeCJK", "orcidlink", "hyperref", "cleveref",
]
PACKAGE_RANK = {name: i for i, name in enumerate(PACKAGE_ORDER)}
ORDER_BEFORE_HYPERREF = {"hyperref", "cleveref"}


def package_rank(name: str) -> int:
    return PACKAGE_RANK.get(name, len(PACKAGE_ORDER) + 1)

COMMAND_PACKAGES = {}


def _map(accept, *names):
    for _name in names:
        COMMAND_PACKAGES[_name] = accept


_AMSMATH = ("amsmath", "mathtools")
_AMS = ("amssymb", "amsfonts")
_map(_AMSMATH, "text", "operatorname", "eqref", "tag", "notag", "nonumber", "intertext",
     "shortintertext", "substack", "binom", "dbinom", "tbinom", "dfrac", "tfrac", "cfrac",
     "boxed", "overset", "underset", "xleftarrow", "xrightarrow", "xleftrightarrow",
     "numberwithin", "allowdisplaybreaks", "DeclareMathOperator", "lvert", "rvert", "lVert",
     "rVert", "boldsymbol", "dddot", "ddddot", "sideset", "smashoperator", "tagform@")
_map(_AMS, "mathbb", "mathfrak", "varnothing", "leqslant", "geqslant", "nleq", "ngeq",
     "therefore", "square", "blacksquare", "bigstar", "checkmark", "Bbbk", "mho")
_map(("amssymb",), "nexists", "preccurlyeq", "succcurlyeq", "backepsilon", "curvearrowright",
     "restriction", "nsubseteq", "nsupseteq")
_map(("amsthm",), "theoremstyle")
_map(("bm",), "bm")
_map(("booktabs",), "toprule", "midrule", "bottomrule", "cmidrule", "addlinespace",
     "morecmidrules", "specialrule")
_map(("multirow",), "multirow", "multirowsetup")
_map(("makecell",), "makecell", "thead", "Xhline", "hdashline", "bhead", "ffhead", "gape")
_map(("diagbox",), "diagbox")
_map(("siunitx",), "SI", "si", "num", "ang", "unit", "qty", "SIrange", "qtyrange", "SIlist",
     "numrange", "sisetup", "degreeCelsius", "DeclareSIUnit", "complexnum", "complexqty",
     "tablenum", "qtylist", "qtyproduct", "numproduct", "DeclareSIPrefix")
_map(("mhchem",), "ce", "pu")
_map(("chemfig",), "chemfig", "chemname", "chemabove", "chembelow")
_map(("graphicx",), "includegraphics", "rotatebox", "scalebox", "resizebox", "reflectbox",
     "graphicspath", "DeclareGraphicsExtensions", "DeclareGraphicsRule")
_map(("xcolor", "color"), "textcolor", "colorbox", "fcolorbox", "definecolor", "color",
     "pagecolor", "colorlet")
_map(("url", "hyperref"), "url", "nolinkurl")
_map(("hyperref",), "href", "autoref", "nameref", "hypersetup", "phantomsection",
     "hyperlink", "hypertarget", "texorpdfstring", "urlstyle", "pdfbookmark")
_map(("cleveref",), "cref", "Cref", "crefrange", "Crefrange", "cpageref", "Cpageref",
     "labelcref", "namecref", "lcnamecref", "crefformat", "crefname", "Crefname",
     "crefmultiformat")
_map(("natbib",), "citep", "citet", "citealp", "citealt", "citeauthor", "citeyear",
     "citeyearpar", "Citep", "Citet", "citefullauthor")
_map(("biblatex",), "parencite", "textcite", "autocite", "footcite", "fullcite", "smartcite",
     "cites", "parencites", "textcites", "autocites", "footcites", "printbibliography",
     "addbibresource", "DeclareFieldFormat", "ExecuteBibliographyOptions")
_map(("array",), "arraybackslash", "newcolumntype", "extrarowheight")
_map(("caption",), "captionsetup", "captionstyle")
_map(("capture",), "captionof")
_map(("subcaption",), "subcaptionbox")
_map(("placeins",), "FloatBarrier")
_map(("geometry",), "geometry", "newgeometry", "restoregeometry")
_map(("setspace",), "onehalfspacing", "doublespacing", "singlespacing", "setstretch")
_map(("textcomp",), "textmu", "textdegree", "textcelsius", "textohm", "textperthousand")
_map(("nicefrac",), "nicefrac")
_map(("listings",), "lstset", "lstinputlisting", "lstinline", "lstdefinestyle",
     "lstnewenvironment", "lstdefinelanguage")
_map(("minted",), "mintinline", "setminted", "usemintedstyle", "newminted", "newmint")
_map(("tikz",), "tikz", "draw", "node", "fill", "filldraw", "shade", "shadedraw",
     "coordinate", "path", "clip", "foreach", "usetikzlibrary", "tikzset", "tikzstyle")
_map(("pgfplots",), "addplot", "addplot3", "pgfplotsset", "nextgroupplot", "usepgfplotslibrary")
_map(("fontspec",), "setmainfont", "setsansfont", "setmonofont", "newfontfamily", "newfontface",
     "setmathrm")
_map(("xeCJK",), "setCJKmainfont", "setCJKsansfont", "setCJKmonofont", "setCJKfamilyfont")
_map(("orcidlink",), "orcidlink")
_map(("enumitem",), "setlist")
_map(("float",), "floatstyle", "restylefloat", "newfloat")

ENV_PACKAGES = {}


def _env(accept, *names):
    for _name in names:
        ENV_PACKAGES[_name] = accept


_env(_AMSMATH, "align", "align*", "alignat", "alignat*", "gather", "gather*", "multline",
     "multline*", "flalign", "flalign*", "split", "aligned", "alignedat", "gathered",
     "cases", "matrix", "pmatrix", "bmatrix", "Bmatrix", "vmatrix", "Vmatrix",
     "smallmatrix", "equation*", "subequations")
_env(("amsthm",), "proof")
_env(("tabularx",), "tabularx")
_env(("longtable",), "longtable")
_env(("subcaption",), "subfigure", "subtable")
_env(("tikz",), "tikzpicture")
_env(("pgfplots",), "axis", "axis*")
_env(("listings",), "lstlisting")
_env(("minted",), "minted")
_env(("fancyvrb",), "Verbatim", "Verbatim*")
_env(("algorithms", "algorithm2e"), "algorithm")
_env(("algpseudocode", "algorithmicx", "algorithmic"), "algorithmic")
_env(("wrapfig",), "wrapfigure", "wraptable")
_env(("rotating",), "sidewaystable", "sidewaysfigure", "sideways")
_env(("pdflscape", "lscape"), "landscape")
_env(("threeparttable",), "threeparttable", "threeparttable*")
_env(("adjustbox",), "adjustbox")
_env(("chemfig",), "chemfig")
_env(("circuitikz",), "circuitikz")
_env(("supertabular",), "supertabular")

_CORE_CMDS = """
documentclass usepackage RequirePackage ProvidesPackage ProvidesClass LoadClass NeedsTeXFormat
begin end title author date thanks maketitle and today
part chapter section subsection subsubsection paragraph subparagraph appendix frontmatter mainmatter backmatter
label ref pageref vref Vref
emph textbf textit texttt textrm textsf textsc textnormal textup textmd textsl underline uline uuline uwave sout xout
newline linebreak par item caption centering raggedright raggedleft hline vline cline multicolumn hfill vfill
footnote footnotemark footnotetext marginpar noindent indent newpage clearpage cleardoublepage pagebreak nopagebreak
tableofcontents listoffigures listoftables addcontentsline addtocontents
newcommand renewcommand providecommand newenvironment renewenvironment def edef gdef xdef let newif if ifx ifdefined else fi
DeclareRobustCommand NewDocumentCommand RenewDocumentCommand ProvideDocumentCommand DeclareDocumentCommand
newtheorem setcounter addtocounter stepcounter refstepcounter value the arabic roman Roman alph Alph fnsymbol
setlength addtolength newlength settowidth settoheight settodepth
input include includeonly subfile
bibliography bibliographystyle bibitem
makeatletter makeatother
baselinestretch arraystretch tabcolsep arrayrulewidth fboxsep fboxrule parindent parskip textwidth linewidth columnwidth
textheight baselineskip itemsep topsep leftmargin labelwidth abovecaptionskip
hspace vspace quad qquad enspace thinspace negthinspace hskip vskip kern penalty
smallskip medskip bigskip tiny scriptsize footnotesize small normalsize large Large LARGE huge Huge
bfseries itshape rmfamily sffamily ttfamily mdseries upshape slshape scshape normalfont em bf it sf tt rm
selectfont fontsize
protect ensuremath mbox hbox vbox fbox framebox raisebox parbox makebox rule strut mathstrut
phantom vphantom hphantom smash
frac sqrt sum prod int oint lim sup inf max min log ln exp sin cos tan cot sec csc sinh cosh tanh
arcsin arccos arctan deg det dim gcd hom ker Pr arg
left right big Big bigg Bigg bigl bigr Bigl Bigr biggl biggr Biggl Biggr middle
mathrm mathbf mathit mathsf mathtt mathcal mathnormal mathop mathrel mathbin mathord mathopen mathclose mathpunct mathinner
limits nolimits displaystyle textstyle scriptstyle scriptscriptstyle
overline widehat widetilde hat bar vec tilde dot ddot check breve acute grave mathring
stackrel overbrace underbrace choose over atop
not bmod pmod pod mod
c v u H t d b r k aa AA ae AE oe OE o O l L ss i j S P dag ddag copyright pounds LaTeX LaTeXe TeX
alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa varkappa lambda mu nu xi omicron pi varpi rho varrho sigma varsigma tau upsilon phi varphi chi psi omega
Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega
pm mp times div cdot ast star circ bullet cap cup uplus sqcap sqcup vee wedge setminus wr diamond bigtriangleup bigtriangledown
triangleleft triangleright lhd rhd unlhd unrhd oplus ominus otimes oslash odot bigcirc amalg
leq geq neq ne le ge ll gg equiv sim simeq asymp approx cong propto models prec succ preceq succeq
subset supset subseteq supseteq sqsubset sqsupset sqsubseteq sqsupseteq in ni notin vdash dashv perp mid parallel bowtie smile frown
leftarrow rightarrow leftrightarrow Leftarrow Rightarrow Leftrightarrow longleftarrow longrightarrow longleftrightarrow
Longleftarrow Longrightarrow Longleftrightarrow mapsto longmapsto uparrow downarrow updownarrow Uparrow Downarrow Updownarrow
nearrow searrow swarrow nwarrow hookleftarrow hookrightarrow to gets iff implies impliedby leadsto
infty partial nabla forall exists emptyset neg lnot land lor top bot angle triangle backslash surd flat natural sharp
clubsuit diamondsuit heartsuit spadesuit ell hbar imath jmath Re Im aleph wp dots ldots cdots vdots ddots dotsb dotsc dotsi dotsm dotso
verb lstinline
"""
KNOWN_COMMANDS = frozenset(_CORE_CMDS.split())

SPEC_LIST_KEYS = (
    "required_sections", "required_packages", "required_envs", "required_commands",
    "required_files", "forbidden_packages",
)


def normalize_spec(spec):
    if spec is None:
        return {}
    if not isinstance(spec, dict):
        raise ValueError("spec must be a JSON object")
    clean = {}
    for key in SPEC_LIST_KEYS:
        value = spec.get(key, [])
        if value is None:
            value = []
        if isinstance(value, str):
            value = [value]
        if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
            raise ValueError(f"spec.{key} must be a string or a list of strings")
        clean[key] = [x.strip() for x in value if x.strip()]
    for key in ("engine", "bib_backend", "main"):
        value = spec.get(key)
        if value is not None and not isinstance(value, str):
            raise ValueError(f"spec.{key} must be a string")
        clean[key] = value.strip() if isinstance(value, str) and value.strip() else None
    if clean["engine"] is not None:
        clean["engine"] = clean["engine"].lower()
    return clean


def split_keys(text):
    out = []
    for part in str(text or "").replace(";", ",").split(","):
        part = part.strip()
        if part:
            out.append(part)
    return out


def normalize_title(text):
    import re as _re
    s = _re.sub(r"\\[A-Za-z@]+\*?", " ", str(text or ""))
    s = s.replace("{", " ").replace("}", " ").replace("~", " ").replace("\\", " ")
    return " ".join(s.split()).strip().lower()
