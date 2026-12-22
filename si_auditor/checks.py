"""Core audit and deterministic auto-fix engine for SI units in LaTeX."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import difflib
from pathlib import Path
import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

CHECK_ORDER: Tuple[str, ...] = (
    "ITALIC_BARE_UNIT",
    "MISSING_THIN_SPACE",
    "DEPRECATED_INFORMAL_UNIT",
    "SI_CASE_ERROR",
    "RAW_MU_UNIT",
    "MIXED_SIUNITX_MACRO",
    "CHAINED_SLASH_UNIT",
    "MISSING_SIUNITX_PACKAGE",
)

ALL_CHECK_CODES = CHECK_ORDER

CHECK_DESCRIPTIONS: Dict[str, str] = {
    "ITALIC_BARE_UNIT": "Bare SI unit in math mode rendered in italics instead of upright \\mathrm{...} or siunitx.",
    "MISSING_THIN_SPACE": "Missing thin space (\\,) between numeric value and \\mathrm{...} SI unit.",
    "DEPRECATED_INFORMAL_UNIT": "Informal or deprecated unit name (sec, secs, deg, amps, volts, ohms, cc, micron).",
    "SI_CASE_ERROR": "Incorrect SI prefix/unit capitalization (e.g., Kg, Khz, Mhz, Ghz, Ms).",
    "RAW_MU_UNIT": "ASCII 'mu'/'u' micro prefix instead of \\mu (math) or \\micro (siunitx).",
    "MIXED_SIUNITX_MACRO": "Legacy siunitx v2 macro (\\SI, \\si) mixed with modern v3 macro (\\qty, \\unit).",
    "CHAINED_SLASH_UNIT": "Malformed chained slash unit (e.g., m/s/s instead of m/s^2).",
    "MISSING_SIUNITX_PACKAGE": "siunitx macro used without \\usepackage{siunitx} in preamble.",
}

# Unambiguous SI capitalization mistakes (exact token -> canonical SI token).
SI_CASE_FIXES: Dict[str, str] = {
    "Kg": "kg",
    "KG": "kg",
    "kG": "kg",
    "Khz": "kHz",
    "KHz": "kHz",
    "kHZ": "kHz",
    "KHZ": "kHz",
    "Mhz": "MHz",
    "MHZ": "MHz",
    "Ghz": "GHz",
    "GHZ": "GHz",
    "gHz": "GHz",
    "Thz": "THz",
    "THZ": "THz",
    "tHz": "THz",
    "hZ": "Hz",
    "HZ": "Hz",
    "Ms": "ms",
    "Kpa": "kPa",
    "KPa": "kPa",
    "KPA": "kPa",
    "Mpa": "MPa",
    "MPA": "MPa",
    "Gpa": "GPa",
    "GPA": "GPa",
    "Hpa": "hPa",
    "HPa": "hPa",
    "Kev": "keV",
    "KeV": "keV",
    "Mev": "MeV",
    "Gev": "GeV",
    "Tev": "TeV",
    "Ev": "eV",
    "Kv": "kV",
    "Kw": "kW",
    "Kj": "kJ",
    "Kn": "kN",
    "Km": "km",
    "Cm": "cm",
}

# Informal unit tokens -> (math_replacement, siunitx_replacement).
INFORMAL_UNIT_FIXES: Dict[str, Tuple[str, str]] = {
    "secs": ("s", "s"),
    "sec": ("s", "s"),
    "deg": (r"^{\circ}", r"\degree"),
    "amps": ("A", "A"),
    "volts": ("V", "V"),
    "ohms": (r"\Omega", r"\ohm"),
    "cc": ("cm^3", r"\cubic\centi\metre"),
    "microns": (r"\mu m", r"\micro\metre"),
    "micron": (r"\mu m", r"\micro\metre"),
}

# Micro base unit mapping: suffix -> (math_suffix, siunitx_unit_name).
_MICRO_BASE_UNITS: Dict[str, Tuple[str, str]] = {
    "m": ("m", r"\metre"),
    "s": ("s", r"\second"),
    "A": ("A", r"\ampere"),
    "V": ("V", r"\volt"),
    "F": ("F", r"\farad"),
    "H": ("H", r"\henry"),
    "W": ("W", r"\watt"),
    "T": ("T", r"\tesla"),
    "g": ("g", r"\gram"),
    "J": ("J", r"\joule"),
    "N": ("N", r"\newton"),
    "Pa": ("Pa", r"\pascal"),
    "C": ("C", r"\coulomb"),
    "S": ("S", r"\siemens"),
    "L": ("L", r"\litre"),
    "l": ("L", r"\litre"),
    "mol": ("mol", r"\mole"),
    "Hz": ("Hz", r"\hertz"),
    "K": ("K", r"\kelvin"),
    "Ohm": (r"\Omega", r"\ohm"),
    "ohm": (r"\Omega", r"\ohm"),
    r"\Omega": (r"\Omega", r"\ohm"),
}

# Known valid SI and accepted unit atoms (used to recognize unit expressions).
_KNOWN_UNIT_ATOMS = frozenset(
    {
        # SI base
        "m", "s", "kg", "A", "K", "mol", "cd",
        # SI derived
        "Hz", "N", "Pa", "J", "W", "C", "V", "F", "S", "Wb", "T", "H",
        "lm", "lx", "Bq", "Gy", "Sv", "kat", "rad", "sr",
        # Common prefixed forms
        "km", "cm", "mm", "nm", "pm", "fm",
        "ms", "ns", "ps", "fs",
        "g", "mg", "ng", "pg",
        "kHz", "MHz", "GHz", "THz", "mHz",
        "kN", "MN", "mN",
        "kPa", "MPa", "GPa", "hPa", "mPa", "mbar", "bar", "atm", "Torr",
        "kJ", "MJ", "GJ", "mJ", "nJ",
        "kW", "MW", "GW", "mW", "nW", "pW",
        "kV", "MV", "mV", "nV", "pV",
        "mA", "nA", "pA", "fA", "kA",
        "mF", "nF", "pF", "fF",
        "mH", "nH", "pH",
        "mT", "nT", "pT",
        "mC", "nC", "pC",
        "mS", "nS",
        "mmol", "nmol", "pmol", "kmol",
        "L", "mL", "nL", "pL", "dL",
        # Non-SI accepted / physics standard
        "eV", "keV", "MeV", "GeV", "TeV", "meV",
        "h", "min", "d", "yr", "au", "pc", "ly",
        "dB", "dBm", "rpm", "bit", "byte",
    }
)

# Bare units safe to flag after a whitespace-separated number in math mode.
# Sorted longest-first when building regexes.
_BARE_UNIT_CANDIDATES = sorted(
    _KNOWN_UNIT_ATOMS
    | set(SI_CASE_FIXES.keys())
    | set(INFORMAL_UNIT_FIXES.keys())
    | {f"u{k}" for k in _MICRO_BASE_UNITS if not k.startswith("\\")}
    | {f"mu{k}" for k in _MICRO_BASE_UNITS if not k.startswith("\\")},
    key=len,
    reverse=True,
)

# Single-letter units that also appear as algebra symbols; require stricter boundary.
_SINGLE_LETTER_UNITS = frozenset({"m", "s", "g", "A", "V", "K", "N", "J", "W", "T", "F", "H", "C", "S", "L", "h", "d"})

# Environments whose entire body should be ignored.
_IGNORED_ENVS = frozenset(
    {"verbatim", "verbatim*", "lstlisting", "minted", "comment", "filecontents", "filecontents*"}
)

_MATH_ENVS = frozenset(
    {
        "equation", "equation*",
        "align", "align*",
        "gather", "gather*",
        "multline", "multline*",
        "eqnarray", "eqnarray*",
        "flalign", "flalign*",
    }
)

# Macros whose arguments are non-unit metadata/paths/URLs.
_SKIP_MACROS_1ARG = frozenset(
    {
        "url", "label", "ref", "eqref", "pageref", "autoref", "cref", "Cref", "vref",
        "cite", "citep", "citet", "citealp", "citealt", "citeauthor", "citeyear",
        "bibliography", "bibliographystyle", "addbibresource", "input", "include",
        "includegraphics", "graphicspath", "documentclass", "usepackage",
    }
)

_SIUNITX_MODERN = frozenset({"qty", "unit", "qtyrange", "qtylist"})
_SIUNITX_LEGACY = frozenset({"SI", "si", "SIrange", "SIlist"})
_SIUNITX_ALL = _SIUNITX_MODERN | _SIUNITX_LEGACY
_LEGACY_TO_MODERN: Dict[str, str] = {
    "SI": "qty",
    "si": "unit",
    "SIrange": "qtyrange",
    "SIlist": "qtylist",
}

_UNIT_MACRO_ARG_COUNT: Dict[str, Tuple[int, int]] = {
    # macro_name: (total_mandatory_args, unit_arg_index_0based)
    "qty": (2, 1),
    "SI": (2, 1),
    "unit": (1, 0),
    "si": (1, 0),
    "qtyrange": (3, 2),
    "SIrange": (3, 2),
    "qtylist": (2, 1),
    "SIlist": (2, 1),
}

_SI_CASE_PATTERN = re.compile(
    r"(?<![A-Za-z\\])(" + "|".join(sorted(map(re.escape, SI_CASE_FIXES), key=len, reverse=True)) + r")(?![A-Za-z])"
)

_INFORMAL_PATTERN = re.compile(
    r"(?<![A-Za-z\\])(" + "|".join(sorted(map(re.escape, INFORMAL_UNIT_FIXES), key=len, reverse=True)) + r")(?![A-Za-z])"
)

# Micro prefixes: "mu m", "mum", "um", "mu\Omega", "u\Omega", "mu ohm", etc.
_RAW_MU_SUFFIXES = sorted(_MICRO_BASE_UNITS.keys(), key=len, reverse=True)
_RAW_MU_SUFFIX_RE = "|".join(re.escape(k) for k in _RAW_MU_SUFFIXES)
_RAW_MU_PATTERN = re.compile(
    rf"(?<![A-Za-z\\])(?:mu[ \t]*|u)(?P<base>{_RAW_MU_SUFFIX_RE})(?![A-Za-z])"
)
# Prose-safe raw mu pattern (excludes ambiguous bare "us" unless preceded by "mu").
_PROSE_MU_SUFFIXES = [k for k in _RAW_MU_SUFFIXES if k not in {"s", "l"}]
_PROSE_MU_RE = "|".join(re.escape(k) for k in _PROSE_MU_SUFFIXES)
_PROSE_RAW_MU_PATTERN = re.compile(
    rf"(?<![A-Za-z\\])(?:mu[ \t]*(?P<base1>{_RAW_MU_SUFFIX_RE})|u(?P<base2>{_PROSE_MU_RE}))(?![A-Za-z])"
)

# Number pattern for units in math/prose.
_NUM_RE_STR = r"(?:(?:\d+\.\d+|\.\d+|\d+)(?:[eE][+-]?\d+)?(?:\s*\\times\s*10\^\{?[+-]?\d+\}?)?|10\^\{?[+-]?\d+\}?)"
_NUM_OPT_PAREN_STR = rf"(?:{_NUM_RE_STR}(?:\(\d+\))?)"

# Chained slash patterns:
# 1) Repeated trailing denominator: m/s/s -> m/s^2, N/m/m -> N/m^2
_CHAINED_REPEAT_RE = re.compile(
    r"(?<![A-Za-z0-9/\\])([A-Za-z\\]+(?:\^\{?[+-]?\d+\}?)?)/([A-Za-z]+)/\2(?![A-Za-z0-9_^/])"
)
# 2) Repeated trailing denominator with power: m/s^2/s -> m/s^3
_CHAINED_POWER_REPEAT_RE = re.compile(
    r"(?<![A-Za-z0-9/\\])([A-Za-z\\]+(?:\^\{?[+-]?\d+\}?)?)/([A-Za-z]+)\^\{?(\d+)\}?/\2(?![A-Za-z0-9_^/])"
)
# 3) Three-level distinct slash chain: kg/m/s^2 -> kg/(m\,s^2)
_CHAINED_TRIPLE_RE = re.compile(
    r"(?<![A-Za-z0-9/\\])([A-Za-z\\]+(?:\^\{?[+-]?\d+\}?)?)/([A-Za-z\\]+(?:\^\{?[+-]?\d+\}?)?)/([A-Za-z\\]+(?:\^\{?[+-]?\d+\}?)?)(?![A-Za-z0-9_^/])"
)
# 4) Longer trailing chain (e.g., kg/m/s/s) handled by looping repeat + triple.

# Prebuilt bare unit atom regex (for compound detection inside math).
_ATOM_ALT = "|".join(re.escape(a) for a in _BARE_UNIT_CANDIDATES)
_UNIT_EXPR_BODY = rf"(?:{_ATOM_ALT})(?:\^\{{\s*[+-]?\d+\s*\}}|\^[+-]?\d+)?(?:(?:/|\\cdot\s*|\.)(?:{_ATOM_ALT})(?:\^\{{\s*[+-]?\d+\s*\}}|\^[+-]?\d+)?)*"
_BARE_UNIT_IN_MATH_RE = re.compile(
    rf"(?P<num>{_NUM_OPT_PAREN_STR})(?P<sep>(?:[ \t]+|~|\\[ \t])|(?:\\,))(?P<unit>(?:mu[ \t]+(?:{_RAW_MU_SUFFIX_RE})|{_UNIT_EXPR_BODY}))(?![A-Za-z0-9_])"
)

# Prose unit regex for obvious unit mistakes after a number outside math.
_PROSE_SLOPPY_ATOMS = sorted(
    set(SI_CASE_FIXES.keys())
    | set(INFORMAL_UNIT_FIXES.keys())
    | {f"u{k}" for k in _PROSE_MU_SUFFIXES if not k.startswith("\\")}
    | {f"mu{k}" for k in _RAW_MU_SUFFIXES if not k.startswith("\\")},
    key=len,
    reverse=True,
)
_PROSE_SLOPPY_RE = re.compile(
    rf"(?<![\\A-Za-z])(?P<num>{_NUM_OPT_PAREN_STR})(?P<sep>[ \t]+|~)(?P<unit>(?:mu[ \t]+(?:{_RAW_MU_SUFFIX_RE})|(?:{'|'.join(re.escape(a) for a in _PROSE_SLOPPY_ATOMS)})|[A-Za-z]+/[A-Za-z]+/[A-Za-z]+(?:\^\{{\d+\}}|\^\d+)?))(?![A-Za-z0-9_])"
)

# Missing thin space between a number and \mathrm{...}
_NUM_BEFORE_MATHRM_RE = re.compile(
    rf"(?P<num>{_NUM_OPT_PAREN_STR}|\d+\s*\\pm\s*{_NUM_OPT_PAREN_STR}|\([^()]*\d[^()]*\))(?P<sep>\\,|\\thinspace|[ \t~]*|\\ )(?P<macro>\\mathrm\{{)"
)

_PACKAGE_SIUNITX_RE = re.compile(
    r"\\usepackage\s*(?:\[[^\]]*\])?\s*\{[^}]*\bsiunitx\b[^}]*\}"
)
_DOC_CLASS_RE = re.compile(r"\\documentclass\s*(?:\[[^\]]*\])?\s*\{[^}]*\}")
_USEPACKAGE_LINE_RE = re.compile(r"^[ \t]*\\usepackage\s*(?:\[[^\]]*\])?\s*\{[^}]*\}.*$", re.MULTILINE)
_BEGIN_DOC_RE = re.compile(r"^[ \t]*\\begin\{document\}", re.MULTILINE)


@dataclass
class Finding:
    """Single SI-unit audit finding."""

    code: str
    severity: str
    line: int
    column: int
    message: str
    snippet: str
    suggestion: str = ""
    file: str = "<input>"


@dataclass
class CheckSummary:
    """Per-check rollup included in AuditReport."""

    code: str
    status: str
    count: int
    description: str


@dataclass
class AuditReport:
    """Full audit report for a single LaTeX file or text buffer."""

    target: str
    verdict: str
    score: int
    errors: int
    warnings: int
    checks: List[CheckSummary] = field(default_factory=list)
    findings: List[Finding] = field(default_factory=list)

    def to_dict(self) -> Dict[str, object]:
        return {
            "target": self.target,
            "verdict": self.verdict,
            "score": self.score,
            "errors": self.errors,
            "warnings": self.warnings,
            "checks": [asdict(c) for c in self.checks],
            "findings": [asdict(f) for f in self.findings],
        }


def _line_col(text: str, offset: int) -> Tuple[int, int]:
    """Convert 0-based character offset to 1-based (line, column)."""
    line = text.count("\n", 0, offset) + 1
    last_nl = text.rfind("\n", 0, offset)
    col = offset - last_nl
    return line, col


def _line_snippet(text: str, offset: int, limit: int = 100) -> str:
    """Return the trimmed line containing offset."""
    start = text.rfind("\n", 0, offset) + 1
    end = text.find("\n", offset)
    if end == -1:
        end = len(text)
    line = text[start:end].strip()
    return line if len(line) <= limit else line[: limit - 3] + "..."


def _is_escaped(text: str, idx: int) -> bool:
    """True when text[idx] is preceded by an odd number of backslashes."""
    bs = 0
    j = idx - 1
    while j >= 0 and text[j] == "\\":
        bs += 1
        j -= 1
    return (bs % 2) == 1


def _find_matching_brace(text: str, open_idx: int) -> int:
    """Return index of matching '}' for '{' at open_idx, or -1 if unmatched."""
    if open_idx >= len(text) or text[open_idx] != "{":
        return -1
    depth = 0
    i = open_idx
    while i < len(text):
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _find_matching_bracket(text: str, open_idx: int) -> int:
    """Return index of matching ']' for '[' at open_idx, or -1 if unmatched."""
    if open_idx >= len(text) or text[open_idx] != "[":
        return -1
    depth = 0
    i = open_idx
    while i < len(text):
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _mask_comments_only(text: str) -> str:
    """Return equal-length copy of text with unescaped % comments replaced by spaces."""
    chars = list(text)
    n = len(chars)
    i = 0
    while i < n:
        ch = text[i]
        if ch == "%" and not _is_escaped(text, i):
            end = text.find("\n", i)
            if end == -1:
                end = n
            for k in range(i, end):
                if chars[k] != "\r":
                    chars[k] = " "
            i = end + 1
            continue
        i += 1
    return "".join(chars)


def _mask_non_code(text: str) -> str:
    """Return equal-length copy of text with comments/verbatim/paths masked by spaces.

    Newlines are preserved so line/column offsets remain exact.
    """
    chars = list(_mask_comments_only(text))
    n = len(chars)

    def blank(start: int, end: int) -> None:
        for k in range(max(0, start), min(n, end)):
            if chars[k] != "\n" and chars[k] != "\r":
                chars[k] = " "

    # 2) Mask verbatim-like environments.
    work = "".join(chars)
    for env in _IGNORED_ENVS:
        pat = re.compile(rf"\\begin\{{{re.escape(env)}\}}.*?\\end\{{{re.escape(env)}\}}", re.DOTALL)
        for m in pat.finditer(work):
            blank(m.start(), m.end())

    # 3) Mask \verb|...| and \verb*|...|.
    work = "".join(chars)
    for m in re.finditer(r"\\verb\*?(.)" , work):
        delim = m.group(1)
        end = work.find(delim, m.end())
        if end != -1:
            blank(m.start(), end + 1)

    # 4) Mask non-unit metadata macros (URLs, paths, refs, labels, cites).
    work = "".join(chars)
    macro_pat = re.compile(r"\\(" + "|".join(sorted(_SKIP_MACROS_1ARG, key=len, reverse=True)) + r")\*?(?![A-Za-z])")
    for m in macro_pat.finditer(work):
        pos = m.end()
        while pos < n and work[pos] in " \t":
            pos += 1
        if pos < n and work[pos] == "[":
            b_end = _find_matching_bracket(work, pos)
            if b_end != -1:
                pos = b_end + 1
        while pos < n and work[pos] in " \t":
            pos += 1
        if pos < n and work[pos] == "{":
            c_end = _find_matching_brace(work, pos)
            if c_end != -1:
                blank(m.start(), c_end + 1)

    # 5) Mask first arg (URL) of \href{url}{text}.
    work = "".join(chars)
    for m in re.finditer(r"\\href(?![A-Za-z])", work):
        pos = m.end()
        while pos < n and work[pos] in " \t":
            pos += 1
        if pos < n and work[pos] == "{":
            c_end = _find_matching_brace(work, pos)
            if c_end != -1:
                blank(m.start(), c_end + 1)

    return "".join(chars)


@dataclass
class _MacroCall:
    name: str
    start: int
    end: int
    name_end: int
    args: List[Tuple[int, int]]  # (inner_start, inner_end) for each mandatory {...} arg


def _extract_macro_calls(masked: str, names: Iterable[str], arg_count_map: Dict[str, int]) -> List[_MacroCall]:
    """Find top-level calls to macros in `names` with exact brace-matched arg spans."""
    name_set = sorted(names, key=len, reverse=True)
    pat = re.compile(r"\\(" + "|".join(re.escape(x) for x in name_set) + r")(?![A-Za-z])")
    calls: List[_MacroCall] = []
    n = len(masked)
    for m in pat.finditer(masked):
        name = m.group(1)
        expected = arg_count_map[name]
        pos = m.end()
        while pos < n and masked[pos] in " \t":
            pos += 1
        if pos < n and masked[pos] == "[":
            b_end = _find_matching_bracket(masked, pos)
            if b_end == -1:
                continue
            pos = b_end + 1
        args: List[Tuple[int, int]] = []
        ok = True
        for _ in range(expected):
            while pos < n and masked[pos] in " \t":
                pos += 1
            if pos >= n or masked[pos] != "{":
                ok = False
                break
            c_end = _find_matching_brace(masked, pos)
            if c_end == -1:
                ok = False
                break
            args.append((pos + 1, c_end))
            pos = c_end + 1
        if ok:
            calls.append(_MacroCall(name=name, start=m.start(), end=pos, name_end=m.end(), args=args))
    return calls


def _find_math_spans(masked: str) -> List[Tuple[int, int, int, int]]:
    """Return list of non-overlapping (outer_start, outer_end, inner_start, inner_end) math spans."""
    spans: List[Tuple[int, int, int, int]] = []
    n = len(masked)

    # First collect named math environments.
    env_pat = re.compile(r"\\begin\{(" + "|".join(re.escape(e) for e in _MATH_ENVS) + r")\}")
    i = 0
    occupied: List[Tuple[int, int]] = []
    for m in env_pat.finditer(masked):
        env = m.group(1)
        end_pat = re.compile(rf"\\end\{{{re.escape(env)}\}}")
        em = end_pat.search(masked, m.end())
        if em:
            spans.append((m.start(), em.end(), m.end(), em.start()))
            occupied.append((m.start(), em.end()))

    def in_occupied(idx: int) -> bool:
        for s, e in occupied:
            if s <= idx < e:
                return True
        return False

    # Scan inline/display math delimiters outside math environments.
    i = 0
    while i < n:
        if in_occupied(i):
            i += 1
            continue
        if masked.startswith(r"\[", i) and not _is_escaped(masked, i):
            j = i + 2
            while j < n:
                if masked.startswith(r"\]", j) and not _is_escaped(masked, j):
                    spans.append((i, j + 2, i + 2, j))
                    i = j + 2
                    break
                j += 1
            else:
                i += 2
            continue
        if masked.startswith(r"\(", i) and not _is_escaped(masked, i):
            j = i + 2
            while j < n:
                if masked.startswith(r"\)", j) and not _is_escaped(masked, j):
                    spans.append((i, j + 2, i + 2, j))
                    i = j + 2
                    break
                j += 1
            else:
                i += 2
            continue
        if masked.startswith("$$", i) and not _is_escaped(masked, i):
            j = i + 2
            while j < n:
                if masked.startswith("$$", j) and not _is_escaped(masked, j):
                    spans.append((i, j + 2, i + 2, j))
                    i = j + 2
                    break
                j += 1
            else:
                i += 2
            continue
        if masked[i] == "$" and not _is_escaped(masked, i):
            j = i + 1
            while j < n:
                if masked[j] == "$" and not _is_escaped(masked, j):
                    spans.append((i, j + 1, i + 1, j))
                    i = j + 1
                    break
                j += 1
            else:
                i += 1
            continue
        i += 1

    spans.sort(key=lambda t: t[0])
    return spans


def _looks_like_unit_expr(content: str) -> bool:
    """Return True if a \\mathrm{...} payload looks like a physical unit expression."""
    cleaned = content.strip()
    if not cleaned:
        return False
    # Reject ordinals / dimension tags like 1st, 2nd, 3rd, 4th, D, max, min, eff, tot, in, out.
    if cleaned in {"D", "st", "nd", "rd", "th", "max", "min", "eff", "tot", "in", "out", "abs", "Re", "Im", "const", "diag", "Tr", "T"}:
        return False
    # Split on unit separators and strip exponents/parens.
    stripped = re.sub(r"\\,|\\cdot|\\;|\\quad|\\micro|\\mu|\\Omega|\\ohm|\\degree|\\cubic|\\centi|\\metre|\\meter|\\second|\\ampere|\\volt|\\farad|\\henry|\\watt|\\tesla|\\gram|\\joule|\\newton|\\pascal|\\coulomb|\\siemens|\\litre|\\mole|\\hertz|\\kelvin", " ", cleaned)
    stripped = re.sub(r"\^\{[+-]?\d+\}|\^[+-]?\d+|\^\{\\circ\}", "", stripped)
    tokens = [tok for tok in re.split(r"[\s/().\u00b7]+", stripped) if tok]
    if not tokens:
        # Purely composed of macros like \mu, \Omega, \degree, etc.
        return any(m in cleaned for m in (r"\mu", r"\micro", r"\Omega", r"\ohm", r"\degree", r"\circ"))
    valid = (
        _KNOWN_UNIT_ATOMS
        | set(SI_CASE_FIXES.keys())
        | set(INFORMAL_UNIT_FIXES.keys())
        | {f"u{k}" for k in _MICRO_BASE_UNITS if not k.startswith("\\")}
        | {f"mu{k}" for k in _MICRO_BASE_UNITS if not k.startswith("\\")}
    )
    # Require every token to be a known unit atom (or raw 'mu' prefix before a unit atom).
    if not tokens:
        return False
    i = 0
    saw_unit = False
    while i < len(tokens):
        tok = tokens[i]
        if tok == "mu" and i + 1 < len(tokens) and tokens[i + 1] in valid:
            i += 1
            continue
        if tok not in valid:
            return False
        saw_unit = True
        i += 1
    return saw_unit


def _fix_chained_slash(expr: str, siunitx: bool) -> Tuple[str, bool]:
    """Normalize malformed chained slash units like m/s/s -> m/s^2."""
    changed = False
    out = expr
    for _ in range(4):
        step_changed = False

        def repl_pow(m: re.Match[str]) -> str:
            nonlocal step_changed
            step_changed = True
            num, den, p = m.group(1), m.group(2), int(m.group(3))
            return f"{num}/{den}^{p + 1}"

        out = _CHAINED_POWER_REPEAT_RE.sub(repl_pow, out)

        def repl_rep(m: re.Match[str]) -> str:
            nonlocal step_changed
            # Guard against URL/date fragments (numbers).
            if m.group(1).isdigit() or m.group(2).isdigit():
                return m.group(0)
            step_changed = True
            return f"{m.group(1)}/{m.group(2)}^2"

        out = _CHAINED_REPEAT_RE.sub(repl_rep, out)
        if step_changed:
            changed = True
            continue
        break

    def repl_triple(m: re.Match[str]) -> str:
        nonlocal changed
        a, b, c = m.group(1), m.group(2), m.group(3)
        if a.isdigit() or b.isdigit() or c.isdigit():
            return m.group(0)
        changed = True
        sep = "." if siunitx else r"\,"
        return f"{a}/({b}{sep}{c})"

    out = _CHAINED_TRIPLE_RE.sub(repl_triple, out)
    return out, changed


def _fix_unit_payload(expr: str, siunitx: bool) -> Tuple[str, List[Tuple[str, int, str]]]:
    """Normalize a single unit payload (inside siunitx arg, \\mathrm{}, or bare unit).

    Returns (fixed_expr, list of (check_code, rel_offset, description)).
    """
    issues: List[Tuple[str, int, str]] = []
    out = expr

    # 1) CHAINED_SLASH_UNIT
    chained_out, did_chain = _fix_chained_slash(out, siunitx=siunitx)
    if did_chain:
        issues.append(("CHAINED_SLASH_UNIT", 0, f"Malformed chained slash unit '{out}' -> '{chained_out}'."))
        out = chained_out

    # 2) SI_CASE_ERROR
    def repl_case(m: re.Match[str]) -> str:
        tok = m.group(1)
        fixed = SI_CASE_FIXES[tok]
        issues.append(("SI_CASE_ERROR", m.start(), f"Incorrect SI capitalization '{tok}' -> '{fixed}'."))
        return fixed

    out = _SI_CASE_PATTERN.sub(repl_case, out)

    # 3) DEPRECATED_INFORMAL_UNIT
    def repl_informal(m: re.Match[str]) -> str:
        tok = m.group(1)
        math_rep, si_rep = INFORMAL_UNIT_FIXES[tok]
        fixed = si_rep if siunitx else math_rep
        issues.append(("DEPRECATED_INFORMAL_UNIT", m.start(), f"Informal unit '{tok}' -> '{fixed}'."))
        return fixed

    out = _INFORMAL_PATTERN.sub(repl_informal, out)

    # 4) RAW_MU_UNIT
    def repl_mu(m: re.Match[str]) -> str:
        base = m.group("base")
        math_suf, si_unit = _MICRO_BASE_UNITS[base]
        fixed = rf"\micro{si_unit}" if siunitx else rf"\mu {math_suf}"
        issues.append(("RAW_MU_UNIT", m.start(), f"Raw micro prefix '{m.group(0)}' -> '{fixed}'."))
        return fixed

    out = _RAW_MU_PATTERN.sub(repl_mu, out)
    return out, issues


def _normalize_bare_unit_token(unit_tok: str) -> Tuple[str, List[str]]:
    """Normalize a bare math unit token and return (replacement_latex, extra_codes).

    Returns the complete replacement after `num\\,`.
    """
    fixed_payload, sub_issues = _fix_unit_payload(unit_tok, siunitx=False)
    codes = [c for c, _, _ in sub_issues]
    if fixed_payload == r"^{\circ}":
        return r"^{\circ}", codes
    return rf"\mathrm{{{fixed_payload}}}", codes


def _apply_edits(text: str, edits: List[Tuple[int, int, str]]) -> str:
    """Apply non-overlapping (start, end, replacement) edits to text."""
    if not edits:
        return text
    edits_sorted = sorted(edits, key=lambda e: (e[0], e[1]), reverse=True)
    result = text
    prev_start = len(text) + 1
    for start, end, repl in edits_sorted:
        if end > prev_start:
            continue
        result = result[:start] + repl + result[end:]
        prev_start = start
    return result


def _is_inside_spans(start: int, end: int, spans: Sequence[Tuple[int, int]]) -> bool:
    for s, e in spans:
        if start >= s and end <= e:
            return True
    return False


def _overlaps_spans(start: int, end: int, spans: Sequence[Tuple[int, int]]) -> bool:
    for s, e in spans:
        if start < e and end > s:
            return True
    return False


def _build_report(target: str, findings: List[Finding]) -> AuditReport:
    counts: Dict[str, int] = {code: 0 for code in CHECK_ORDER}
    sev_by_code: Dict[str, List[str]] = {code: [] for code in CHECK_ORDER}
    errors = 0
    warnings = 0
    for f in findings:
        counts[f.code] = counts.get(f.code, 0) + 1
        sev_by_code.setdefault(f.code, []).append(f.severity)
        if f.severity == "ERROR":
            errors += 1
        else:
            warnings += 1

    checks: List[CheckSummary] = []
    score_sum = 0
    for code in CHECK_ORDER:
        sevs = sev_by_code[code]
        if "ERROR" in sevs:
            status = "FAIL"
            score_sum += 0
        elif "WARN" in sevs:
            status = "WARN"
            score_sum += 70
        else:
            status = "PASS"
            score_sum += 100
        checks.append(
            CheckSummary(
                code=code,
                status=status,
                count=counts[code],
                description=CHECK_DESCRIPTIONS[code],
            )
        )

    score = int(round(score_sum / len(CHECK_ORDER)))
    if errors > 0:
        verdict = "FAIL"
    elif warnings > 0:
        verdict = "WARN"
    else:
        verdict = "PASS"

    findings_sorted = sorted(findings, key=lambda x: (x.line, x.column, x.code))
    return AuditReport(
        target=target,
        verdict=verdict,
        score=score,
        errors=errors,
        warnings=warnings,
        checks=checks,
        findings=findings_sorted,
    )


def _analyze_and_optionally_fix(text: str, filename: str = "<input>") -> Tuple[AuditReport, str]:
    """Run all 8 checks and compute a single deterministic auto-fix result."""
    comments_masked = _mask_comments_only(text)
    masked = _mask_non_code(text)
    findings: List[Finding] = []
    edits: List[Tuple[int, int, str]] = []

    def add_finding(code: str, offset: int, message: str, suggestion: str = "", severity: str = "ERROR") -> None:
        line, col = _line_col(text, offset)
        findings.append(
            Finding(
                code=code,
                severity=severity,
                line=line,
                column=col,
                message=message,
                snippet=_line_snippet(text, offset),
                suggestion=suggestion,
                file=filename,
            )
        )

    # Extract siunitx macro calls.
    siunitx_arg_counts = {k: v[0] for k, v in _UNIT_MACRO_ARG_COUNT.items()}
    si_calls = _extract_macro_calls(masked, _SIUNITX_ALL, siunitx_arg_counts)
    si_spans = [(c.start, c.end) for c in si_calls]

    # Check 8: MISSING_SIUNITX_PACKAGE
    has_siunitx_pkg = bool(_PACKAGE_SIUNITX_RE.search(comments_masked))
    if si_calls and not has_siunitx_pkg:
        first_call = si_calls[0]
        add_finding(
            "MISSING_SIUNITX_PACKAGE",
            first_call.start,
            f"Macro '\\{first_call.name}' is used without \\usepackage{{siunitx}} in the preamble.",
            r"\usepackage{siunitx}",
        )
        usepkg_matches = list(_USEPACKAGE_LINE_RE.finditer(comments_masked))
        if usepkg_matches:
            insert_pos = usepkg_matches[-1].end()
            edits.append((insert_pos, insert_pos, "\n\\usepackage{siunitx}"))
        else:
            dc_m = _DOC_CLASS_RE.search(comments_masked)
            if dc_m:
                line_end = text.find("\n", dc_m.end())
                insert_pos = line_end if line_end != -1 else dc_m.end()
                edits.append((insert_pos, insert_pos, "\n\\usepackage{siunitx}"))
            else:
                bd_m = _BEGIN_DOC_RE.search(comments_masked)
                if bd_m:
                    edits.append((bd_m.start(), bd_m.start(), "\\usepackage{siunitx}\n"))
                else:
                    edits.append((0, 0, "\\usepackage{siunitx}\n"))

    # Check 6: MIXED_SIUNITX_MACRO
    modern_calls = [c for c in si_calls if c.name in _SIUNITX_MODERN]
    legacy_calls = [c for c in si_calls if c.name in _SIUNITX_LEGACY]
    if modern_calls and legacy_calls:
        for lc in legacy_calls:
            modern_name = _LEGACY_TO_MODERN[lc.name]
            add_finding(
                "MIXED_SIUNITX_MACRO",
                lc.start,
                f"Legacy '\\{lc.name}' mixed with modern '\\{modern_calls[0].name}' in the same document.",
                f"\\{modern_name}",
            )
            edits.append((lc.start, lc.name_end, f"\\{modern_name}"))

    # Check unit payloads inside siunitx macros.
    for call in si_calls:
        unit_idx = _UNIT_MACRO_ARG_COUNT[call.name][1]
        u_start, u_end = call.args[unit_idx]
        raw_unit = text[u_start:u_end]
        fixed_unit, sub_issues = _fix_unit_payload(raw_unit, siunitx=True)
        for code, rel, msg in sub_issues:
            add_finding(code, u_start + rel, msg, fixed_unit)
        if fixed_unit != raw_unit:
            edits.append((u_start, u_end, fixed_unit))

    # Extract \mathrm{...} and \text{...} calls outside siunitx macros.
    mathrm_calls = [
        c
        for c in _extract_macro_calls(masked, ("mathrm", "text", "textup", "textrm"), {"mathrm": 1, "text": 1, "textup": 1, "textrm": 1})
        if not _overlaps_spans(c.start, c.end, si_spans)
    ]
    mathrm_spans = [(c.start, c.end) for c in mathrm_calls]

    # Check payloads inside \mathrm{...} / \text{...} when they look like units.
    for call in mathrm_calls:
        u_start, u_end = call.args[0]
        raw_unit = text[u_start:u_end]
        if not _looks_like_unit_expr(raw_unit):
            continue
        fixed_unit, sub_issues = _fix_unit_payload(raw_unit, siunitx=False)
        for code, rel, msg in sub_issues:
            add_finding(code, u_start + rel, msg, r"^{\circ}" if fixed_unit == r"^{\circ}" else rf"\mathrm{{{fixed_unit}}}")
        if fixed_unit != raw_unit:
            if fixed_unit == r"^{\circ}":
                edits.append((call.start, call.end, r"^{\circ}"))
            else:
                edits.append((u_start, u_end, fixed_unit))

    # Check math spans for MISSING_THIN_SPACE and ITALIC_BARE_UNIT (plus embedded issues).
    math_spans = _find_math_spans(masked)
    math_inner_ranges = [(i_s, i_e) for _, _, i_s, i_e in math_spans]

    for _, _, m_start, m_end in math_spans:
        seg = masked[m_start:m_end]

        # Check 2: MISSING_THIN_SPACE before \mathrm{...}
        for m in _NUM_BEFORE_MATHRM_RE.finditer(seg):
            abs_pos = m_start + m.start("macro")
            sep = m.group("sep")
            if sep in {r"\,", r"\thinspace"}:
                continue
            # Ensure the target \mathrm{...} looks like a unit.
            brace_open = m_start + m.end("macro") - 1
            brace_close = _find_matching_brace(masked, brace_open)
            if brace_close == -1:
                continue
            unit_inner = text[brace_open + 1 : brace_close]
            if unit_inner.strip() == "deg" or not _looks_like_unit_expr(unit_inner):
                continue
            sep_start = m_start + m.start("sep")
            sep_end = m_start + m.end("sep")
            add_finding(
                "MISSING_THIN_SPACE",
                abs_pos,
                f"Missing thin space '\\,' between '{m.group('num')}' and '\\mathrm{{{unit_inner}}}'.",
                f"{m.group('num')}\\,\\mathrm{{{unit_inner}}}",
            )
            edits.append((sep_start, sep_end, r"\,"))

        # Check 1: ITALIC_BARE_UNIT (and normalize inline informal/case/mu/chained errors)
        for m in _BARE_UNIT_IN_MATH_RE.finditer(seg):
            u_start = m_start + m.start("unit")
            u_end = m_start + m.end("unit")
            if _overlaps_spans(u_start, u_end, mathrm_spans) or _overlaps_spans(u_start, u_end, si_spans):
                continue
            # Do not match right after a backslash command (e.g. \sec, \mu, \sin).
            if u_start > 0 and masked[u_start - 1] == "\\":
                continue
            raw_unit = text[u_start:u_end]
            # Extra safety for single-letter units followed by algebra punctuation or subscripts/superscripts.
            if raw_unit in _SINGLE_LETTER_UNITS:
                if u_end < len(masked) and masked[u_end] in "_({[":
                    continue
                if m.group("sep") == r"\,":
                    # e.g. $2\,m$ with explicit thin space is still bare italic unit.
                    pass
                # Avoid matching `$2 m c^2$` where another bare variable letter immediately follows.
                rest = masked[u_end:m_end]
                if re.match(r"^[ \t]+[a-zA-Z](?![a-zA-Z])", rest) and not raw_unit in {"kg"}:
                    continue
            # Avoid matching `10 g` when followed by `(` like `g(x)`.
            if u_end < len(masked) and masked[u_end] in "(":
                continue
            # Avoid matching scientific notation marker or unknown words.
            if not _looks_like_unit_expr(raw_unit):
                continue

            sep = m.group("sep")
            sep_start = m_start + m.start("sep")
            sep_end = m_start + m.end("sep")
            fixed_unit, sub_issues = _fix_unit_payload(raw_unit, siunitx=False)
            for code, rel, msg in sub_issues:
                add_finding(code, u_start + rel, msg, rf"\mathrm{{{fixed_unit}}}" if fixed_unit != r"^{\circ}" else r"^{\circ}")

            if fixed_unit == r"^{\circ}":
                add_finding(
                    "ITALIC_BARE_UNIT",
                    u_start,
                    f"Bare unit '{raw_unit}' in math mode should use upright degree symbol.",
                    f"{m.group('num')}^{{\\circ}}",
                )
                edits.append((sep_start, u_end, r"^{\circ}"))
            else:
                replacement = rf"\,\mathrm{{{fixed_unit}}}"
                add_finding(
                    "ITALIC_BARE_UNIT",
                    u_start,
                    f"Bare italic unit '{raw_unit}' in math mode should be upright '\\mathrm{{{fixed_unit}}}'.",
                    f"{m.group('num')}{replacement}",
                )
                edits.append((sep_start, u_end, replacement))

    # Check prose text (outside math, siunitx, and \mathrm) for obvious sloppy units.
    # Avoid matching inside preamble (\documentclass, \title, etc. are already mostly clean).
    body_start = 0
    bd_m = _BEGIN_DOC_RE.search(masked)
    if bd_m:
        body_start = bd_m.end()

    for m in _PROSE_SLOPPY_RE.finditer(masked, body_start):
        pos_start = m.start()
        pos_end = m.end()
        if _overlaps_spans(pos_start, pos_end, si_spans) or _overlaps_spans(pos_start, pos_end, mathrm_spans):
            continue
        if _overlaps_spans(pos_start, pos_end, [(s, e) for s, e, _, _ in math_spans]):
            continue
        # Ensure we didn't capture a valid chained expression like foo/bar/baz in prose that isn't units.
        raw_unit = text[m.start("unit") : m.end("unit")]
        if not _looks_like_unit_expr(raw_unit):
            continue
        fixed_unit, sub_issues = _fix_unit_payload(raw_unit, siunitx=False)
        if not sub_issues:
            continue
        num_str = m.group("num")
        u_start = m.start("unit")
        if fixed_unit == r"^{\circ}":
            suggestion = f"${num_str}^{{\\circ}}$"
        else:
            suggestion = f"${num_str}\\,\\mathrm{{{fixed_unit}}}$"
        for code, rel, msg in sub_issues:
            add_finding(code, u_start + rel, msg, suggestion)
        edits.append((pos_start, pos_end, suggestion))

    fixed_text = _apply_edits(text, edits)
    report = _build_report(filename, findings)
    return report, fixed_text


def audit_text(text: str, filename: str = "<input>") -> AuditReport:
    """Audit a LaTeX string for SI unit hygiene issues across all 8 checks."""
    report, _ = _analyze_and_optionally_fix(text, filename=filename)
    return report


def fix_text(text: str, filename: str = "<input>", max_passes: int = 3) -> Tuple[str, AuditReport]:
    """Deterministically auto-fix SI unit issues and return (fixed_text, initial_report)."""
    initial_report, current = _analyze_and_optionally_fix(text, filename=filename)
    for _ in range(max_passes - 1):
        _, next_text = _analyze_and_optionally_fix(current, filename=filename)
        if next_text == current:
            break
        current = next_text
    return current, initial_report


def preview_fix_diff(
    text: str,
    filename: str = "<input>",
    max_passes: int = 3,
) -> Tuple[str, AuditReport]:
    """Generate a non-mutating unified diff preview for deterministic SI-unit auto-repairs.

    Returns ``(diff_text, initial_report)``. ``diff_text`` is empty when no changes are needed.
    """
    fixed, initial_report = fix_text(text, filename=filename, max_passes=max_passes)
    if fixed == text:
        return "", initial_report
    orig_lines = text.splitlines(keepends=True)
    fixed_lines = fixed.splitlines(keepends=True)
    diff_lines = list(
        difflib.unified_diff(
            orig_lines,
            fixed_lines,
            fromfile=f"a/{filename}",
            tofile=f"b/{filename}",
        )
    )
    diff_text = "".join(diff_lines)
    if diff_text and not diff_text.endswith("\n"):
        diff_text += "\n"
    return diff_text, initial_report


def audit_file(path: str | Path) -> AuditReport:
    """Audit a single `.tex` file on disk."""
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    return audit_text(text, filename=str(p))


def iter_tex_files(target: str | Path) -> List[Path]:
    """Return sorted `.tex` files for a file path or directory."""
    p = Path(target)
    if p.is_file():
        return [p]
    if p.is_dir():
        return sorted(x for x in p.rglob("*.tex") if x.is_file())
    raise FileNotFoundError(f"Path not found: {target}")


def audit_path(target: str | Path) -> List[AuditReport]:
    """Audit a `.tex` file or recursively audit all `.tex` files in a directory."""
    return [audit_file(p) for p in iter_tex_files(target)]
