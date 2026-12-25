# latex-si-units-auditor

[![CI](https://github.com/yibai2175-ai/latex-si-units-auditor/actions/workflows/ci.yml/badge.svg)](https://github.com/yibai2175-ai/latex-si-units-auditor/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Pure-Python CLI, library, and composite GitHub Action to **audit and deterministically auto-fix SI units & `siunitx` formatting** in physics and engineering LaTeX manuscripts. Zero runtime dependencies (Python 3.9+ standard library only).

Built by **Yibai Studio** / **ActionBridge Labs** · MIT Licensed.

- **Free Browser Checker:** [yibai2175-ai.github.io/tools/si-units-latex-checker/](https://yibai2175-ai.github.io/tools/si-units-latex-checker/)
- **Free Browser Checker (JP):** [yibai2175-ai.github.io/jp/tools/si-units-latex-checker/](https://yibai2175-ai.github.io/jp/tools/si-units-latex-checker/)
- **Interactive 24-Model Physics Lab (`/lab v6.5`):** [actionbridge-mcp-hf3mflzhvq-de.a.run.app/lab#lab-featured-strip](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/lab#lab-featured-strip) *(with `#lab-featured-strip` & `?model=` permalinks)*
- **Repository:** [github.com/yibai2175-ai/latex-si-units-auditor](https://github.com/yibai2175-ai/latex-si-units-auditor)

---

## Visual Preview & Case Study

![Catching LLM Physics Hallucinations with SymPy Symbolic Residuals and LaTeX Linting](https://yibai2175-ai.github.io/assets/devto/fig_5306172.png)

> **See this verification & visual pipeline in production:** [SymPy-Verified STEM Physics Explainer Reel Case Study](https://yibai2175-ai.github.io/case-studies/stem-physics-explainer-reel/)

---

## The 8 SI-Unit Checks (with Deterministic `--fix`)

Every check contributes equally to the `0–100` hygiene score (`8/8 PASS` = `100/100`). Comments (`%`), `verbatim`, `lstlisting`, `minted`, `\verb|...|`, `\url{...}`, `\href{...}`, `\includegraphics{...}`, and reference keys are safely skipped.

| # | Check Code | What It Detects | Deterministic Auto-Fix |
| :-: | :--- | :--- | :--- |
| 1 | `ITALIC_BARE_UNIT` | Bare units rendered in italics in math mode (e.g. `$9.8 m/s^2$`) | Wraps in upright `\,\mathrm{...}` (`$9.8\,\mathrm{m/s^2}$`) |
| 2 | `MISSING_THIN_SPACE` | Missing `\,` between a number and `\mathrm{...}` unit (`$14.5\mathrm{N}$`) | Inserts `\,` (`$14.5\,\mathrm{N}$`) |
| 3 | `DEPRECATED_INFORMAL_UNIT` | Informal tokens: `sec`, `secs`, `deg`, `amps`, `volts`, `ohms`, `cc`, `micron` | Maps to `s`, `^{\circ}` / `\degree`, `A`, `V`, `\Omega` / `\ohm`, `cm^3` / `\cubic\centi\metre`, `\mu m` / `\micro\metre` |
| 4 | `SI_CASE_ERROR` | Wrong SI prefix/unit case: `Kg`, `Khz`, `Mhz`, `Ghz`, `Ms`, `Kpa`, `Kev`, etc. | Canonical SI casing (`kg`, `kHz`, `MHz`, `GHz`, `ms`, `kPa`, `keV`) |
| 5 | `RAW_MU_UNIT` | ASCII `mu`/`u` micro prefix (`um`, `mu m`, `uA`, `us` in math/siunitx) | `\mu` (math) or `\micro\metre` / `\micro\second` / `\micro\ampere` (`siunitx`) |
| 6 | `MIXED_SIUNITX_MACRO` | Legacy `\SI{}` / `\si{}` mixed with modern `\qty{}` / `\unit{}` in one document | Upgrades legacy macros to `\qty{}` / `\unit{}` |
| 7 | `CHAINED_SLASH_UNIT` | Malformed chained slash units (`m/s/s`, `m/s^2/s`, `J/kg/K`) | Collapses to `m/s^2`, `m/s^3`, `J/(kg\,K)` |
| 8 | `MISSING_SIUNITX_PACKAGE` | `\qty` / `\SI` / `\unit` / `\si` (plus `\num*`, `\qtyproduct`, `\complexqty`, `\ang`) used without `\usepackage{siunitx}` | Inserts `\usepackage{siunitx}` in the preamble |

### Additive `siunitx` v3 & Physics Unit Hygiene Checks

Exported as `ADDITIVE_CHECK_CODES` (`ALL_EXTENDED_CHECK_CODES = ALL_CHECK_CODES + ADDITIVE_CHECK_CODES`), preserving the original 8-check `ALL_CHECK_CODES` contract:

| Check Code | Severity | What It Detects | Behavior / Auto-Fix |
| :--- | :---: | :--- | :--- |
| `DEPRECATED_SIUNITX_V2` | `INFO` | Standalone deprecated v2 macros (`\SI`, `\si`, `\SIrange`, `\SIlist`) with no v3 macros | Non-failing migration advisory to `\qty`, `\unit`, `\qtyrange`, `\qtylist` |
| `INVALID_SIUNITX_SYNTAX` | `ERROR` / `WARN` | Missing/unclosed/empty args, unit inside `\num{...}`, `$` or `\mathrm{}` wrapper in unit arg, nested `siunitx`, adjacent `\num`/`\numrange` + `\unit`/`\si`/`\mathrm` | Unwraps `$`/`\mathrm{}` and combines adjacent `\num`+`\unit` → `\qty` & `\numrange`+`\unit` → `\qtyrange` |
| `NON_ASCII_UNIT` | `WARN` | Raw Unicode `µm`/`μm`, `°C`/`℃`/`°F`/`℉`, `Å`/`Å`, `Ω`/`Ω`, `45°` (skips comments, `verbatim`/`\verb`, names like `Ångström`, math sets `$x \in Ω$`) | Rewrites to pure ASCII LaTeX (`\mu m`, `^{\circ}\mathrm{C}`, `\AA`, `\Omega`, `^{\circ}`, `\degreeCelsius`, `\text{\AA}`, `\ohm`) |
| `MISSING_NUMERIC_UNIT_SPACE` | `WARN` | Numeric values glued to SI units without space (`10kg`, `2.4GHz`, `9.8m/s^2`, `5Kg`, `1.5um`; skips `H2O`, `CO2`, `3D`, `\hspace{5mm}`, `width=5cm`, `p{3cm}`) | Inserts upright `\,\mathrm{...}` (`$10\,\mathrm{kg}$`, `$9.8\,\mathrm{m/s^2}$`) |

---

## Installation

```bash
# Zero-dependency stdlib install
pip install .

# Or run directly from a checkout
python3 -m si_auditor --version
```

---

## CLI Usage

```bash
# Audit the clean fixture (100/100 PASS, exit 0)
python3 -m si_auditor examples/clean_si.tex

# Audit the sloppy fixture (0/100 FAIL, exit 1)
python3 -m si_auditor examples/sloppy_si.tex

# Non-mutating unified diff preview for siunitx / \qty{...}{...} auto-repairs
python3 -m si_auditor examples/sloppy_si.tex --fix-preview

# GitHub PR-comment Markdown audit report (shields.io badge + rule breakdown table)
python3 -m si_auditor examples/clean_si.tex --markdown

# Deterministically auto-fix to a separate file (100/100 PASS, exit 0)
python3 -m si_auditor examples/sloppy_si.tex --fix --fixed-output /tmp/fixed.tex

# Auto-fix in place and write a JSON report artifact
python3 -m si_auditor check paper.tex --fix --format json --output si-units-report.json

# Render Markdown summary across a directory of .tex files
python3 -m si_auditor check manuscript/ --format markdown
```

### Verbatim `--markdown` Output (`python3 -m si_auditor examples/clean_si.tex --markdown`)

````markdown
## SI Units Audit — `examples/clean_si.tex`

![SI Units Audit PASS](https://img.shields.io/badge/SI_Units_Audit-PASS_100%2F100-brightgreen)

- **Verdict:** `PASS`
- **Score:** `100/100`
- **Errors:** `0` | **Warnings:** `0`

| Check | Status | Count | Description |
| :--- | :---: | :---: | :--- |
| `ITALIC_BARE_UNIT` | `PASS` | `0` | Bare SI unit in math mode rendered in italics instead of upright \mathrm{...} or siunitx. |
| `MISSING_THIN_SPACE` | `PASS` | `0` | Missing thin space (\,) between numeric value and \mathrm{...} SI unit. |
| `DEPRECATED_INFORMAL_UNIT` | `PASS` | `0` | Informal or deprecated unit name (sec, secs, deg, amps, volts, ohms, cc, micron). |
| `SI_CASE_ERROR` | `PASS` | `0` | Incorrect SI prefix/unit capitalization (e.g., Kg, Khz, Mhz, Ghz, Ms). |
| `RAW_MU_UNIT` | `PASS` | `0` | ASCII 'mu'/'u' micro prefix instead of \mu (math) or \micro (siunitx). |
| `MIXED_SIUNITX_MACRO` | `PASS` | `0` | Legacy siunitx v2 macro (\SI, \si) mixed with modern v3 macro (\qty, \unit). |
| `CHAINED_SLASH_UNIT` | `PASS` | `0` | Malformed chained slash unit (e.g., m/s/s instead of m/s^2). |
| `MISSING_SIUNITX_PACKAGE` | `PASS` | `0` | siunitx macro used without \usepackage{siunitx} in preamble. |
````

### Verbatim `--fix-preview` Output (`python3 -m si_auditor examples/sloppy_si.tex --fix-preview`)

```diff
--- a/examples/sloppy_si.tex
+++ b/examples/sloppy_si.tex
@@ -1,5 +1,6 @@
 \documentclass[11pt]{article}
 \usepackage{amsmath}
+\usepackage{siunitx}
 
 \title{Sloppy Draft with SI Unit Issues}
 \author{Yibai Studio}
@@ -9,13 +10,13 @@
 \maketitle
 
 \section{Uncalibrated Measurements}
-Free-fall acceleration was recorded as $g = 9.8 m/s^2$, while the cart accelerated at $a = 3.2 m/s/s$.
-Peak tension reached $F = 14.5\mathrm{N}$ for a carriage of mass $m = 2.5 Kg$.
+Free-fall acceleration was recorded as $g = 9.8\,\mathrm{m/s^2}$, while the cart accelerated at $a = 3.2\,\mathrm{m/s^2}$.
+Peak tension reached $F = 14.5\,\mathrm{N}$ for a carriage of mass $m = 2.5\,\mathrm{kg}$.
 
-Pulse duration was $\qty{10}{Ms}$ with a repetition rate of $\SI{50}{Khz}$, carrier frequency $f = 2.4 Ghz$, and reference tone $f_r = 100 Mhz$.
-A rough wait time lasted $5 sec$ (in earlier runs $12 secs$), tilted at $30 deg$.
+Pulse duration was $\qty{10}{ms}$ with a repetition rate of $\qty{50}{kHz}$, carrier frequency $f = 2.4\,\mathrm{GHz}$, and reference tone $f_r = 100\,\mathrm{MHz}$.
+A rough wait time lasted $5\,\mathrm{s}$ (in earlier runs $12\,\mathrm{s}$), tilted at $30^{\circ}$.
 
-Current peaked at $4.2 amps$ under $12 volts$ across a $50 ohms$ shunt inside a $25 cc$ cell.
-The laser wavelength was $1.5 um$ (waist $8 micron$), alongside a probe channel at $\qty{20}{mu m}$.
+Current peaked at $4.2\,\mathrm{A}$ under $12\,\mathrm{V}$ across a $50\,\mathrm{\Omega}$ shunt inside a $25\,\mathrm{cm^3}$ cell.
+The laser wavelength was $1.5\,\mathrm{\mu m}$ (waist $8\,\mathrm{\mu m}$), alongside a probe channel at $\qty{20}{\micro\metre}$.
 
 \end{document}
```

### Exit Codes

- `0` — `PASS` (or `WARN` without `--fail-on-warn`, or `--fix-preview` completed)
- `1` — `FAIL` (or `WARN` with `--fail-on-warn`)
- `2` — Usage error, missing path, or no `.tex` files found

---

## Python Library API

```python
from si_auditor import audit_text, fix_text, preview_fix_diff

draft = r"Measured $a = 9.8 m/s/s$ with $m = 2.5 Kg$ and $f = 2.4 Ghz$."
report = audit_text(draft)
print(report.verdict, report.score)

diff_preview, _ = preview_fix_diff(draft, filename="draft.tex")
print(diff_preview)

fixed, _ = fix_text(draft)
print(fixed)
# Measured $a = 9.8\,\mathrm{m/s^2}$ with $m = 2.5\,\mathrm{kg}$ and $f = 2.4\,\mathrm{GHz}$.
```

---

## GitHub Action Usage

```yaml
name: SI Units Audit

on: [push, pull_request]

jobs:
  si-units:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: yibai2175-ai/latex-si-units-auditor@v1.0.0
        with:
          path: .
          format: markdown
          fix: "false"
          fail-on-warn: "false"
```

Outputs: `status` (`pass` / `warn` / `fail`), `score` (`0`–`100`), `report-json` (artifact path).

---

## Examples

- [`examples/clean_si.tex`](examples/clean_si.tex) — Passes all 8 checks (`100/100 PASS`).
- [`examples/sloppy_si.tex`](examples/sloppy_si.tex) — Triggers all 8 checks (`0/100 FAIL`) and deterministically auto-fixes via `--fix` to `100/100 PASS`.

---

## Running Tests

```bash
python3 -W error::RuntimeWarning -m unittest -v tests/test_si_auditor.py
```

---

## Companion Tools & Research Suites

Take your manuscript from SI-unit hygiene to symbolic proof auditing, arXiv packaging safety, and interactive simulations:

| Resource | Details | Link |
| :--- | :--- | :--- |
| **`physics-latex-referee`** | Companion LaTeX physics referee checker (`main` at `2c7a730`) | [github.com/yibai2175-ai/physics-latex-referee](https://github.com/yibai2175-ai/physics-latex-referee) |
| **`sympy-physics-verifier`** | Companion symbolic residual verifier CLI & tests (`main` at `c08d273`) | [github.com/yibai2175-ai/sympy-physics-verifier](https://github.com/yibai2175-ai/sympy-physics-verifier) |
| **`arxiv-latex-preflight`** | Companion arXiv source/bundle preflight & safety checker (`main` at `70ae8d2`) | [github.com/yibai2175-ai/arxiv-latex-preflight](https://github.com/yibai2175-ai/arxiv-latex-preflight) |
| **SI Units LaTeX Checker (Browser)** | Instant zero-install browser SI-unit & `siunitx` checker (`30/30` EN/JP free browser tools, `60` localized pages, `135` sitemap routes, `60/60` reciprocal `hreflang`) | [Open `/tools/si-units-latex-checker/`](https://yibai2175-ai.github.io/tools/si-units-latex-checker/) |
| **Pack 02 `v3.0`** | AI Physics Referee Cross-Audit & 8 SymPy Verification Suites (`lekie`) | [View Pack 02 `v3.0` (`lekie`)](https://yibai4.gumroad.com/l/lekie) |
| **Pack 04 `v2.0`** | AP/IB/Olympiad Math & Physics Kit — code `CALC14` | [View Pack 04 `v2.0` (`CALC14`)](https://yibai4.gumroad.com/l/evgdqu) |
| **All-Access Bundle `v6.5` (Packs 01–06)** | Complete Yibai Studio / ActionBridge Labs STEM & MCP pack bundle (`BUNDLE45`) | [View All-Access Bundle `v6.5` (`BUNDLE45`)](https://yibai4.gumroad.com/l/hrtmnw) |
| **24-Model Interactive Physics Lab (`/lab v6.5`)** | Live 60fps browser physics simulation sandbox (`#lab-featured-strip` & `?model=` permalinks) | [Open `/lab#lab-featured-strip`](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/lab#lab-featured-strip) |
| **Live MCP Playground (`actionbridge-mcp`)** | Live Cloud Run revision `actionbridge-mcp-00077-zzk` (`ec59d9c`, `608/608`, `53` suites) vs GitHub `main` `624a175` (`632/632`, `55` suites, CI `51841799372`) | [Open `/playground`](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/playground) · [Dogfood preset](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/playground?tool=audit_mcp_token_budget&preset=dogfood) |
| **Glama MCP Connector** | ActionBridge MCP remote connector directory listing | [Glama MCP Connector](https://glama.ai/mcp/connectors/io.github.yibai2175-ai/actionbridge-mcp) |

More open-source tools: [github.com/yibai2175-ai](https://github.com/yibai2175-ai) · Contact: `yibai2175@gmail.com`

---

## Live 24-Model Interactive Physics Lab & STEM Kits

Explore 24 deterministic, browser-native 60fps physics and math simulations (zero install, dark cinema & lecture paper themes, `#lab-featured-strip` & `?model=` permalinks, `1920x1080` PNG & WebM export) alongside our production STEM kits:

| Resource | Link |
| :--- | :--- |
| **Live 24-Model Interactive Physics Lab (`/lab v6.5`)** | [actionbridge-mcp-hf3mflzhvq-de.a.run.app/lab#lab-featured-strip](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/lab#lab-featured-strip) |
| **Live 1080p Showcase (`/showcase`)** | [actionbridge-mcp-hf3mflzhvq-de.a.run.app/showcase](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/showcase) |
| **Live MCP Playground (`actionbridge-mcp-00077-zzk`, `ec59d9c`, `608/608`, `53` suites; `main` `624a175`, `632/632`, `55` suites, CI `51841799372`)** | [Dogfood Audit (`?tool=audit_mcp_token_budget&preset=dogfood`)](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/playground?tool=audit_mcp_token_budget&preset=dogfood) |
| **Glama MCP Connector** | [glama.ai/mcp/connectors/io.github.yibai2175-ai/actionbridge-mcp](https://glama.ai/mcp/connectors/io.github.yibai2175-ai/actionbridge-mcp) |
| **Free Browser Tools (`30/30` EN/JP, `60` localized pages, `135` sitemap routes)** | [EN `/tools/`](https://yibai2175-ai.github.io/tools/) · [JP `/jp/tools/`](https://yibai2175-ai.github.io/jp/tools/) |
| **All-Access Bundle `v6.5` (Packs 01–06, `BUNDLE45`)** | [yibai4.gumroad.com/l/hrtmnw](https://yibai4.gumroad.com/l/hrtmnw) |

---

## License

[MIT License](LICENSE) © 2026 Yibai Studio
