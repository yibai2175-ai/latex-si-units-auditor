# AGENTS.md — latex-si-units-auditor

## 1. Architecture & Key Paths
- `si_auditor/checks.py`: 8 deterministic SI-unit / `siunitx` audit checks (`0–100` score) and `--fix` rewrites.
- `si_auditor/cli.py`, `si_auditor/__main__.py`: CLI entry points (`si-units-audit`, `python3 -m si_auditor`).
- `tests/test_si_auditor.py`, `examples/clean_si.tex`, `examples/sloppy_si.tex`: stdlib `unittest` suite and fixtures.
- `action.yml`, `pyproject.toml`, `.github/workflows/ci.yml`: composite GitHub Action, packaging (`>=3.9`), and CI matrix.

## 2. Verification Commands
```bash
python3 -m pip install .
python3 -W error::RuntimeWarning -m unittest discover -s tests -v
si-units-audit --version
python3 -m si_auditor check examples/clean_si.tex --format markdown
```

## 3. Non-Negotiable Invariants
- **Zero runtime dependencies**: Python `>=3.9` standard library only (`dependencies = []` in `pyproject.toml`).
- **Deterministic & safe `--fix`**: Keep all 8 checks and auto-fixes deterministic while skipping comments, verbatim/code blocks, URLs, and paths; zero `RuntimeWarning`.
- **Interface stability**: Preserve `si-units-audit` CLI flags, check codes, exit codes, and `action.yml` contracts.
- **No retired subscription copy**: Never introduce retired monthly subscription wording in docs, metadata, or CLI output.
- **Public OPSEC hygiene**: Never commit internal Drive IDs, private emails/drafts, local paths, secrets, or personal identifying info.
