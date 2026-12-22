"""Command-line interface for latex-si-units-auditor."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import List, Optional, Sequence

from . import __version__
from .checks import (
    AuditReport,
    audit_path,
    audit_text,
    fix_text,
    iter_tex_files,
    preview_fix_diff,
)


def _format_text(reports: Sequence[AuditReport]) -> str:
    lines: List[str] = []
    for rep in reports:
        lines.append(f"[{rep.verdict}] {rep.target} — Score: {rep.score}/100 ({rep.errors} errors, {rep.warnings} warnings)")
        for chk in rep.checks:
            lines.append(f"  {chk.status:4s} {chk.code:26s} ({chk.count})")
        for f in rep.findings:
            lines.append(f"    {f.file}:{f.line}:{f.column} [{f.severity}] {f.code}: {f.message}")
            if f.suggestion:
                lines.append(f"      -> {f.suggestion}")
    return "\n".join(lines) + "\n"


def _format_markdown(reports: Sequence[AuditReport]) -> str:
    lines: List[str] = []
    for rep in reports:
        badge_color = {
            "PASS": "brightgreen",
            "WARN": "yellow",
            "FAIL": "red",
        }.get(rep.verdict, "lightgrey")
        badge_url = (
            f"https://img.shields.io/badge/"
            f"SI_Units_Audit-{rep.verdict}_{rep.score}%2F100-{badge_color}"
        )
        lines.append(f"## SI Units Audit — `{rep.target}`")
        lines.append("")
        lines.append(f"![SI Units Audit {rep.verdict}]({badge_url})")
        lines.append("")
        lines.append(f"- **Verdict:** `{rep.verdict}`")
        lines.append(f"- **Score:** `{rep.score}/100`")
        lines.append(f"- **Errors:** `{rep.errors}` | **Warnings:** `{rep.warnings}`")
        lines.append("")
        lines.append("| Check | Status | Count | Description |")
        lines.append("| :--- | :---: | :---: | :--- |")
        for chk in rep.checks:
            desc = chk.description.replace("|", "\\|")
            lines.append(f"| `{chk.code}` | `{chk.status}` | `{chk.count}` | {desc} |")
        if rep.findings:
            lines.append("")
            lines.append("### Findings")
            lines.append("")
            lines.append("| Line | Col | Code | Message | Suggestion |")
            lines.append("| :---: | :---: | :--- | :--- | :--- |")
            for f in rep.findings:
                msg = f.message.replace("|", "\\|")
                sug = f"`{f.suggestion.replace('|', '/')}`" if f.suggestion else ""
                lines.append(f"| {f.line} | {f.column} | `{f.code}` | {msg} | {sug} |")
        lines.append("")
    return "\n".join(lines)


def _aggregate_payload(reports: Sequence[AuditReport], fixed_files: List[str]) -> dict:
    if len(reports) == 1:
        r = reports[0]
        payload = r.to_dict()
        payload["fixed_files"] = fixed_files
        return payload
    verdicts = [r.verdict for r in reports]
    if "FAIL" in verdicts:
        overall = "FAIL"
    elif "WARN" in verdicts:
        overall = "WARN"
    else:
        overall = "PASS"
    avg_score = int(round(sum(r.score for r in reports) / len(reports))) if reports else 100
    return {
        "target": "multiple",
        "verdict": overall,
        "score": avg_score,
        "errors": sum(r.errors for r in reports),
        "warnings": sum(r.warnings for r in reports),
        "fixed_files": fixed_files,
        "files": [r.to_dict() for r in reports],
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="si-units-audit",
        description="Audit and deterministically auto-fix SI units & siunitx formatting in LaTeX.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("target", help="Path to a .tex file or directory containing .tex files.")
    parser.add_argument(
        "--format",
        choices=("text", "json", "markdown"),
        default="text",
        help="Report output format (default: text).",
    )
    parser.add_argument(
        "--markdown",
        action="store_true",
        help="Output a GitHub PR-comment Markdown audit report (shorthand for --format markdown).",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Optional path to write the rendered report (or diff with --fix-preview) instead of stdout only.",
    )
    parser.add_argument(
        "--fix",
        action="store_true",
        help="Deterministically auto-fix issues in place (or write to --fixed-output for a single file).",
    )
    parser.add_argument(
        "--fix-preview",
        action="store_true",
        help="Output a non-mutating unified diff preview showing exact siunitx / \\qty{...}{...} auto-repairs without modifying input files.",
    )
    parser.add_argument(
        "--fixed-output",
        type=str,
        default=None,
        help="Write auto-fixed output to this path instead of overwriting the input file (single file only).",
    )
    parser.add_argument(
        "--fail-on-warn",
        action="store_true",
        help="Exit with code 1 if warning-only findings are emitted.",
    )
    return parser


def _normalize_argv(argv: Sequence[str]) -> List[str]:
    """Allow optional `check` subcommand for parity with sibling LaTeX CLIs."""
    args = list(argv)
    if args and args[0] == "check":
        return args[1:]
    return args


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _build_parser()
    raw_argv = _normalize_argv(sys.argv[1:] if argv is None else argv)
    try:
        ns = parser.parse_args(raw_argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2

    target_path = Path(ns.target)
    if not target_path.exists():
        print(f"error: path not found: {ns.target}", file=sys.stderr)
        return 2

    try:
        files = iter_tex_files(target_path)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if not files:
        print(f"error: no .tex files found under: {ns.target}", file=sys.stderr)
        return 2

    if ns.fix_preview and (ns.fix or ns.fixed_output):
        print("error: --fix-preview cannot be combined with --fix or --fixed-output.", file=sys.stderr)
        return 2

    if ns.fixed_output and (not ns.fix or len(files) != 1):
        print("error: --fixed-output requires --fix and a single target .tex file.", file=sys.stderr)
        return 2

    if ns.fix_preview:
        if ns.output:
            out_resolved = Path(ns.output).resolve()
            if any(out_resolved == f.resolve() for f in files):
                print(
                    "error: --fix-preview is non-mutating and cannot overwrite an input .tex file.",
                    file=sys.stderr,
                )
                return 2
        diff_chunks: List[str] = []
        for fpath in files:
            original = fpath.read_text(encoding="utf-8")
            diff_text, _ = preview_fix_diff(original, filename=str(fpath))
            if diff_text:
                diff_chunks.append(diff_text)
        rendered_diff = (
            "".join(diff_chunks)
            if diff_chunks
            else f"# No SI-unit auto-repairs needed for {ns.target}\n"
        )
        if ns.output:
            out_file = Path(ns.output)
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_text(rendered_diff, encoding="utf-8")
        else:
            sys.stdout.write(rendered_diff)
        return 0

    reports: List[AuditReport] = []
    fixed_files: List[str] = []

    for fpath in files:
        original = fpath.read_text(encoding="utf-8")
        if ns.fix:
            updated, _ = fix_text(original, filename=str(fpath))
            out_path = Path(ns.fixed_output) if ns.fixed_output else fpath
            if updated != original or ns.fixed_output:
                out_path.write_text(updated, encoding="utf-8")
                fixed_files.append(str(out_path))
            # Re-audit fixed content so exit code and score reflect post-fix state.
            post_report = audit_text(updated, filename=str(out_path))
            reports.append(post_report)
        else:
            reports.append(audit_path(fpath)[0])

    effective_format = "markdown" if ns.markdown else ns.format
    if effective_format == "json":
        rendered = json.dumps(_aggregate_payload(reports, fixed_files), indent=2) + "\n"
    elif effective_format == "markdown":
        rendered = _format_markdown(reports)
    else:
        rendered = _format_text(reports)

    if ns.output:
        out_file = Path(ns.output)
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)

    has_error = any(r.verdict == "FAIL" for r in reports)
    has_warn = any(r.verdict == "WARN" for r in reports)
    if has_error or (ns.fail_on_warn and has_warn):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
