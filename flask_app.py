"""Run the complete Flask game with: python flask_app.py."""
from flask_game import create_app

if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000, debug=False)
