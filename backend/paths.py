"""Shared filesystem paths for the Wellspring backend."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("WELLSPRING_DB_DIR", ROOT / "data"))
DB_PATH = DATA_DIR / "wellspring.db"
DIST_DIR = ROOT / "frontend" / "dist"
VERSION = "0.11.0"