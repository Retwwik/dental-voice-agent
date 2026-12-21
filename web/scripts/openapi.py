"""Write the API's schema to web/openapi.json, from which `npm run types` makes the types."""

import json
import os
from pathlib import Path

os.environ.setdefault("APP_ENV", "development")

from app.main import app  # noqa: E402

target = Path(__file__).resolve().parents[1] / "openapi.json"
target.write_text(json.dumps(app.openapi()), encoding="utf-8")
