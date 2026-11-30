"""Course data shared by the importer and the API: codes, term codes and the snapshot format
(docs/spec.md, Course data import → Modules and files). No network code."""

import os
from pathlib import Path

DATA_DIR = Path(
    os.environ.get("COURSE_DATA_DIR") or Path(__file__).resolve().parent.parent / "data" / "courses"
)
