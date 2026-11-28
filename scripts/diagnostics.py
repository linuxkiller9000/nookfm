"""System and dependency diagnostics CLI wrapper for NookFM."""

from __future__ import annotations

from nookfm.core.diagnostics import print_diagnostics

if __name__ == "__main__":
    raise SystemExit(print_diagnostics())
