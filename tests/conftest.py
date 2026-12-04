import os
import sys
import tempfile
from pathlib import Path

# bot.py lit sa configuration à l'import : on la fixe avant, sans toucher au .env ni au dossier du projet.
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="relay-test-")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "")
os.environ.setdefault("TELEGRAM_CHAT_ID", "")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
