"""python -m usermgmt : lance l'application User Management sur http://127.0.0.1:5001."""
import os

from . import create_app

if __name__ == "__main__":
    port = int(os.environ.get("USERMGMT_PORT", "5001"))
    create_app().run(host="127.0.0.1", port=port, debug=False)
