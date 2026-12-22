"""Pure-Python auditor and deterministic auto-fixer for SI units in LaTeX."""

from .checks import (
    ALL_CHECK_CODES,
    AuditReport,
    CheckSummary,
    Finding,
    audit_file,
    audit_path,
    audit_text,
    fix_text,
    preview_fix_diff,
)

__version__ = "1.0.0"

__all__ = [
    "__version__",
    "ALL_CHECK_CODES",
    "AuditReport",
    "CheckSummary",
    "Finding",
    "audit_file",
    "audit_path",
    "audit_text",
    "fix_text",
    "preview_fix_diff",
]
