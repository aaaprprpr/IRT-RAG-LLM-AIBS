"""Shared paths for development and the self-contained PyInstaller bundle."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / ".runtime"
SCHOOL = ROOT / "data" / "skill_map"
