"""读取不入 Git 的运行配置，环境变量优先。"""
import os
from pathlib import Path


def load_config():
    path = Path(os.environ.get("FILESHARE_CONFIG") or
                Path(__file__).resolve().parent.parent / "server.env")
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())


load_config()

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB_DIR = os.path.join(BASE_DIR, "web")

HOST = os.environ.get("HTTP_HOST", "0.0.0.0")
PORT = int(os.environ.get("HTTP_PORT", 8080))
SHARE_DIR = os.environ.get("SHARE_DIR") or os.path.join(BASE_DIR, "shared")
DATA_DIR = os.environ.get("DATA_DIR") or os.path.join(BASE_DIR, "data")
CLIPBOARD_FILE = os.path.join(DATA_DIR, "clipboard.json")
CLIPBOARD_FILES_DIR = os.path.join(DATA_DIR, "clipboard_files")
SPOOL_DIR = os.path.join(DATA_DIR, ".spool")

MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", 4096))
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024 if MAX_UPLOAD_MB > 0 else 0
CLIPBOARD_MAX_ENTRIES = int(os.environ.get("CLIPBOARD_MAX_ENTRIES", 200))
CLIPBOARD_MAX_TEXT = 100 * 1024
CLIPBOARD_MAX_IMAGE_MB = int(os.environ.get("CLIPBOARD_MAX_IMAGE_MB", 20))
CLIPBOARD_MAX_IMAGE = CLIPBOARD_MAX_IMAGE_MB * 1024 * 1024
CLIPBOARD_PRIMARY_URL = os.environ.get("CLIPBOARD_PRIMARY_URL", "").rstrip("/")
CLIPBOARD_BACKUP_TOKEN = os.environ.get("CLIPBOARD_BACKUP_TOKEN", "")
CLIPBOARD_NODE_ID = os.environ.get("CLIPBOARD_NODE_ID", "")
CLIPBOARD_PEER_URL = os.environ.get("CLIPBOARD_PEER_URL", "")
CLIPBOARD_PEERS = os.environ.get("CLIPBOARD_PEERS", "")
CLIPBOARD_SYNC_TOKEN = os.environ.get("CLIPBOARD_SYNC_TOKEN", "")
CHUNK_SIZE = 64 * 1024
