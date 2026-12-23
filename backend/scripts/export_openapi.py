"""Write the API schema to backend/openapi.json so the front-end can generate its types."""

import json

from app.config import BACKEND_DIR
from app.main import create_app

(BACKEND_DIR / "openapi.json").write_text(json.dumps(create_app().openapi(), indent=2) + "\n")
