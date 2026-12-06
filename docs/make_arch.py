"""Writes docs/architecture.svg (the same themed diagram the report and deck inline)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "submissions"))
import theme
(Path(__file__).parent / "architecture.svg").write_text(theme.arch().replace('style="width:100%;height:auto;display:block"', 'style="background:#f4f0e8"'))
