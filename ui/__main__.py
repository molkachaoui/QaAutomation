import os

from .app import create_ui

port = int(os.environ.get("UI_PORT", "8000"))
print(f"Interface du pipeline : http://127.0.0.1:{port}")
create_ui().run(host="127.0.0.1", port=port, debug=False, threaded=True)
