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

ADDITIVE_CHECK_ORDER: Tuple[str, ...] = (
    "DEPRECATED_SIUNITX_V2",
    "INVALID_SIUNITX_SYNTAX",
    "NON_ASCII_UNIT",
    "MISSING_NUMERIC_UNIT_SPACE",
)

ADDITIVE_CHECK_CODES = ADDITIVE_CHECK_ORDER
ALL_EXTENDED_CHECK_CODES: Tuple[str, ...] = CHECK_ORDER + ADDITIVE_CHECK_ORDER

CHECK_DESCRIPTIONS: Dict[str, str] = {
    "ITALIC_BARE_UNIT": "Bare SI unit in math mode rendered in italics instead of upright \\mathrm{...} or siunitx.",
    "MISSING_THIN_SPACE": "Missing thin space (\\,) between numeric value and \\mathrm{...} SI unit.",
    "DEPRECATED_INFORMAL_UNIT": "Informal or deprecated unit name (sec, secs, deg, amps, volts, ohms, cc, micron).",
    "SI_CASE_ERROR": "Incorrect SI prefix/unit capitalization (e.g., Kg, Khz, Mhz, Ghz, Ms).",
    "RAW_MU_UNIT": "ASCII 'mu'/'u' micro prefix instead of \\mu (math) or \\micro (siunitx).",
    "MIXED_SIUNITX_MACRO": "Legacy siunitx v2 macro (\\SI, \\si) mixed with modern v3 macro (\\qty, \\unit).",
    "CHAINED_SLASH_UNIT": "Malformed chained slash unit (e.g., m/s/s instead of m/s^2).",
    "MISSING_SIUNITX_PACKAGE": "siunitx macro used without \\usepackage{siunitx} in preamble.",
    "DEPRECATED_SIUNITX_V2": "Standalone deprecated siunitx v2 macro (\\SI, \\si, \\SIrange, \\SIlist) migration advisory to v3.",
    "INVALID_SIUNITX_SYNTAX": "Invalid or redundant \\qty/\\num/\\unit/\\numrange syntax (missing/empty arg, unit in \\num, wrapper, or \\num+\\unit).",
    "NON_ASCII_UNIT": "Non-ASCII unit symbol (raw micro, degree/Celsius/Fahrenheit, angstrom, ohm) in active LaTeX.",
    "MISSING_NUMERIC_UNIT_SPACE": "Numeric value directly glued to an SI unit without space (e.g., 10kg, 2.4GHz, 9.8m/s^2).",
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

# TeX dimension contexts outside math mode where glued lengths like 5mm / 3cm are valid.
_TEX_DIM_MACROS_1ARG = frozenset(
    {
        "hspace", "vspace", "kern", "hskip", "vskip", "parbox", "makebox", "framebox",
    }
)
_TEX_DIM_MACROS_2ARG = frozenset(
    {
        "setlength", "addtolength", "rule", "raisebox",
    }
)

_SIUNITX_MODERN = frozenset({"qty", "unit", "qtyrange", "qtylist", "qtyproduct", "complexqty"})
_SIUNITX_LEGACY = frozenset({"SI", "si", "SIrange", "SIlist"})
_SIUNITX_ALL = _SIUNITX_MODERN | _SIUNITX_LEGACY
_SIUNITX_NUM_MACROS = frozenset({"num", "numrange", "numlist", "numproduct", "complexnum", "ang"})
_SIUNITX_PACKAGE_MACROS = _SIUNITX_ALL | _SIUNITX_NUM_MACROS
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
    "qtyproduct": (2, 1),
    "complexqty": (2, 1),
}

_NUM_MACRO_ARG_COUNT: Dict[str, int] = {
    "num": 1,
    "numrange": 2,
    "numlist": 1,
    "numproduct": 1,
    "complexnum": 1,
    "ang": 1,
}

_ALL_SIUNITX_ARG_COUNT: Dict[str, int] = {
    **{k: v[0] for k, v in _UNIT_MACRO_ARG_COUNT.items()},
    **_NUM_MACRO_ARG_COUNT,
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

# Non-ASCII Unicode unit characters (escaped to keep source ASCII-clean).
_UNICODE_MICRO_CHARS = "\u00b5\u03bc"  # micro sign, Greek small mu
_UNICODE_OHM_CHARS = "\u2126\u03a9"  # ohm sign, Greek capital Omega
_UNICODE_ANGSTROM_CHARS = "\u212b\u00c5"  # angstrom sign, Latin capital A with ring
_UNICODE_MICRO_SUFFIXES = sorted(list(_MICRO_BASE_UNITS.keys()) + ["\u03a9", "\u2126"], key=len, reverse=True)
_UNICODE_MICRO_SUFFIX_RE = "|".join(re.escape(k) for k in _UNICODE_MICRO_SUFFIXES)
_UNICODE_MICRO_UNIT_RE = re.compile(
    rf"(?<![A-Za-z\\])[{_UNICODE_MICRO_CHARS}][ \t]*(?P<base>{_UNICODE_MICRO_SUFFIX_RE})(?![A-Za-z])"
)
_UNICODE_TEMP_RE = re.compile(
    r"(?:\u2103|\u00b0[ \t]*C|\u2109|\u00b0[ \t]*F)(?![A-Za-z])"
)
_UNICODE_ANGSTROM_RE = re.compile(rf"(?<![A-Za-z])[{_UNICODE_ANGSTROM_CHARS}](?![A-Za-z])")
_UNICODE_OHM_UNIT_RE = re.compile(
    rf"(?<![A-Za-z\\])(?P<prefix>[kKmMnNpPfFTG])?[{_UNICODE_OHM_CHARS}](?![A-Za-z])"
)
_UNICODE_DEGREE_RE = re.compile(r"\u00b0(?![CFcfA-Za-z])")

# Number pattern for units in math/prose.
_NUM_RE_STR = r"(?:(?:\d+\.\d+|\.\d+|\d+)(?:[eE][+-]?\d+)?(?:\s*\\times\s*10\^\{?[+-]?\d+\}?)?|10\^\{?[+-]?\d+\}?)"
_NUM_OPT_PAREN_STR = rf"(?:{_NUM_RE_STR}(?:\(\d+\))?)"

# Non-ASCII unit patterns WITH optional preceding numeric value (for clean math/prose fixes).
_NON_ASCII_TEMP_WITH_NUM_RE = re.compile(
    rf"(?:(?<![A-Za-z0-9_\\])(?P<num>{_NUM_OPT_PAREN_STR})(?P<sep>[ \t~]*))?(?P<sym>\u2103|\u00b0[ \t]*C|\u2109|\u00b0[ \t]*F)(?![A-Za-z])"
)
_NON_ASCII_ANGSTROM_WITH_NUM_RE = re.compile(
    rf"(?:(?<![A-Za-z0-9_\\])(?P<num>{_NUM_OPT_PAREN_STR})(?P<sep>[ \t~]*))?(?<![A-Za-z])(?P<sym>[{_UNICODE_ANGSTROM_CHARS}])(?![A-Za-z])"
)
_NON_ASCII_MICRO_WITH_NUM_RE = re.compile(
    rf"(?:(?<![A-Za-z0-9_\\])(?P<num>{_NUM_OPT_PAREN_STR})(?P<sep>[ \t~]*))?(?<![A-Za-z\\])(?P<sym>[{_UNICODE_MICRO_CHARS}][ \t]*(?P<base>{_UNICODE_MICRO_SUFFIX_RE}))(?![A-Za-z])"
)
_NON_ASCII_OHM_WITH_NUM_RE = re.compile(
    rf"(?:(?<![A-Za-z0-9_\\])(?P<num>{_NUM_OPT_PAREN_STR})(?P<sep>[ \t~]*))?(?<![A-Za-z\\])(?P<sym>(?P<prefix>[kKmMnNpPfFTG])?[{_UNICODE_OHM_CHARS}])(?![A-Za-z])"
)
_NON_ASCII_DEGREE_WITH_NUM_RE = re.compile(
    rf"(?<![A-Za-z0-9_\\])(?P<num>{_NUM_OPT_PAREN_STR})(?P<sep>[ \t~]*)(?P<sym>\u00b0)(?![CFcfA-Za-z])"
)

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

# Glued numeric-unit traps (MISSING_NUMERIC_UNIT_SPACE) without any space.
_GLUED_EXCLUDED_MATH = _SINGLE_LETTER_UNITS | frozenset({"pc", "cd"})
_GLUED_MATH_UNITS = sorted(
    (_KNOWN_UNIT_ATOMS - _GLUED_EXCLUDED_MATH)
    | set(SI_CASE_FIXES.keys())
    | set(INFORMAL_UNIT_FIXES.keys())
    | {f"u{k}" for k in _MICRO_BASE_UNITS if not k.startswith("\\") and k not in {"s", "l"}}
    | {f"mu{k}" for k in _MICRO_BASE_UNITS if not k.startswith("\\")},
    key=len,
    reverse=True,
)
_GLUED_MATH_ALT = "|".join(re.escape(u) for u in _GLUED_MATH_UNITS)
_GLUED_UNIT_MATH_RE = re.compile(
    rf"(?<![A-Za-z0-9_\\#])(?P<num>{_NUM_OPT_PAREN_STR})(?P<unit>(?:{_GLUED_MATH_ALT})(?:/(?:{_ATOM_ALT})(?:\^\{{\s*[+-]?\d+\s*\}}|\^[+-]?\d+)?)*|(?:{_ATOM_ALT})(?:/(?:{_ATOM_ALT})(?:\^\{{\s*[+-]?\d+\s*\}}|\^[+-]?\d+)?)+)(?![A-Za-z0-9_])"
)

_GLUED_PROSE_EXCLUDE = _SINGLE_LETTER_UNITS | frozenset(
    {
        "pc", "cd", "cm", "mm", "in", "pt", "bp", "dd", "cc", "em", "ex", "sp", "px",
        "min", "bar", "atm", "bit", "byte", "yr", "au", "ly", "mol", "sr", "rad",
        "kat", "lm", "lx", "Gy", "Sv", "Bq", "Wb", "dB", "rpm", "deg", "sec", "secs",
    }
)
_GLUED_PROSE_UNITS = sorted(
    (_KNOWN_UNIT_ATOMS - _GLUED_PROSE_EXCLUDE)
    | (set(SI_CASE_FIXES.keys()) - {"Cm"})
    | {"amps", "volts", "ohms", "micron", "microns"}
    | {f"u{k}" for k in _PROSE_MU_SUFFIXES if not k.startswith("\\")}
    | {f"mu{k}" for k in _RAW_MU_SUFFIXES if not k.startswith("\\")},
    key=len,
    reverse=True,
)
_GLUED_PROSE_ALT = "|".join(re.escape(u) for u in _GLUED_PROSE_UNITS)
_GLUED_UNIT_PROSE_RE = re.compile(
    rf"(?<![A-Za-z0-9_\\#])(?P<num>{_NUM_OPT_PAREN_STR})(?P<unit>{_GLUED_PROSE_ALT})(?![A-Za-z0-9_])"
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

# Unit payload detection inside \num{...} (INVALID_SIUNITX_SYNTAX).
_NUM_ARG_UNIT_ATOMS = sorted(
    (_KNOWN_UNIT_ATOMS - frozenset({"d", "h"}))
    | set(SI_CASE_FIXES.keys())
    | set(INFORMAL_UNIT_FIXES.keys())
    | {f"u{k}" for k in _MICRO_BASE_UNITS if not k.startswith("\\")}
    | {f"mu{k}" for k in _MICRO_BASE_UNITS if not k.startswith("\\")},
    key=len,
    reverse=True,
)
_NUM_ARG_UNICODE_ALT = (
    rf"(?:[{_UNICODE_MICRO_CHARS}][ \t]*(?:{_UNICODE_MICRO_SUFFIX_RE})"
    rf"|\u00b0[ \t]*[CF]?"
    rf"|[{_UNICODE_ANGSTROM_CHARS}{_UNICODE_OHM_CHARS}\u2103\u2109])"
)
_NUM_ARG_UNIT_SPACE_RE = re.compile(
    rf"(?:[ \t~]+|\\,|\\thinspace)(?:{'|'.join(re.escape(a) for a in _NUM_ARG_UNIT_ATOMS)}|{_NUM_ARG_UNICODE_ALT})(?![A-Za-z0-9_])"
)
_NUM_ARG_UNIT_GLUED_RE = re.compile(
    rf"(?<=\d)(?:{_GLUED_MATH_ALT}|{_NUM_ARG_UNICODE_ALT})(?![A-Za-z0-9_])"
)
_NUM_ARG_MACRO_UNIT_RE = re.compile(r"\\(?:mathrm|unit|si|qty|SI|micro|ohm|degree|degreeCelsius)\b")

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


def _fix_unit_payload(
    expr: str,
    siunitx: bool,
    inside_mathrm: bool = False,
) -> Tuple[str, List[Tuple[str, int, str]]]:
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

    # 2) NON_ASCII_UNIT inside unit payload (handle micro+ohm before bare ohm, temp before bare degree)
    def repl_umicro(m: re.Match[str]) -> str:
        base = m.group("base")
        if base in ("\u03a9", "\u2126"):
            math_suf, si_unit = (r"\Omega", r"\ohm")
        else:
            math_suf, si_unit = _MICRO_BASE_UNITS[base]
        fixed = rf"\micro{si_unit}" if siunitx else rf"\mu {math_suf}"
        issues.append(("NON_ASCII_UNIT", m.start(), f"Non-ASCII micro unit '{m.group(0)}' -> '{fixed}'."))
        return fixed

    out = _UNICODE_MICRO_UNIT_RE.sub(repl_umicro, out)

    def repl_utemp(m: re.Match[str]) -> str:
        tok = m.group(0)
        is_c = tok == "\u2103" or tok.endswith("C")
        if siunitx:
            fixed = r"\degreeCelsius" if is_c else r"^{\circ}\mathrm{F}"
        elif inside_mathrm:
            fixed = r"^{\circ}C" if is_c else r"^{\circ}F"
        else:
            fixed = r"^{\circ}\mathrm{C}" if is_c else r"^{\circ}\mathrm{F}"
        issues.append(("NON_ASCII_UNIT", m.start(), f"Non-ASCII temperature unit '{tok}' -> '{fixed}'."))
        return fixed

    out = _UNICODE_TEMP_RE.sub(repl_utemp, out)

    def repl_uangstrom(m: re.Match[str]) -> str:
        tok = m.group(0)
        if siunitx:
            fixed = r"\text{\AA}"
        elif inside_mathrm:
            fixed = r"\AA"
        else:
            fixed = r"\mathrm{\AA}"
        issues.append(("NON_ASCII_UNIT", m.start(), f"Non-ASCII angstrom symbol '{tok}' -> '{fixed}'."))
        return fixed

    out = _UNICODE_ANGSTROM_RE.sub(repl_uangstrom, out)

    def repl_uohm(m: re.Match[str]) -> str:
        tok = m.group(0)
        prefix = m.group("prefix") or ""
        if siunitx:
            fixed = rf"{prefix}\ohm"
        else:
            fixed = rf"{prefix}\Omega"
        issues.append(("NON_ASCII_UNIT", m.start(), f"Non-ASCII ohm symbol '{tok}' -> '{fixed}'."))
        return fixed

    out = _UNICODE_OHM_UNIT_RE.sub(repl_uohm, out)

    def repl_udeg(m: re.Match[str]) -> str:
        tok = m.group(0)
        fixed = r"\degree" if siunitx else r"^{\circ}"
        issues.append(("NON_ASCII_UNIT", m.start(), f"Non-ASCII degree symbol '{tok}' -> '{fixed}'."))
        return fixed

    out = _UNICODE_DEGREE_RE.sub(repl_udeg, out)

    # 3) SI_CASE_ERROR
    def repl_case(m: re.Match[str]) -> str:
        tok = m.group(1)
        fixed = SI_CASE_FIXES[tok]
        issues.append(("SI_CASE_ERROR", m.start(), f"Incorrect SI capitalization '{tok}' -> '{fixed}'."))
        return fixed

    out = _SI_CASE_PATTERN.sub(repl_case, out)

    # 4) DEPRECATED_INFORMAL_UNIT
    def repl_informal(m: re.Match[str]) -> str:
        tok = m.group(1)
        math_rep, si_rep = INFORMAL_UNIT_FIXES[tok]
        fixed = si_rep if siunitx else math_rep
        issues.append(("DEPRECATED_INFORMAL_UNIT", m.start(), f"Informal unit '{tok}' -> '{fixed}'."))
        return fixed

    out = _INFORMAL_PATTERN.sub(repl_informal, out)

    # 5) RAW_MU_UNIT
    def repl_mu(m: re.Match[str]) -> str:
        base = m.group("base")
        math_suf, si_unit = _MICRO_BASE_UNITS[base]
        fixed = rf"\micro{si_unit}" if siunitx else rf"\mu {math_suf}"
        issues.append(("RAW_MU_UNIT", m.start(), f"Raw micro prefix '{m.group(0)}' -> '{fixed}'."))
        return fixed

    out = _RAW_MU_PATTERN.sub(repl_mu, out)
    return out, issues


def _find_tex_dim_spans(masked: str) -> List[Tuple[int, int]]:
    """Return spans containing TeX dimension commands/keys where 5mm/3cm are valid lengths."""
    spans: List[Tuple[int, int]] = []
    n = len(masked)

    for macro_set, argc in ((_TEX_DIM_MACROS_1ARG, 1), (_TEX_DIM_MACROS_2ARG, 2)):
        pat = re.compile(r"\\(" + "|".join(sorted(macro_set, key=len, reverse=True)) + r")\*?(?![A-Za-z])")
        for m in pat.finditer(masked):
            pos = m.end()
            while pos < n and masked[pos] in " \t":
                pos += 1
            if pos < n and masked[pos] == "[":
                b_end = _find_matching_bracket(masked, pos)
                if b_end != -1:
                    pos = b_end + 1
            for _ in range(argc):
                while pos < n and masked[pos] in " \t":
                    pos += 1
                if pos < n and masked[pos] == "{":
                    c_end = _find_matching_brace(masked, pos)
                    if c_end != -1:
                        pos = c_end + 1
                        continue
                break
            spans.append((m.start(), pos))

    # Key=value dimension options (e.g. width=5cm, height=3mm, margin=2cm).
    kv_pat = re.compile(
        r"\b(?:width|height|depth|margin|left|right|top|bottom|inner|outer|headheight|footskip|columnsep|tabcolsep|arraystretch|baselineskip|textwidth|linewidth|xshift|yshift|node distance)\s*=\s*[-+]?(?:\d+\.\d+|\.\d+|\d+)(?:cm|mm|in|pt|pc|bp|dd|cc|em|ex|sp)\b"
    )
    for m in kv_pat.finditer(masked):
        spans.append((m.start(), m.end()))

    # Tabular column specs like p{3cm}, m{2.5cm}, b{4cm}.
    col_pat = re.compile(r"(?<![A-Za-z\\])[pmb]\{\s*\d+(?:\.\d+)?(?:cm|mm|in|pt|pc|bp|em|ex)\s*\}")
    for m in col_pat.finditer(masked):
        spans.append((m.start(), m.end()))

    return spans


def _is_macro_definition_target(masked: str, start: int) -> bool:
    """True when a macro name at `start` is being defined via \\newcommand{\\foo} etc."""
    prefix = masked[max(0, start - 32) : start]
    return bool(re.search(r"\\(?:re|provide)?newcommand\*?\s*\{\s*$", prefix))


def _num_arg_contains_unit(raw_num: str) -> bool:
    """Return True if a \\num{...} argument appears to contain a physical unit."""
    cleaned = raw_num.strip()
    if not cleaned:
        return False
    if _NUM_ARG_MACRO_UNIT_RE.search(cleaned):
        return True
    if _NUM_ARG_UNIT_SPACE_RE.search(cleaned):
        return True
    if _NUM_ARG_UNIT_GLUED_RE.search(cleaned):
        return True
    return False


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
        elif f.severity == "WARN":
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

    score_count = len(CHECK_ORDER)
    for code in ADDITIVE_CHECK_ORDER:
        if counts.get(code, 0) == 0:
            continue
        sevs = sev_by_code[code]
        if "ERROR" in sevs:
            status = "FAIL"
            score_sum += 0
            score_count += 1
        elif "WARN" in sevs:
            status = "WARN"
            score_sum += 70
            score_count += 1
        else:
            status = "INFO"
        checks.append(
            CheckSummary(
                code=code,
                status=status,
                count=counts[code],
                description=CHECK_DESCRIPTIONS[code],
            )
        )

    score = int(round(score_sum / score_count))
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
    """Run all 8 core checks plus additive siunitx v3 / physics unit hygiene checks."""
    comments_masked = _mask_comments_only(text)
    masked = _mask_non_code(text)
    findings: List[Finding] = []
    edits: List[Tuple[int, int, str]] = []
    handled_spans: List[Tuple[int, int]] = []
    syntax_edit_spans: List[Tuple[int, int]] = []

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

    # Extract siunitx unit and numeric macro calls.
    siunitx_arg_counts = {k: v[0] for k, v in _UNIT_MACRO_ARG_COUNT.items()}
    si_calls = _extract_macro_calls(masked, _SIUNITX_ALL, siunitx_arg_counts)
    si_spans = [(c.start, c.end) for c in si_calls]
    num_calls = _extract_macro_calls(masked, _SIUNITX_NUM_MACROS, _NUM_MACRO_ARG_COUNT)
    num_spans = [(c.start, c.end) for c in num_calls]
    all_si_pkg_calls = sorted(si_calls + num_calls, key=lambda c: c.start)

    # Check 8: MISSING_SIUNITX_PACKAGE
    has_siunitx_pkg = bool(_PACKAGE_SIUNITX_RE.search(comments_masked))
    if all_si_pkg_calls and not has_siunitx_pkg:
        first_call = all_si_pkg_calls[0]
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

    # Check 6: MIXED_SIUNITX_MACRO (and standalone DEPRECATED_SIUNITX_V2 INFO advisory)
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
    elif legacy_calls:
        for lc in legacy_calls:
            modern_name = _LEGACY_TO_MODERN[lc.name]
            add_finding(
                "DEPRECATED_SIUNITX_V2",
                lc.start,
                f"Deprecated siunitx v2 macro '\\{lc.name}'; consider migrating to v3 '\\{modern_name}'.",
                f"\\{modern_name}",
                severity="INFO",
            )

    # Additive Check: INVALID_SIUNITX_SYNTAX (missing mandatory args)
    valid_call_starts = {c.start for c in all_si_pkg_calls}
    all_si_names = sorted(_ALL_SIUNITX_ARG_COUNT.keys(), key=len, reverse=True)
    incomplete_pat = re.compile(r"\\(" + "|".join(re.escape(x) for x in all_si_names) + r")(?![A-Za-z])")
    n_len = len(masked)
    for m in incomplete_pat.finditer(masked):
        if m.start() in valid_call_starts:
            continue
        if _is_inside_spans(m.start(), m.end(), si_spans) or _is_inside_spans(m.start(), m.end(), num_spans):
            continue
        if _is_macro_definition_target(masked, m.start()):
            continue
        name = m.group(1)
        expected = _ALL_SIUNITX_ARG_COUNT[name]
        pos = m.end()
        while pos < n_len and masked[pos] in " \t":
            pos += 1
        if pos < n_len and masked[pos] == "[":
            b_end = _find_matching_bracket(masked, pos)
            if b_end == -1:
                add_finding(
                    "INVALID_SIUNITX_SYNTAX",
                    m.start(),
                    f"Unclosed optional argument '[' in '\\{name}'.",
                    f"\\{name}[...]",
                )
                continue
            pos = b_end + 1
        found_args: List[str] = []
        unclosed = False
        while len(found_args) < expected:
            while pos < n_len and masked[pos] in " \t":
                pos += 1
            if pos >= n_len or masked[pos] != "{":
                break
            c_end = _find_matching_brace(masked, pos)
            if c_end == -1:
                unclosed = True
                break
            found_args.append(text[pos + 1 : c_end])
            pos = c_end + 1
        if unclosed:
            add_finding(
                "INVALID_SIUNITX_SYNTAX",
                m.start(),
                f"Unclosed '{{' argument in '\\{name}'.",
                f"\\{name}{{...}}",
            )
            syntax_edit_spans.append((m.start(), pos))
        elif len(found_args) < expected:
            suggestion = f"\\{name}" + "".join("{...}" for _ in range(expected))
            if name in ("qty", "SI") and len(found_args) == 1:
                parts = re.match(r"^\s*(" + _NUM_OPT_PAREN_STR + r")\s+(.+?)\s*$", found_args[0])
                if parts:
                    target_macro = "qty" if name == "qty" else "SI"
                    suggestion = f"\\{target_macro}{{{parts.group(1)}}}{{{parts.group(2)}}}"
            add_finding(
                "INVALID_SIUNITX_SYNTAX",
                m.start(),
                f"Macro '\\{name}' requires {expected} mandatory argument(s), found {len(found_args)}.",
                suggestion,
            )
            syntax_edit_spans.append((m.start(), pos))

    # Additive Check: INVALID_SIUNITX_SYNTAX (empty args & unit inside \num & nested/delimited unit args)
    for call in all_si_pkg_calls:
        for idx, (a_start, a_end) in enumerate(call.args):
            if text[a_start:a_end].strip() == "":
                add_finding(
                    "INVALID_SIUNITX_SYNTAX",
                    a_start,
                    f"Empty mandatory argument #{idx + 1} in '\\{call.name}'.",
                    f"\\{call.name}{{...}}",
                )
                syntax_edit_spans.append((call.start, call.end))

    for call in num_calls:
        if call.name == "num" and call.args:
            a_start, a_end = call.args[0]
            raw_num = text[a_start:a_end]
            if _num_arg_contains_unit(raw_num):
                add_finding(
                    "INVALID_SIUNITX_SYNTAX",
                    call.start,
                    f"Unit expression found inside '\\num{{{raw_num}}}'; use '\\qty{{value}}{{unit}}' instead.",
                    r"\qty{value}{unit}",
                )
                syntax_edit_spans.append((call.start, call.end))

    # Additive Check: INVALID_SIUNITX_SYNTAX (adjacent \num/\numrange + \unit/\si/\mathrm)
    for call in num_calls:
        if call.name not in ("num", "numrange"):
            continue
        pos = call.end
        while pos < n_len and masked[pos] in " \t~":
            pos += 1
        if masked.startswith(r"\,", pos):
            pos += 2
            while pos < n_len and masked[pos] in " \t~":
                pos += 1
        adj_m = re.match(r"\\(unit|si|mathrm)(?![A-Za-z])", masked[pos:])
        if not adj_m:
            continue
        adj_name = adj_m.group(1)
        brace_pos = pos + adj_m.end()
        while brace_pos < n_len and masked[brace_pos] in " \t":
            brace_pos += 1
        if brace_pos >= n_len or masked[brace_pos] != "{":
            continue
        c_end = _find_matching_brace(masked, brace_pos)
        if c_end == -1:
            continue
        adj_unit = text[brace_pos + 1 : c_end]
        if adj_name == "mathrm" and not _looks_like_unit_expr(adj_unit):
            continue
        if call.name == "num":
            val_txt = text[call.args[0][0] : call.args[0][1]]
            fixed_adj, _ = _fix_unit_payload(adj_unit, siunitx=True)
            sug = f"\\qty{{{val_txt}}}{{{fixed_adj}}}"
            add_finding(
                "INVALID_SIUNITX_SYNTAX",
                call.start,
                f"Adjacent '\\num' + '\\{adj_name}' should be combined into '\\qty'.",
                sug,
                severity="WARN",
            )
            edits.append((call.start, c_end + 1, sug))
            syntax_edit_spans.append((call.start, c_end + 1))
        else:
            v1 = text[call.args[0][0] : call.args[0][1]]
            v2 = text[call.args[1][0] : call.args[1][1]]
            fixed_adj, _ = _fix_unit_payload(adj_unit, siunitx=True)
            sug = f"\\qtyrange{{{v1}}}{{{v2}}}{{{fixed_adj}}}"
            add_finding(
                "INVALID_SIUNITX_SYNTAX",
                call.start,
                f"Adjacent '\\numrange' + '\\{adj_name}' should be combined into '\\qtyrange'.",
                sug,
                severity="WARN",
            )
            edits.append((call.start, c_end + 1, sug))
            syntax_edit_spans.append((call.start, c_end + 1))

    # Check unit payloads inside siunitx macros (plus INVALID_SIUNITX_SYNTAX inside unit arg).
    for call in si_calls:
        unit_idx = _UNIT_MACRO_ARG_COUNT[call.name][1]
        u_start, u_end = call.args[unit_idx]
        raw_unit = text[u_start:u_end]
        stripped_unit = raw_unit.strip()
        if not stripped_unit:
            continue
        # Detect '$' math delimiters inside siunitx unit arg.
        if re.search(r"(?<!\\)\$", raw_unit):
            unwrapped = re.sub(r"(?<!\\)\$", "", raw_unit).strip()
            add_finding(
                "INVALID_SIUNITX_SYNTAX",
                u_start,
                f"Math delimiter '$' inside '\\{call.name}' unit argument '{raw_unit}'.",
                unwrapped,
            )
            edits.append((u_start, u_end, unwrapped))
            syntax_edit_spans.append((u_start, u_end))
            continue
        # Detect nested siunitx macro inside unit arg.
        if re.search(r"\\(?:qty|SI|qtyrange|SIrange|qtylist|SIlist|unit|si|num)\b", raw_unit):
            add_finding(
                "INVALID_SIUNITX_SYNTAX",
                u_start,
                f"Nested siunitx macro inside '\\{call.name}' unit argument '{raw_unit}'.",
            )
            syntax_edit_spans.append((u_start, u_end))
            continue
        # Detect \mathrm{...} / \text{...} wrapper inside siunitx unit arg.
        wrap_m = re.match(r"^\s*\\(?:mathrm|text|textup|textrm)\{([^{}]*)\}\s*$", raw_unit)
        if wrap_m and wrap_m.group(1).strip() != r"\AA":
            inner = wrap_m.group(1)
            fixed_inner, _ = _fix_unit_payload(inner, siunitx=True)
            add_finding(
                "INVALID_SIUNITX_SYNTAX",
                u_start,
                f"Redundant '\\mathrm'/'\\text' wrapper inside '\\{call.name}' unit argument.",
                fixed_inner,
            )
            edits.append((u_start, u_end, fixed_inner))
            syntax_edit_spans.append((u_start, u_end))
            continue

        fixed_unit, sub_issues = _fix_unit_payload(raw_unit, siunitx=True)
        for code, rel, msg in sub_issues:
            sev = "WARN" if code == "NON_ASCII_UNIT" else "ERROR"
            add_finding(code, u_start + rel, msg, fixed_unit, severity=sev)
        if fixed_unit != raw_unit:
            edits.append((u_start, u_end, fixed_unit))

    # Extract \mathrm{...} and \text{...} calls outside siunitx macros.
    mathrm_calls = [
        c
        for c in _extract_macro_calls(masked, ("mathrm", "text", "textup", "textrm"), {"mathrm": 1, "text": 1, "textup": 1, "textrm": 1})
        if not _overlaps_spans(c.start, c.end, si_spans) and not _overlaps_spans(c.start, c.end, syntax_edit_spans)
    ]
    mathrm_spans = [(c.start, c.end) for c in mathrm_calls]

    # Check payloads inside \mathrm{...} / \text{...} when they look like units (or contain non-ASCII unit symbols).
    for call in mathrm_calls:
        u_start, u_end = call.args[0]
        raw_unit = text[u_start:u_end]
        has_unicode_unit = bool(
            _UNICODE_MICRO_UNIT_RE.search(raw_unit)
            or _UNICODE_TEMP_RE.search(raw_unit)
            or _UNICODE_ANGSTROM_RE.search(raw_unit)
            or _UNICODE_OHM_UNIT_RE.search(raw_unit)
            or _UNICODE_DEGREE_RE.search(raw_unit)
        )
        if not has_unicode_unit and not _looks_like_unit_expr(raw_unit):
            continue
        fixed_unit, sub_issues = _fix_unit_payload(raw_unit, siunitx=False, inside_mathrm=True)
        for code, rel, msg in sub_issues:
            sev = "WARN" if code == "NON_ASCII_UNIT" else "ERROR"
            add_finding(
                code,
                u_start + rel,
                msg,
                r"^{\circ}" if fixed_unit == r"^{\circ}" else rf"\mathrm{{{fixed_unit}}}",
                severity=sev,
            )
        if fixed_unit != raw_unit:
            if fixed_unit == r"^{\circ}":
                edits.append((call.start, call.end, r"^{\circ}"))
            else:
                edits.append((u_start, u_end, fixed_unit))

    # Locate math spans and body start.
    math_spans = _find_math_spans(masked)
    math_outer_spans = [(s, e) for s, e, _, _ in math_spans]
    body_start = 0
    bd_m = _BEGIN_DOC_RE.search(masked)
    if bd_m:
        body_start = bd_m.end()

    # Additive Check: NON_ASCII_UNIT in math spans and prose body (outside siunitx / \mathrm / comments / verbatim).
    non_ascii_spans: List[Tuple[int, int]] = []

    def _scan_non_ascii_segment(seg_start: int, seg_end: int, in_math: bool) -> None:
        seg = masked[seg_start:seg_end]
        local_blocked = si_spans + num_spans + mathrm_spans + syntax_edit_spans + non_ascii_spans

        def emit_unicode(m_obj: re.Match[str], msg: str, repl: str) -> None:
            s_abs = seg_start + m_obj.start()
            e_abs = seg_start + m_obj.end()
            if _overlaps_spans(s_abs, e_abs, local_blocked) or _overlaps_spans(s_abs, e_abs, non_ascii_spans):
                return
            add_finding("NON_ASCII_UNIT", s_abs, msg, repl, severity="WARN")
            edits.append((s_abs, e_abs, repl))
            non_ascii_spans.append((s_abs, e_abs))

        # 1) Micro + unit (e.g. 1.5 µm, μΩ)
        for m in _NON_ASCII_MICRO_WITH_NUM_RE.finditer(seg):
            base = m.group("base")
            math_suf, _ = _MICRO_BASE_UNITS[base] if base in _MICRO_BASE_UNITS else (r"\Omega", r"\ohm")
            num_s = m.group("num")
            if num_s:
                core = rf"{num_s}\,\mathrm{{\mu {math_suf}}}"
                repl = core if in_math else f"${core}$"
            else:
                repl = rf"\mathrm{{\mu {math_suf}}}" if in_math else rf"$\mathrm{{\mu {math_suf}}}$"
            emit_unicode(m, f"Non-ASCII micro unit '{m.group(0)}' should use ASCII LaTeX '\\mu'.", repl)

        # 2) Temperature (°C, ℃, °F, ℉)
        for m in _NON_ASCII_TEMP_WITH_NUM_RE.finditer(seg):
            sym = m.group("sym")
            is_c = sym == "\u2103" or sym.endswith("C")
            unit_tex = r"^{\circ}\mathrm{C}" if is_c else r"^{\circ}\mathrm{F}"
            num_s = m.group("num")
            if num_s:
                core = rf"{num_s}\,{unit_tex}"
                repl = core if in_math else f"${core}$"
            else:
                repl = unit_tex if in_math else f"${unit_tex}$"
            emit_unicode(m, f"Non-ASCII temperature unit '{m.group(0)}' should use ASCII LaTeX '{unit_tex}'.", repl)

        # 3) Angstrom (Å, Å)
        for m in _NON_ASCII_ANGSTROM_WITH_NUM_RE.finditer(seg):
            num_s = m.group("num")
            if num_s:
                core = rf"{num_s}\,\mathrm{{\AA}}"
                repl = core if in_math else f"${core}$"
            else:
                repl = r"\mathrm{\AA}" if in_math else r"$\mathrm{\AA}$"
            emit_unicode(m, f"Non-ASCII angstrom symbol '{m.group(0)}' should use ASCII LaTeX '\\AA'.", repl)

        # 4) Ohm (Ω, Ω) — require number, SI prefix, or dedicated Ohm sign U+2126 to avoid math sets like x \in Ω.
        for m in _NON_ASCII_OHM_WITH_NUM_RE.finditer(seg):
            num_s = m.group("num")
            prefix = m.group("prefix") or ""
            sym = m.group("sym")
            if not num_s and not prefix and "\u2126" not in sym:
                continue
            if num_s:
                core = rf"{num_s}\,\mathrm{{{prefix}\Omega}}"
                repl = core if in_math else f"${core}$"
            else:
                repl = rf"\mathrm{{{prefix}\Omega}}" if in_math else rf"$\mathrm{{{prefix}\Omega}}$"
            emit_unicode(m, f"Non-ASCII ohm symbol '{m.group(0)}' should use ASCII LaTeX '\\Omega'.", repl)

        # 5) Bare degree after number (45°)
        for m in _NON_ASCII_DEGREE_WITH_NUM_RE.finditer(seg):
            num_s = m.group("num")
            core = rf"{num_s}^{{\circ}}"
            repl = core if in_math else f"${core}$"
            emit_unicode(m, f"Non-ASCII degree symbol '{m.group(0)}' should use ASCII LaTeX '^{{\\circ}}'.", repl)

    for _, _, m_start, m_end in math_spans:
        _scan_non_ascii_segment(m_start, m_end, in_math=True)

    # Scan prose segments outside math spans.
    cursor = body_start
    for o_s, o_e in sorted(math_outer_spans):
        if o_e <= body_start:
            continue
        if o_s > cursor:
            _scan_non_ascii_segment(cursor, o_s, in_math=False)
        cursor = max(cursor, o_e)
    if cursor < len(masked):
        _scan_non_ascii_segment(cursor, len(masked), in_math=False)

    handled_spans.extend(non_ascii_spans)

    # Check math spans for MISSING_THIN_SPACE and ITALIC_BARE_UNIT (plus embedded issues).
    for _, _, m_start, m_end in math_spans:
        seg = masked[m_start:m_end]

        # Check 2: MISSING_THIN_SPACE before \mathrm{...}
        for m in _NUM_BEFORE_MATHRM_RE.finditer(seg):
            abs_pos = m_start + m.start("macro")
            if _overlaps_spans(m_start + m.start(), m_start + m.end(), handled_spans + syntax_edit_spans):
                continue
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
            handled_spans.append((m_start + m.start(), brace_close + 1))

        # Check 1: ITALIC_BARE_UNIT (and normalize inline informal/case/mu/chained errors)
        for m in _BARE_UNIT_IN_MATH_RE.finditer(seg):
            u_start = m_start + m.start("unit")
            u_end = m_start + m.end("unit")
            if (
                _overlaps_spans(u_start, u_end, mathrm_spans)
                or _overlaps_spans(u_start, u_end, si_spans)
                or _overlaps_spans(u_start, u_end, handled_spans)
                or _overlaps_spans(u_start, u_end, syntax_edit_spans)
            ):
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

            sep_start = m_start + m.start("sep")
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
            handled_spans.append((m_start + m.start(), u_end))

        # Additive Check: MISSING_NUMERIC_UNIT_SPACE inside math mode (e.g. $10kg$, $2.4GHz$, $9.8m/s^2$)
        for m in _GLUED_UNIT_MATH_RE.finditer(seg):
            g_start = m_start + m.start()
            g_end = m_start + m.end()
            if (
                _overlaps_spans(g_start, g_end, mathrm_spans)
                or _overlaps_spans(g_start, g_end, si_spans)
                or _overlaps_spans(g_start, g_end, num_spans)
                or _overlaps_spans(g_start, g_end, handled_spans)
                or _overlaps_spans(g_start, g_end, syntax_edit_spans)
            ):
                continue
            raw_unit = text[m_start + m.start("unit") : m_start + m.end("unit")]
            if not _looks_like_unit_expr(raw_unit):
                continue
            num_str = m.group("num")
            fixed_unit, sub_issues = _fix_unit_payload(raw_unit, siunitx=False)
            for code, rel, msg in sub_issues:
                sev = "WARN" if code == "NON_ASCII_UNIT" else "ERROR"
                add_finding(
                    code,
                    m_start + m.start("unit") + rel,
                    msg,
                    r"^{\circ}" if fixed_unit == r"^{\circ}" else rf"\mathrm{{{fixed_unit}}}",
                    severity=sev,
                )
            if fixed_unit == r"^{\circ}":
                repl = rf"{num_str}^{{\circ}}"
            else:
                repl = rf"{num_str}\,\mathrm{{{fixed_unit}}}"
            add_finding(
                "MISSING_NUMERIC_UNIT_SPACE",
                g_start,
                f"Missing space between numeric value '{num_str}' and unit '{raw_unit}'.",
                repl,
                severity="WARN",
            )
            edits.append((g_start, g_end, repl))
            handled_spans.append((g_start, g_end))

    # Additive Check: MISSING_NUMERIC_UNIT_SPACE in prose body (skipping TeX dimension lengths).
    tex_dim_spans = _find_tex_dim_spans(masked)
    for m in _GLUED_UNIT_PROSE_RE.finditer(masked, body_start):
        pos_start = m.start()
        pos_end = m.end()
        if (
            _overlaps_spans(pos_start, pos_end, si_spans)
            or _overlaps_spans(pos_start, pos_end, num_spans)
            or _overlaps_spans(pos_start, pos_end, mathrm_spans)
            or _overlaps_spans(pos_start, pos_end, math_outer_spans)
            or _overlaps_spans(pos_start, pos_end, tex_dim_spans)
            or _overlaps_spans(pos_start, pos_end, handled_spans)
            or _overlaps_spans(pos_start, pos_end, syntax_edit_spans)
        ):
            continue
        raw_unit = text[m.start("unit") : m.end("unit")]
        if not _looks_like_unit_expr(raw_unit):
            continue
        num_str = m.group("num")
        fixed_unit, sub_issues = _fix_unit_payload(raw_unit, siunitx=False)
        for code, rel, msg in sub_issues:
            sev = "WARN" if code == "NON_ASCII_UNIT" else "ERROR"
            add_finding(code, m.start("unit") + rel, msg, f"${num_str}\\,\\mathrm{{{fixed_unit}}}$", severity=sev)
        repl = f"${num_str}\\,\\mathrm{{{fixed_unit}}}$"
        add_finding(
            "MISSING_NUMERIC_UNIT_SPACE",
            pos_start,
            f"Missing space between numeric value '{num_str}' and unit '{raw_unit}'.",
            repl,
            severity="WARN",
        )
        edits.append((pos_start, pos_end, repl))
        handled_spans.append((pos_start, pos_end))

    # Check prose text (outside math, siunitx, and \mathrm) for obvious sloppy units.
    for m in _PROSE_SLOPPY_RE.finditer(masked, body_start):
        pos_start = m.start()
        pos_end = m.end()
        if (
            _overlaps_spans(pos_start, pos_end, si_spans)
            or _overlaps_spans(pos_start, pos_end, num_spans)
            or _overlaps_spans(pos_start, pos_end, mathrm_spans)
            or _overlaps_spans(pos_start, pos_end, math_outer_spans)
            or _overlaps_spans(pos_start, pos_end, handled_spans)
            or _overlaps_spans(pos_start, pos_end, syntax_edit_spans)
        ):
            continue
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
