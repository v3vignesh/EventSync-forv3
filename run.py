"""Entry point:  python run.py"""
import os

from app import create_app

app = create_app()

if __name__ == "__main__":
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"
    # threaded=True is required so Server-Sent-Event streams do not block other requests
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), debug=debug, threaded=True)
