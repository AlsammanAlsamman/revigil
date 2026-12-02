"""One temporary home and workspace (with the invented demo articles) for all tests.

Set before revigil.config is imported: it reads these at import time."""
import json
import os
import tempfile
from pathlib import Path

BASE = Path(tempfile.mkdtemp(prefix="revigil-test-"))
os.environ["REVIGIL_HOME"] = str(BASE / "home")
os.environ["REVIGIL_WORKSPACE"] = str(BASE)
os.environ["REVIGIL_KEYRING"] = "RevigilTest"
os.environ.pop("REVIGIL_ARTICLES", None)

from revigil import demo  # noqa: E402

demo.build(BASE)
(BASE / "home" / "settings.json").write_text(json.dumps({"accounts": []}), encoding="utf-8")
