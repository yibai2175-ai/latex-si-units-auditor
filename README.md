# latex-si-units-auditor

[![CI](https://github.com/yibai2175-ai/latex-si-units-auditor/actions/workflows/ci.yml/badge.svg)](https://github.com/yibai2175-ai/latex-si-units-auditor/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Pure-Python CLI, library, and composite GitHub Action to **audit and deterministically auto-fix SI units & `siunitx` formatting** in physics and engineering LaTeX manuscripts. Zero runtime dependencies (Python 3.9+ standard library only).

Built by **Yibai Studio** / **ActionBridge Labs** · MIT Licensed.

- **Free Browser Checker:** [yibai2175-ai.github.io/tools/si-units-latex-checker/](https://yibai2175-ai.github.io/tools/si-units-latex-checker/)
- **Interactive Physics Lab (`/lab v6.0`):** [actionbridge-mcp-hf3mflzhvq-de.a.run.app/lab](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/lab)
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
| 8 | `MISSING_SIUNITX_PACKAGE` | `\qty` / `\SI` / `\unit` / `\si` used without `\usepackage{siunitx}` | Inserts `\usepackage{siunitx}` in the preamble |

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

# Deterministically auto-fix to a separate file (100/100 PASS, exit 0)
python3 -m si_auditor examples/sloppy_si.tex --fix --fixed-output /tmp/fixed.tex

# Auto-fix in place and write a JSON report artifact
python3 -m si_auditor check paper.tex --fix --format json --output si-units-report.json

# Render Markdown summary across a directory of .tex files
python3 -m si_auditor check manuscript/ --format markdown
```

### Exit Codes

- `0` — `PASS` (or `WARN` without `--fail-on-warn`)
- `1` — `FAIL` (or `WARN` with `--fail-on-warn`)
- `2` — Usage error, missing path, or no `.tex` files found

---

## Python Library API

```python
from si_auditor import audit_text, fix_text

draft = r"Measured $a = 9.8 m/s/s$ with $m = 2.5 Kg$ and $f = 2.4 Ghz$."
report = audit_text(draft)
print(report.verdict, report.score)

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

Take your manuscript from SI-unit hygiene to symbolic proof auditing and interactive simulations:

| Resource | Details | Link |
| :--- | :--- | :--- |
| **SI Units LaTeX Checker (Browser)** | Instant zero-install browser SI-unit & `siunitx` checker | [Open `/tools/si-units-latex-checker/`](https://yibai2175-ai.github.io/tools/si-units-latex-checker/) |
| **Pack 02 `v3.0`** | AI Physics Referee Cross-Audit & 8 SymPy Verification Suites (`lekie`) | [View Pack 02 `v3.0` (`lekie`)](https://yibai4.gumroad.com/l/lekie) |
| **Pack 04 `v2.0`** | Symbolic Calculus & Derivation Verification Kit — code `CALC14` | [View Pack 04 `v2.0` (`CALC14`)](https://yibai4.gumroad.com/l/evgdqu) |
| **Mega-Bundle `v4.0`** | Complete all-access STEM & verification bundle — code `BUNDLE45` | [View Mega-Bundle `v4.0` (`BUNDLE45`)](https://yibai4.gumroad.com/l/hrtmnw) |
| **Interactive Physics Lab `/lab v6.0`** | 22-model live browser physics simulation sandbox | [Open `/lab v6.0`](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/lab) |

More open-source tools: [github.com/yibai2175-ai](https://github.com/yibai2175-ai) · Contact: `yibai2175@gmail.com`

---

## Live 24-Model Interactive Physics Lab & STEM Kits

Explore 24 deterministic, browser-native 60fps physics and math simulations (zero install, dark cinema & lecture paper themes, `1920x1080` PNG & WebM export) alongside our production STEM kits:

| Resource | Link |
| :--- | :--- |
| **Live 24-Model Interactive Physics Lab (`/lab`)** | [actionbridge-mcp-hf3mflzhvq-de.a.run.app/lab](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/lab) |
| **Live 1080p Showcase (`/showcase`)** | [actionbridge-mcp-hf3mflzhvq-de.a.run.app/showcase](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/showcase) |
| **All-Access STEM & MCP Mega-Bundle (Packs 01-06)** | [yibai4.gumroad.com/l/hrtmnw](https://yibai4.gumroad.com/l/hrtmnw) |

---

## License

[MIT License](LICENSE) © 2026 Yibai Studio
