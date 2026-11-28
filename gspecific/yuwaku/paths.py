"""Separate reusable code/resources from game-specific workspace files."""
import os
from pathlib import Path

ROOT = Path(os.environ.get('YUWAKU_WORKSPACE', Path.cwd())).expanduser().resolve()
BASE = ROOT / 'reverse/yuuwaku'
OMAKE_BASE = ROOT / 'reverse/yuuwaku-omake'
TABLE = Path(__file__).resolve().parents[2] / 'font_table/font_table-kor-jin.json'
