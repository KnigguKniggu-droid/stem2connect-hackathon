"""Exact publisher articles and table locators shared with the evidence drawer."""

import json
from pathlib import Path


PUBLISHER_TABLES = json.loads(
    (Path(__file__).resolve().parents[1] / "shared" / "publisher-tables.json").read_text(encoding="utf-8")
)
