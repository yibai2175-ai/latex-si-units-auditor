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
    ADDITIVE_CHECK_CODES,
    ALL_CHECK_CODES,
    ALL_EXTENDED_CHECK_CODES,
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


class TestAdditiveSiunitxV3AndHygiene(unittest.TestCase):
    def test_additive_check_catalog_exports(self) -> None:
        self.assertEqual(len(ALL_CHECK_CODES), 8)
        self.assertEqual(
            set(ADDITIVE_CHECK_CODES),
            {
                "DEPRECATED_SIUNITX_V2",
                "INVALID_SIUNITX_SYNTAX",
                "NON_ASCII_UNIT",
                "MISSING_NUMERIC_UNIT_SPACE",
            },
        )
        self.assertEqual(ALL_EXTENDED_CHECK_CODES, ALL_CHECK_CODES + ADDITIVE_CHECK_CODES)

    def test_deprecated_siunitx_v2_standalone_emits_info_advisory(self) -> None:
        src = (
            "\\documentclass{article}\n\\usepackage{siunitx}\n\\begin{document}\n"
            r"$\SI{5}{m}$, $\si{m/s}$, $\SIrange{1}{5}{s}$, $\SIlist{1;2;3}{kg}$." "\n"
            "\\end{document}\n"
        )
        rep = audit_text(src)
        self.assertEqual(rep.verdict, "PASS")
        self.assertEqual(rep.score, 100)
        self.assertEqual(rep.errors, 0)
        self.assertEqual(rep.warnings, 0)
        adv = [f for f in rep.findings if f.code == "DEPRECATED_SIUNITX_V2"]
        self.assertEqual(len(adv), 4)
        self.assertTrue(all(f.severity == "INFO" for f in adv))
        self.assertEqual({f.suggestion for f in adv}, {r"\qty", r"\unit", r"\qtyrange", r"\qtylist"})
        self.assertEqual(next(c for c in rep.checks if c.code == "DEPRECATED_SIUNITX_V2").status, "INFO")

    def test_mixed_v3_qtyproduct_and_complexqty_upgrades_v2(self) -> None:
        src = (
            "\\documentclass{article}\n\\usepackage{siunitx}\n\\begin{document}\n"
            r"$\qtyproduct{2 x 3}{m}$, $\complexqty{1+2i}{V}$, $\SIrange{1}{4}{s}$, $\SIlist{2;4}{Hz}$." "\n"
            "\\end{document}\n"
        )
        fixed, rep = fix_text(src)
        mixed = [f for f in rep.findings if f.code == "MIXED_SIUNITX_MACRO"]
        self.assertEqual(len(mixed), 2)
        self.assertIn(r"\qtyrange{1}{4}{s}", fixed)
        self.assertIn(r"\qtylist{2;4}{Hz}", fixed)
        self.assertEqual(audit_text(fixed).score, 100)
        self.assertEqual(audit_text(fixed).errors, 0)

    def test_missing_siunitx_package_detects_num_and_v3_macros(self) -> None:
        for snippet in (
            r"$\num{1.2e3}$",
            r"$\numrange{1}{5}$",
            r"$\numlist{1;2;3}$",
            r"$\qtyproduct{2 x 3}{m}$",
            r"$\complexqty{1+2i}{V}$",
            r"$\ang{45}$",
        ):
            with self.subTest(snippet=snippet):
                rep = audit_text(snippet)
                self.assertIn("MISSING_SIUNITX_PACKAGE", {f.code for f in rep.findings})
                self.assertEqual(rep.verdict, "FAIL")

    def test_invalid_siunitx_syntax_missing_mandatory_args(self) -> None:
        src = (
            "\\documentclass{article}\n\\usepackage{siunitx}\n\\begin{document}\n"
            r"$\qty{5}$, $\qty{5 m}$, $\SI{3}$, $\qtyrange{1}{2}$, $\SIrange{2}{4}$, $\numrange{1}$, $\qtylist{1;2}$." "\n"
            "\\end{document}\n"
        )
        rep = audit_text(src)
        self.assertEqual(rep.verdict, "FAIL")
        self.assertLess(rep.score, 100)
        bad = [f for f in rep.findings if f.code == "INVALID_SIUNITX_SYNTAX" and f.severity == "ERROR"]
        self.assertEqual(len(bad), 7)
        self.assertTrue(any(f.suggestion == r"\qty{5}{m}" for f in bad))

    def test_invalid_siunitx_syntax_unclosed_delimiters(self) -> None:
        src1 = "\\documentclass{article}\n\\usepackage{siunitx}\n\\begin{document}\n\\qty{5\n\\end{document}\n"
        rep1 = audit_text(src1)
        self.assertEqual(rep1.verdict, "FAIL")
        self.assertTrue(any("Unclosed '{'" in f.message for f in rep1.findings))

        src2 = "\\documentclass{article}\n\\usepackage{siunitx}\n\\begin{document}\n\\qty[round-mode=places{5}{m}\n\\end{document}\n"
        rep2 = audit_text(src2)
        self.assertEqual(rep2.verdict, "FAIL")
        self.assertTrue(any("Unclosed optional argument" in f.message for f in rep2.findings))

    def test_invalid_siunitx_syntax_empty_mandatory_args(self) -> None:
        src = (
            "\\documentclass{article}\n\\usepackage{siunitx}\n\\begin{document}\n"
            r"$\qty{}{m}$, $\qty{5}{}$, $\unit{}$, $\num{}$, $\qtyrange{1}{}{m}$." "\n"
            "\\end{document}\n"
        )
        rep = audit_text(src)
        self.assertEqual(rep.verdict, "FAIL")
        self.assertLess(rep.score, 100)
        empties = [f for f in rep.findings if f.code == "INVALID_SIUNITX_SYNTAX" and "Empty mandatory" in f.message]
        self.assertEqual(len(empties), 5)

    def test_macro_definitions_not_flagged_as_invalid_syntax(self) -> None:
        src = (
            "\\documentclass{article}\n\\usepackage{siunitx}\n"
            "\\renewcommand{\\qty}[2]{#1\\,#2}\n"
            "\\newcommand{\\unit}[1]{#1}\n"
            "\\begin{document}\nOk.\n\\end{document}\n"
        )
        rep = audit_text(src)
        self.assertEqual(rep.errors, 0)
        self.assertNotIn("INVALID_SIUNITX_SYNTAX", {f.code for f in rep.findings})

    def test_invalid_siunitx_syntax_unit_inside_num(self) -> None:
        bad_src = (
            "\\documentclass{article}\n\\usepackage{siunitx}\n\\begin{document}\n"
            r"$\num{5 kg}$, $\num{9.8 m/s^2}$, $\num{2.4GHz}$, $\num{10\,\mathrm{m}}$, $\num{20 µm}$." "\n"
            "\\end{document}\n"
        )
        rep = audit_text(bad_src)
        self.assertEqual(rep.verdict, "FAIL")
        num_unit = [f for f in rep.findings if f.code == "INVALID_SIUNITX_SYNTAX" and "inside '\\num" in f.message]
        self.assertEqual(len(num_unit), 5)

        good_src = (
            "\\documentclass{article}\n\\usepackage{siunitx}\n\\begin{document}\n"
            r"$\num{1.5e-3}$, $\num{1.2(3)}$, $\num{3.14}$, $\num{1+2i}$, $\num{6.022e23}$." "\n"
            "\\end{document}\n"
        )
        good_rep = audit_text(good_src)
        self.assertEqual(good_rep.verdict, "PASS")
        self.assertEqual(good_rep.score, 100)
        self.assertEqual(good_rep.findings, [])

    def test_invalid_siunitx_syntax_delimiters_and_wrappers_in_unit_arg(self) -> None:
        src = (
            "\\documentclass{article}\n\\usepackage{siunitx}\n\\begin{document}\n"
            r"$\qty{5}{$m$}$, $\qty{9}{\mathrm{kg}}$, $\qty{3}{\qty{1}{m}}$." "\n"
            "\\end{document}\n"
        )
        fixed, rep = fix_text(src)
        bad = [f for f in rep.findings if f.code == "INVALID_SIUNITX_SYNTAX"]
        self.assertEqual(len(bad), 3)
        self.assertIn(r"\qty{5}{m}", fixed)
        self.assertIn(r"\qty{9}{kg}", fixed)
        # Nested \qty remains flagged until manually repaired.
        after = audit_text(fixed)
        self.assertEqual(after.verdict, "FAIL")
        self.assertEqual(sum(1 for f in after.findings if f.code == "INVALID_SIUNITX_SYNTAX"), 1)

    def test_invalid_siunitx_syntax_adjacent_num_and_unit_combined(self) -> None:
        src = (
            "\\documentclass{article}\n\\usepackage{siunitx}\n\\begin{document}\n"
            r"$\num{5}\unit{m}$, $\num{12}\,\mathrm{kg}$, $\numrange{1}{5}\unit{m}$, $\numrange{2}{8}\,\unit{s}$." "\n"
            "\\end{document}\n"
        )
        fixed, rep = fix_text(src)
        self.assertEqual(rep.verdict, "WARN")
        self.assertLess(rep.score, 100)
        self.assertEqual(sum(1 for f in rep.findings if f.code == "INVALID_SIUNITX_SYNTAX"), 4)
        self.assertIn(r"\qty{5}{m}", fixed)
        self.assertIn(r"\qty{12}{kg}", fixed)
        self.assertIn(r"\qtyrange{1}{5}{m}", fixed)
        self.assertIn(r"\qtyrange{2}{8}{s}", fixed)
        after = audit_text(fixed)
        self.assertEqual(after.verdict, "PASS")
        self.assertEqual(after.score, 100)

        legacy_src = (
            "\\documentclass{article}\n\\usepackage{siunitx}\n\\begin{document}\n"
            r"$\numrange{2}{8}\,\si{s}$." "\n"
            "\\end{document}\n"
        )
        legacy_fixed, legacy_rep = fix_text(legacy_src)
        self.assertEqual(legacy_rep.verdict, "WARN")
        self.assertIn(r"\qtyrange{2}{8}{s}", legacy_fixed)
        self.assertEqual(audit_text(legacy_fixed).score, 100)

    def test_non_ascii_micro_units_detected_and_fixed(self) -> None:
        src = (
            "\\documentclass{article}\n\\usepackage{siunitx}\n\\begin{document}\n"
            "Gap $1.5 \u00b5m$, waist 8 \u03bcm, current $20\u00b5A$, resistance $5 \u03bc\u03a9$, probe \\qty{10}{\u00b5m}.\n"
            "\\end{document}\n"
        )
        fixed, rep = fix_text(src)
        self.assertEqual(rep.verdict, "WARN")
        self.assertEqual(sum(1 for f in rep.findings if f.code == "NON_ASCII_UNIT"), 5)
        self.assertIn(r"$1.5\,\mathrm{\mu m}$", fixed)
        self.assertIn(r"$8\,\mathrm{\mu m}$", fixed)
        self.assertIn(r"$20\,\mathrm{\mu A}$", fixed)
        self.assertIn(r"$5\,\mathrm{\mu \Omega}$", fixed)
        self.assertIn(r"\qty{10}{\micro\metre}", fixed)
        after = audit_text(fixed)
        self.assertEqual(after.verdict, "PASS")
        self.assertEqual(after.score, 100)
        self.assertEqual(fix_text(fixed)[0], fixed)

    def test_non_ascii_temperature_units_detected_and_fixed(self) -> None:
        src = (
            "\\documentclass{article}\n\\usepackage{siunitx}\n\\begin{document}\n"
            "Room $25\u00b0C$, bath 30 \u2103, fever $98.6\u00b0F$, oven 400 \u2109, cell \\qty{22}{\u00b0C}.\n"
            "\\end{document}\n"
        )
        fixed, rep = fix_text(src)
        self.assertEqual(sum(1 for f in rep.findings if f.code == "NON_ASCII_UNIT"), 5)
        self.assertIn(r"$25\,^{\circ}\mathrm{C}$", fixed)
        self.assertIn(r"$30\,^{\circ}\mathrm{C}$", fixed)
        self.assertIn(r"$98.6\,^{\circ}\mathrm{F}$", fixed)
        self.assertIn(r"$400\,^{\circ}\mathrm{F}$", fixed)
        self.assertIn(r"\qty{22}{\degreeCelsius}", fixed)
        self.assertEqual(audit_text(fixed).score, 100)

    def test_non_ascii_angstrom_ignores_scandinavian_names(self) -> None:
        src = (
            "\\documentclass{article}\n\\usepackage{siunitx}\n\\begin{document}\n"
            "Anders \u00c5ngstr\u00f6m measured $1.5 \u00c5$, $500\u212b$, prose 2.2\u00c5, and \\qty{3.0}{\u00c5}.\n"
            "\\end{document}\n"
        )
        fixed, rep = fix_text(src)
        self.assertEqual(sum(1 for f in rep.findings if f.code == "NON_ASCII_UNIT"), 4)
        self.assertIn("\u00c5ngstr\u00f6m", fixed)
        self.assertIn(r"$1.5\,\mathrm{\AA}$", fixed)
        self.assertIn(r"$500\,\mathrm{\AA}$", fixed)
        self.assertIn(r"$2.2\,\mathrm{\AA}$", fixed)
        self.assertIn(r"\qty{3.0}{\text{\AA}}", fixed)
        self.assertEqual(audit_text(fixed).score, 100)

    def test_non_ascii_ohm_ignores_math_sets(self) -> None:
        src = (
            "\\documentclass{article}\n\\usepackage{siunitx}\n\\begin{document}\n"
            "Domain $x \\in \u03a9$ has load $50 \u03a9$, pull-up 10 k\u03a9, sensor 5 \u2126, and \\qty{100}{\u03a9}.\n"
            "\\end{document}\n"
        )
        fixed, rep = fix_text(src)
        self.assertEqual(sum(1 for f in rep.findings if f.code == "NON_ASCII_UNIT"), 4)
        self.assertIn("x \\in \u03a9", fixed)
        self.assertIn(r"$50\,\mathrm{\Omega}$", fixed)
        self.assertIn(r"$10\,\mathrm{k\Omega}$", fixed)
        self.assertIn(r"$5\,\mathrm{\Omega}$", fixed)
        self.assertIn(r"\qty{100}{\ohm}", fixed)
        self.assertEqual(audit_text(fixed).score, 100)

    def test_non_ascii_bare_degree_detected_and_fixed(self) -> None:
        src = (
            "\\documentclass{article}\n\\usepackage{siunitx}\n\\begin{document}\n"
            "Tilt $\\theta = 45\u00b0$, phase 90\u00b0, and \\qty{30}{\u00b0}.\n"
            "\\end{document}\n"
        )
        fixed, rep = fix_text(src)
        self.assertEqual(sum(1 for f in rep.findings if f.code == "NON_ASCII_UNIT"), 3)
        self.assertIn(r"45^{\circ}", fixed)
        self.assertIn(r"$90^{\circ}$", fixed)
        self.assertIn(r"\qty{30}{\degree}", fixed)
        self.assertEqual(audit_text(fixed).score, 100)

    def test_non_ascii_units_ignored_in_comments_verbatim_and_verb(self) -> None:
        src = (
            "\\documentclass{article}\n\\begin{document}\n"
            "% 1.5 \u00b5m and 25\u00b0C and 1.5 \u00c5 and 50 \u03a9\n"
            "Inline \\verb|20 \u03bcm, 30\u00b0C, 2 \u00c5| is safe.\n"
            "\\begin{verbatim}\n"
            "10\u00b5A and 100\u2103 and 5\u212b\n"
            "\\end{verbatim}\n"
            "\\begin{lstlisting}\n"
            "50\u03a9 and 45\u00b0\n"
            "\\end{lstlisting}\n"
            "\\end{document}\n"
        )
        rep = audit_text(src)
        self.assertEqual(rep.verdict, "PASS")
        self.assertEqual(rep.score, 100)
        self.assertEqual(rep.findings, [])

    def test_missing_numeric_unit_space_in_math(self) -> None:
        src = r"Params: $10kg$, $2.4GHz$, $500nm$, $100kPa$, $12eV$, $9.8m/s^2$, $3.2m/s/s$."
        fixed, rep = fix_text(src)
        self.assertEqual(rep.verdict, "FAIL")  # chained slash is ERROR
        self.assertEqual(sum(1 for f in rep.findings if f.code == "MISSING_NUMERIC_UNIT_SPACE"), 7)
        self.assertIn("CHAINED_SLASH_UNIT", {f.code for f in rep.findings})
        self.assertIn(r"$10\,\mathrm{kg}$", fixed)
        self.assertIn(r"$2.4\,\mathrm{GHz}$", fixed)
        self.assertIn(r"$500\,\mathrm{nm}$", fixed)
        self.assertIn(r"$100\,\mathrm{kPa}$", fixed)
        self.assertIn(r"$12\,\mathrm{eV}$", fixed)
        self.assertIn(r"$9.8\,\mathrm{m/s^2}$", fixed)
        self.assertIn(r"$3.2\,\mathrm{m/s^2}$", fixed)
        after = audit_text(fixed)
        self.assertEqual(after.verdict, "PASS")
        self.assertEqual(after.score, 100)
        self.assertEqual(fix_text(fixed)[0], fixed)

    def test_missing_numeric_unit_space_prose_and_tex_length_guards(self) -> None:
        src = (
            "\\documentclass{article}\n\\usepackage{graphicx}\n\\begin{document}\n"
            "Measured 2.4GHz carrier, 100kPa pressure, 12eV beam, 5Kg load, and 1.5um gap.\n"
            "Water H2O and CO2 in 3D modes (1st, 2nd) remain untouched.\n"
            "Layout \\hspace{5mm}, \\setlength{\\parindent}{10mm}, and \\includegraphics[width=5cm]{fig.pdf} are safe.\n"
            "\\begin{tabular}{p{3cm}}cell\\end{tabular}\n"
            "\\end{document}\n"
        )
        fixed, rep = fix_text(src)
        self.assertEqual(sum(1 for f in rep.findings if f.code == "MISSING_NUMERIC_UNIT_SPACE"), 5)
        self.assertIn(r"$2.4\,\mathrm{GHz}$", fixed)
        self.assertIn(r"$100\,\mathrm{kPa}$", fixed)
        self.assertIn(r"$12\,\mathrm{eV}$", fixed)
        self.assertIn(r"$5\,\mathrm{kg}$", fixed)
        self.assertIn(r"$1.5\,\mathrm{\mu m}$", fixed)
        self.assertIn("H2O", fixed)
        self.assertIn("CO2", fixed)
        self.assertIn("3D", fixed)
        self.assertIn(r"\hspace{5mm}", fixed)
        self.assertIn(r"\setlength{\parindent}{10mm}", fixed)
        self.assertIn("width=5cm", fixed)
        self.assertIn("p{3cm}", fixed)
        self.assertEqual(audit_text(fixed).score, 100)

    def test_cli_fail_on_warn_and_fix_for_additive_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            faulty = Path(tmp) / "warn_only.tex"
            faulty.write_text(
                "\\documentclass{article}\n\\usepackage{siunitx}\n\\begin{document}\n"
                "Temp $25\u00b0C$, gap $1.5 \u00b5m$, and freq $2.4GHz$.\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            res_default = _run_cli(str(faulty), "--format", "json")
            self.assertEqual(res_default.returncode, 0)
            payload = json.loads(res_default.stdout)
            self.assertEqual(payload["verdict"], "WARN")
            self.assertLess(payload["score"], 100)

            res_strict = _run_cli(str(faulty), "--fail-on-warn")
            self.assertEqual(res_strict.returncode, 1)

            res_preview = _run_cli(str(faulty), "--fix-preview")
            self.assertEqual(res_preview.returncode, 0)
            self.assertIn(r"25\,^{\circ}\mathrm{C}", res_preview.stdout)
            self.assertIn(r"2.4\,\mathrm{GHz}", res_preview.stdout)

            res_fix = _run_cli(str(faulty), "--fix", "--fail-on-warn", "--format", "json")
            self.assertEqual(res_fix.returncode, 0)
            fixed_payload = json.loads(res_fix.stdout)
            self.assertEqual(fixed_payload["verdict"], "PASS")
            self.assertEqual(fixed_payload["score"], 100)


if __name__ == "__main__":
    unittest.main()
