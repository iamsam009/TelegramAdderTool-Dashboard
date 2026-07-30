"""
Telegram Adder Tool - Dashboard Launcher
Run this from the project root directory to start the web dashboard.
Usage: python run_dashboard.py
"""

import sys
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DASHBOARD_DIR = ROOT / "dashboard"

sys.path.insert(0, str(DASHBOARD_DIR))
os.chdir(str(DASHBOARD_DIR))

from app import socketio, app

if __name__ == "__main__":
    import threading
    import time

    def count_poller():
        while True:
            time.sleep(2)
            try:
                socketio.emit("count_update", {})
            except Exception:
                pass

    poller_thread = threading.Thread(target=count_poller, daemon=True)
    poller_thread.start()

    print("\n" + "=" * 60)
    print("  Telegram Adder Tool - Web Dashboard")
    print("  Open http://127.0.0.1:5000 in your browser")
    print("=" * 60 + "\n")

    socketio.run(app, host="127.0.0.1", port=5000, debug=False, allow_unsafe_werkzeug=True)