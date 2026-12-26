"""Shared paths for development and the self-contained PyInstaller bundle."""

from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / ".runtime"
# The source tree sits next to the school materials. PyInstaller copies them inside the bundle.
SCHOOL = (ROOT if getattr(sys, "frozen", False) else ROOT.parent) / "学校资料" / "skill_map"
