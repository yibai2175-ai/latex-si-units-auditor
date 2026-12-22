"""Unit and CLI integration tests for latex-si-units-auditor."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from si_auditor import (
    ALL_CHECK_CODES,
    __version__,
    audit_file,
    audit_path,
    audit_text,
    fix_text,
    preview_fix_diff,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
CLEAN_TEX = REPO_ROOT / "examples" / "clean_si.tex"
SLOPPY_TEX = REPO_ROOT / "examples" / "sloppy_si.tex"


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-W", "error::RuntimeWarning", "-m", "si_auditor", *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


class TestChecksAndFixes(unittest.TestCase):
    def test_version_and_check_catalog(self) -> None:
        self.assertEqual(__version__, "1.0.0")
        self.assertEqual(len(ALL_CHECK_CODES), 8)
        self.assertEqual(
            set(ALL_CHECK_CODES),
            {
                "ITALIC_BARE_UNIT",
                "MISSING_THIN_SPACE",
                "DEPRECATED_INFORMAL_UNIT",
                "SI_CASE_ERROR",
                "RAW_MU_UNIT",
                "MIXED_SIUNITX_MACRO",
                "CHAINED_SLASH_UNIT",
                "MISSING_SIUNITX_PACKAGE",
            },
        )

    def test_clean_fixture_scores_100_pass(self) -> None:
        report = audit_file(CLEAN_TEX)
        self.assertEqual(report.verdict, "PASS")
        self.assertEqual(report.score, 100)
        self.assertEqual(report.errors, 0)
        self.assertEqual(report.warnings, 0)
        self.assertEqual(report.findings, [])

    def test_sloppy_fixture_triggers_all_8_checks_and_fixes_to_100(self) -> None:
        original = SLOPPY_TEX.read_text(encoding="utf-8")
        initial = audit_text(original, filename=str(SLOPPY_TEX))
        self.assertEqual(initial.verdict, "FAIL")
        self.assertEqual(initial.score, 0)
        found_codes = {f.code for f in initial.findings}
        self.assertEqual(found_codes, set(ALL_CHECK_CODES))

        fixed, report_before = fix_text(original, filename=str(SLOPPY_TEX))
        self.assertEqual(report_before.score, 0)
        after = audit_text(fixed, filename=str(SLOPPY_TEX))
        self.assertEqual(after.verdict, "PASS")
        self.assertEqual(after.score, 100)
        self.assertEqual(after.errors, 0)

        # Idempotence check
        fixed_twice, _ = fix_text(fixed, filename=str(SLOPPY_TEX))
        self.assertEqual(fixed_twice, fixed)

    def test_italic_bare_unit_basic_and_fix(self) -> None:
        src = r"Gravity is $g = 9.8 m/s^2$ and speed is $3.0 \times 10^{8} m/s$."
        rep = audit_text(src)
        self.assertIn("ITALIC_BARE_UNIT", {f.code for f in rep.findings})
        fixed, _ = fix_text(src)
        self.assertEqual(
            fixed,
            r"Gravity is $g = 9.8\,\mathrm{m/s^2}$ and speed is $3.0 \times 10^{8}\,\mathrm{m/s}$.",
        )
        self.assertEqual(audit_text(fixed).score, 100)

    def test_italic_bare_unit_display_and_paren_math(self) -> None:
        src = r"\[a = 5.0 m/s^2\] and \(m = 12 kg\)"
        fixed, rep = fix_text(src)
        self.assertEqual(sum(1 for f in rep.findings if f.code == "ITALIC_BARE_UNIT"), 2)
        self.assertIn(r"5.0\,\mathrm{m/s^2}", fixed)
        self.assertIn(r"12\,\mathrm{kg}", fixed)
        self.assertEqual(audit_text(fixed).score, 100)

    def test_missing_thin_space_no_space_and_plain_space(self) -> None:
        src = r"Values: $9.8\mathrm{m/s^2}$, $14.5 \mathrm{N}$, and $2.0~\mathrm{kg}$."
        rep = audit_text(src)
        thin_findings = [f for f in rep.findings if f.code == "MISSING_THIN_SPACE"]
        self.assertEqual(len(thin_findings), 3)
        fixed, _ = fix_text(src)
        self.assertEqual(fixed, r"Values: $9.8\,\mathrm{m/s^2}$, $14.5\,\mathrm{N}$, and $2.0\,\mathrm{kg}$.")
        self.assertEqual(audit_text(fixed).score, 100)

    def test_missing_thin_space_ignores_non_unit_mathrm(self) -> None:
        src = r"In $2\mathrm{D}$ and $3\mathrm{D}$ for the $1\mathrm{st}$, $2\mathrm{nd}$, $3\mathrm{rd}$ modes."
        rep = audit_text(src)
        self.assertEqual(rep.score, 100)
        self.assertEqual(rep.findings, [])

    def test_deprecated_informal_units_math_all_tokens(self) -> None:
        src = r"$5 sec$, $10 secs$, $45 deg$, $2 amps$, $12 volts$, $50 ohms$, $3 cc$, $8 micron$."
        fixed, rep = fix_text(src)
        inf_count = sum(1 for f in rep.findings if f.code == "DEPRECATED_INFORMAL_UNIT")
        self.assertEqual(inf_count, 8)
        self.assertIn(r"$5\,\mathrm{s}$", fixed)
        self.assertIn(r"$10\,\mathrm{s}$", fixed)
        self.assertIn(r"$45^{\circ}$", fixed)
        self.assertIn(r"$2\,\mathrm{A}$", fixed)
        self.assertIn(r"$12\,\mathrm{V}$", fixed)
        self.assertIn(r"$50\,\mathrm{\Omega}$", fixed)
        self.assertIn(r"$3\,\mathrm{cm^3}$", fixed)
        self.assertIn(r"$8\,\mathrm{\mu m}$", fixed)
        self.assertEqual(audit_text(fixed).score, 100)

    def test_deprecated_informal_units_inside_siunitx(self) -> None:
        src = (
            "\\documentclass{article}\n\\usepackage{siunitx}\n\\begin{document}\n"
            r"\qty{5}{sec}, \qty{45}{deg}, \qty{50}{ohms}, \qty{2}{cc}, \qty{9}{micron}" "\n"
            "\\end{document}\n"
        )
        fixed, rep = fix_text(src)
        self.assertEqual(sum(1 for f in rep.findings if f.code == "DEPRECATED_INFORMAL_UNIT"), 5)
        self.assertIn(r"\qty{5}{s}", fixed)
        self.assertIn(r"\qty{45}{\degree}", fixed)
        self.assertIn(r"\qty{50}{\ohm}", fixed)
        self.assertIn(r"\qty{2}{\cubic\centi\metre}", fixed)
        self.assertIn(r"\qty{9}{\micro\metre}", fixed)
        self.assertEqual(audit_text(fixed).score, 100)

    def test_trig_sec_macro_not_flagged(self) -> None:
        src = r"We integrate $\sec(x)$ and $2\sec\theta$ over $[0, \pi/4]$."
        rep = audit_text(src)
        self.assertEqual(rep.score, 100)
        self.assertEqual(rep.findings, [])

    def test_deg_inside_mathrm_does_not_insert_thin_space(self) -> None:
        src = r"Angle $\theta = 30\mathrm{deg}$."
        fixed, rep = fix_text(src)
        self.assertEqual(fixed, r"Angle $\theta = 30^{\circ}$.")
        self.assertEqual([f.code for f in rep.findings], ["DEPRECATED_INFORMAL_UNIT"])
        self.assertEqual(audit_text(fixed).score, 100)

    def test_si_case_errors_fixed(self) -> None:
        src = (
            "\\documentclass{article}\n\\usepackage{siunitx}\n\\begin{document}\n"
            r"Mass $3 Kg$, freq $50 Khz$, $100 Mhz$, $2.4 Ghz$, pulse $\qty{10}{Ms}$, pressure $101 Kpa$." "\n"
            "\\end{document}\n"
        )
        fixed, rep = fix_text(src)
        self.assertEqual(sum(1 for f in rep.findings if f.code == "SI_CASE_ERROR"), 6)
        self.assertIn(r"3\,\mathrm{kg}", fixed)
        self.assertIn(r"50\,\mathrm{kHz}", fixed)
        self.assertIn(r"100\,\mathrm{MHz}", fixed)
        self.assertIn(r"2.4\,\mathrm{GHz}", fixed)
        self.assertIn(r"\qty{10}{ms}", fixed)
        self.assertIn(r"101\,\mathrm{kPa}", fixed)
        self.assertEqual(audit_text(fixed).score, 100)

    def test_valid_millihertz_and_millisiemens_not_flagged(self) -> None:
        src = (
            "\\documentclass{article}\n\\usepackage{siunitx}\n\\begin{document}\n"
            r"Drift $\qty{5}{mHz}$ and conductance $2\,\mathrm{mS}$." "\n"
            "\\end{document}\n"
        )
        rep = audit_text(src)
        self.assertEqual(rep.score, 100)
        self.assertEqual(rep.findings, [])

    def test_raw_mu_unit_in_math_and_mathrm(self) -> None:
        src = r"Gap $1.5 um$, current $20\,\mathrm{uA}$, width $5\,\mathrm{mu m}$."
        fixed, rep = fix_text(src)
        self.assertEqual(sum(1 for f in rep.findings if f.code == "RAW_MU_UNIT"), 3)
        self.assertIn(r"$1.5\,\mathrm{\mu m}$", fixed)
        self.assertIn(r"$20\,\mathrm{\mu A}$", fixed)
        self.assertIn(r"$5\,\mathrm{\mu m}$", fixed)
        self.assertEqual(audit_text(fixed).score, 100)

    def test_raw_mu_unit_in_siunitx(self) -> None:
        src = (
            "\\documentclass{article}\n\\usepackage{siunitx}\n\\begin{document}\n"
            r"\qty{1.5}{um}, \qty{4}{us}, \qty{10}{mu A}, \qty{20}{mu m}." "\n"
            "\\end{document}\n"
        )
        fixed, rep = fix_text(src)
        self.assertEqual(sum(1 for f in rep.findings if f.code == "RAW_MU_UNIT"), 4)
        self.assertIn(r"\qty{1.5}{\micro\metre}", fixed)
        self.assertIn(r"\qty{4}{\micro\second}", fixed)
        self.assertIn(r"\qty{10}{\micro\ampere}", fixed)
        self.assertIn(r"\qty{20}{\micro\metre}", fixed)
        self.assertEqual(audit_text(fixed).score, 100)

    def test_mixed_siunitx_macro_upgrades_legacy(self) -> None:
        src = (
            "\\documentclass{article}\n\\usepackage{siunitx}\n\\begin{document}\n"
            r"Modern $\qty{5}{m}$, legacy $\SI{10}{s}$, option $\SI[round-mode=places]{1.234}{kg}$, and $\si{m/s}$." "\n"
            "\\end{document}\n"
        )
        fixed, rep = fix_text(src)
        mixed = [f for f in rep.findings if f.code == "MIXED_SIUNITX_MACRO"]
        self.assertEqual(len(mixed), 3)
        self.assertIn(r"\qty{10}{s}", fixed)
        self.assertIn(r"\qty[round-mode=places]{1.234}{kg}", fixed)
        self.assertIn(r"\unit{m/s}", fixed)
        self.assertEqual(audit_text(fixed).score, 100)

    def test_consistent_legacy_si_only_is_allowed(self) -> None:
        src = (
            "\\documentclass{article}\n\\usepackage{siunitx}\n\\begin{document}\n"
            r"Values $\SI{5}{m}$ and $\SI{10}{s}$ in \si{m/s}." "\n"
            "\\end{document}\n"
        )
        rep = audit_text(src)
        self.assertEqual(rep.score, 100)
        self.assertNotIn("MIXED_SIUNITX_MACRO", {f.code for f in rep.findings})

    def test_chained_slash_unit_repeat_and_triple(self) -> None:
        src = r"Accel $9.8\,\mathrm{m/s/s}$, jerk $2.0\,\mathrm{m/s^2/s}$, capacity $4.2\,\mathrm{J/kg/K}$."
        fixed, rep = fix_text(src)
        self.assertEqual(sum(1 for f in rep.findings if f.code == "CHAINED_SLASH_UNIT"), 3)
        self.assertIn(r"\mathrm{m/s^2}", fixed)
        self.assertIn(r"\mathrm{m/s^3}", fixed)
        self.assertIn(r"\mathrm{J/(kg\,K)}", fixed)
        self.assertEqual(audit_text(fixed).score, 100)

    def test_chained_slash_ignores_urls_and_paths(self) -> None:
        src = (
            "\\documentclass{article}\n\\usepackage{hyperref}\n\\usepackage{graphicx}\n\\begin{document}\n"
            r"See \url{https://example.com/a/b/c} and \includegraphics{figs/run1/plot/fig.pdf}." "\n"
            "\\end{document}\n"
        )
        rep = audit_text(src)
        self.assertEqual(rep.score, 100)
        self.assertEqual(rep.findings, [])

    def test_missing_siunitx_package_inserted_after_usepackage(self) -> None:
        src = (
            "\\documentclass{article}\n\\usepackage{amsmath}\n\\begin{document}\n"
            r"$\qty{5}{m}$" "\n"
            "\\end{document}\n"
        )
        fixed, rep = fix_text(src)
        self.assertEqual([f.code for f in rep.findings], ["MISSING_SIUNITX_PACKAGE"])
        self.assertIn("\\usepackage{amsmath}\n\\usepackage{siunitx}\n", fixed)
        self.assertEqual(audit_text(fixed).score, 100)

    def test_missing_siunitx_package_with_options_recognized(self) -> None:
        src = (
            "\\documentclass{article}\n\\usepackage[per-mode=symbol]{siunitx}\n\\begin{document}\n"
            r"$\qty{9.8}{m/s^2}$" "\n"
            "\\end{document}\n"
        )
        rep = audit_text(src)
        self.assertEqual(rep.score, 100)

    def test_missing_siunitx_package_snippet_prepends(self) -> None:
        src = r"Length is $\qty{5}{m}$."
        fixed, rep = fix_text(src)
        self.assertEqual([f.code for f in rep.findings], ["MISSING_SIUNITX_PACKAGE"])
        self.assertTrue(fixed.startswith("\\usepackage{siunitx}\n"))
        self.assertEqual(audit_text(fixed).score, 100)

    def test_comments_verbatim_and_verb_are_ignored(self) -> None:
        src = (
            "\\documentclass{article}\n\\begin{document}\n"
            "% $9.8 m/s^2$ and 5 Kg and 10 sec\n"
            "Inline code \\verb|$5.0 um$ and 3.0 Ghz| is safe.\n"
            "\\begin{verbatim}\n"
            "\\qty{10}{Ms} and $3.2 m/s/s$\n"
            "\\end{verbatim}\n"
            "\\end{document}\n"
        )
        rep = audit_text(src)
        self.assertEqual(rep.score, 100)
        self.assertEqual(rep.findings, [])

    def test_algebra_single_letter_variables_not_corrupted(self) -> None:
        src = r"Einstein wrote $E = 2 m c^2$ and evaluated $3 g(x)$ with $4 m_0$ and $5 s_i$."
        rep = audit_text(src)
        self.assertEqual(rep.score, 100)
        self.assertEqual(rep.findings, [])

    def test_prose_sloppy_units_detected_and_fixed(self) -> None:
        src = (
            "\\documentclass{article}\n\\begin{document}\n"
            "The sample weighed 5 Kg, stayed warm for 10 sec, and emitted at 2.4 Ghz and 1.5 um.\n"
            "We also asked 10 us students to ignore prose pronoun usage.\n"
            "\\end{document}\n"
        )
        fixed, rep = fix_text(src)
        codes = {f.code for f in rep.findings}
        self.assertIn("SI_CASE_ERROR", codes)
        self.assertIn("DEPRECATED_INFORMAL_UNIT", codes)
        self.assertIn("RAW_MU_UNIT", codes)
        self.assertIn(r"$5\,\mathrm{kg}$", fixed)
        self.assertIn(r"$10\,\mathrm{s}$", fixed)
        self.assertIn(r"$2.4\,\mathrm{GHz}$", fixed)
        self.assertIn(r"$1.5\,\mathrm{\mu m}$", fixed)
        self.assertIn("10 us students", fixed)
        self.assertEqual(audit_text(fixed).score, 100)

    def test_cli_json_and_markdown_output_and_exit_codes(self) -> None:
        res_clean = _run_cli("check", str(CLEAN_TEX), "--format", "json")
        self.assertEqual(res_clean.returncode, 0)
        data_clean = json.loads(res_clean.stdout)
        self.assertEqual(data_clean["verdict"], "PASS")
        self.assertEqual(data_clean["score"], 100)

        res_sloppy = _run_cli(str(SLOPPY_TEX), "--format", "markdown")
        self.assertEqual(res_sloppy.returncode, 1)
        self.assertIn("SI Units Audit", res_sloppy.stdout)
        self.assertIn("CHAINED_SLASH_UNIT", res_sloppy.stdout)

        res_missing = _run_cli("does_not_exist.tex")
        self.assertEqual(res_missing.returncode, 2)

    def test_cli_fix_in_place_and_directory_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            target = tmp_dir / "draft.tex"
            shutil.copy2(SLOPPY_TEX, target)

            res_fix = _run_cli("check", str(target), "--fix", "--format", "json")
            self.assertEqual(res_fix.returncode, 0)
            payload = json.loads(res_fix.stdout)
            self.assertEqual(payload["verdict"], "PASS")
            self.assertEqual(payload["score"], 100)
            self.assertEqual(payload["fixed_files"], [str(target)])

            # Directory audit picks up fixed file + clean file
            shutil.copy2(CLEAN_TEX, tmp_dir / "clean.tex")
            reports = audit_path(tmp_dir)
            self.assertEqual(len(reports), 2)
            self.assertTrue(all(r.score == 100 and r.verdict == "PASS" for r in reports))

    def test_cli_fixed_output_preserves_source_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            out_tex = tmp_dir / "fixed.tex"
            out_json = tmp_dir / "report.json"
            original = SLOPPY_TEX.read_text(encoding="utf-8")

            res = _run_cli(
                str(SLOPPY_TEX),
                "--fix",
                "--fixed-output",
                str(out_tex),
                "--format",
                "json",
                "--output",
                str(out_json),
            )
            self.assertEqual(res.returncode, 0)
            self.assertEqual(SLOPPY_TEX.read_text(encoding="utf-8"), original)
            self.assertTrue(out_tex.exists())
            data = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(data["score"], 100)
            self.assertEqual(data["verdict"], "PASS")

    def test_preview_fix_diff_api_and_clean_empty(self) -> None:
        clean_src = CLEAN_TEX.read_text(encoding="utf-8")
        clean_diff, clean_rep = preview_fix_diff(clean_src, filename="examples/clean_si.tex")
        self.assertEqual(clean_diff, "")
        self.assertEqual(clean_rep.score, 100)

        sloppy_src = SLOPPY_TEX.read_text(encoding="utf-8")
        sloppy_diff, sloppy_rep = preview_fix_diff(sloppy_src, filename="examples/sloppy_si.tex")
        self.assertEqual(sloppy_rep.score, 0)
        self.assertIn("--- a/examples/sloppy_si.tex", sloppy_diff)
        self.assertIn("+++ b/examples/sloppy_si.tex", sloppy_diff)
        self.assertIn("+\\usepackage{siunitx}", sloppy_diff)
        self.assertIn(r"\qty{10}{ms}", sloppy_diff)
        self.assertIn(r"\qty{50}{kHz}", sloppy_diff)
        self.assertIn(r"\qty{20}{\micro\metre}", sloppy_diff)

    def test_cli_fix_preview_non_mutating_sha256(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "sloppy.tex"
            shutil.copy2(SLOPPY_TEX, target)
            sha_before = hashlib.sha256(target.read_bytes()).hexdigest()

            res = _run_cli(str(target), "--fix-preview")
            self.assertEqual(res.returncode, 0)
            sha_after = hashlib.sha256(target.read_bytes()).hexdigest()
            self.assertEqual(sha_before, sha_after)

            self.assertIn("--- a/", res.stdout)
            self.assertIn("+++ b/", res.stdout)
            self.assertIn("@@ ", res.stdout)
            self.assertIn(r"\qty{10}{ms}", res.stdout)
            self.assertIn(r"\qty{50}{kHz}", res.stdout)
            self.assertIn(r"\qty{20}{\micro\metre}", res.stdout)

            # Writing preview diff to a separate file also preserves source SHA-256.
            patch_path = Path(tmp) / "fixes.patch"
            res_out = _run_cli(str(target), "--fix-preview", "--output", str(patch_path))
            self.assertEqual(res_out.returncode, 0)
            self.assertEqual(res_out.stdout, "")
            self.assertTrue(patch_path.is_file())
            self.assertIn(r"\qty{10}{ms}", patch_path.read_text(encoding="utf-8"))
            self.assertEqual(hashlib.sha256(target.read_bytes()).hexdigest(), sha_before)

        res_clean = _run_cli(str(CLEAN_TEX), "--fix-preview")
        self.assertEqual(res_clean.returncode, 0)
        self.assertIn("No SI-unit auto-repairs needed", res_clean.stdout)

    def test_cli_fix_preview_guards_invalid_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "draft.tex"
            shutil.copy2(SLOPPY_TEX, target)
            sha_before = hashlib.sha256(target.read_bytes()).hexdigest()

            res1 = _run_cli(str(target), "--fix-preview", "--fix")
            self.assertEqual(res1.returncode, 2)

            res2 = _run_cli(str(target), "--fix-preview", "--fixed-output", str(Path(tmp) / "out.tex"))
            self.assertEqual(res2.returncode, 2)

            res3 = _run_cli(str(target), "--fix-preview", "--output", str(target))
            self.assertEqual(res3.returncode, 2)
            self.assertEqual(hashlib.sha256(target.read_bytes()).hexdigest(), sha_before)

    def test_cli_markdown_flag_shields_badge_and_rule_table(self) -> None:
        res_clean = _run_cli(str(CLEAN_TEX), "--markdown")
        self.assertEqual(res_clean.returncode, 0)
        self.assertIn(
            "https://img.shields.io/badge/SI_Units_Audit-PASS_100%2F100-brightgreen",
            res_clean.stdout,
        )
        self.assertIn("| Check | Status | Count | Description |", res_clean.stdout)
        for code in ALL_CHECK_CODES:
            self.assertIn(f"`{code}`", res_clean.stdout)

        res_sloppy = _run_cli(str(SLOPPY_TEX), "--markdown")
        self.assertEqual(res_sloppy.returncode, 1)
        self.assertIn(
            "https://img.shields.io/badge/SI_Units_Audit-FAIL_0%2F100-red",
            res_sloppy.stdout,
        )
        self.assertIn("| Check | Status | Count | Description |", res_sloppy.stdout)
        self.assertIn("### Findings", res_sloppy.stdout)
        self.assertIn("`FAIL`", res_sloppy.stdout)


if __name__ == "__main__":
    unittest.main()
