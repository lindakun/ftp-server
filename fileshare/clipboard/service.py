"""剪切板共享状态与本地 JSON 存储辅助。"""
import json
import mimetypes
import os
import threading

from .. import config

clipboard_lock = threading.Lock()
clipboard_store = None
clipboard_sync = None


def load_entries():
    if clipboard_store:
        return clipboard_store.entries()
    try:
        with open(config.CLIPBOARD_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return data
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    return []


def save_entries(entries):
    if clipboard_store:
        clipboard_store.save(entries)
        return
    tmp = config.CLIPBOARD_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(entries, f, ensure_ascii=False, indent=2)
    os.replace(tmp, config.CLIPBOARD_FILE)


def ext_from_mime(mime):
    return mimetypes.guess_extension(mime or "") or ".bin"


def add_entry(entry):
    with clipboard_lock:
        entries = load_entries()
        entries.append(entry)
        removed = []
        if len(entries) > config.CLIPBOARD_MAX_ENTRIES:
            removed = entries[:-config.CLIPBOARD_MAX_ENTRIES]
            entries = entries[-config.CLIPBOARD_MAX_ENTRIES:]
        save_entries(entries)
        for r in removed:
            if r.get("type") == "image":
                try:
                    os.remove(os.path.join(config.CLIPBOARD_FILES_DIR,
                                           r["id"] + ext_from_mime(r.get("mime"))))
                except OSError:
                    pass
    return entry
