"""共享剪切板 HTTP 接口、主服务转发、同步与备份。"""
from datetime import datetime
import hmac
import json
import mimetypes
import os
import shutil
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile

from .. import config
from ..clipboard import service
from . import upload


def handle_sync(handler, parsed):
    if not service.clipboard_sync:
        handler._send_json({"error": "双活未启用"}, 404)
        return
    expected = ("Bearer " + config.CLIPBOARD_SYNC_TOKEN).encode()
    if not hmac.compare_digest(handler.headers.get("Authorization", "").encode(), expected):
        handler._send_json({"error": "同步访问未授权"}, 403)
        return
    sender = service.clipboard_sync.sender(handler.headers.get("X-Clipboard-Node", ""))
    if sender is None:
        handler._send_json({"error": "未知同步节点"}, 403)
        return
    try:
        if handler.command == "GET" and parsed.path.startswith("/api/clipboard/sync/file/"):
            api_file(handler, parsed.path.rsplit("/", 1)[1])
            return
        if handler.command == "GET":
            cursor = urllib.parse.parse_qs(parsed.query).get("after", [""])[0]
            handler._send_json({"node": config.CLIPBOARD_NODE_ID, "records": service.clipboard_store.page(cursor)})
            return
        length = int(handler.headers.get("Content-Length", "0"))
        if handler.headers.get("Transfer-Encoding") or not 0 < length <= 16 * 1024 * 1024:
            handler._send_json({"error": "无效同步请求长度"}, 413)
            return
        data = handler._read_json_body()
        if data is not None:
            records = sender.receive(data["records"])
            handler._send_json({"node": config.CLIPBOARD_NODE_ID, "records": records})
    except (ValueError, KeyError, TypeError):
        handler._send_json({"error": "无效同步数据"}, 400)
    except OSError:
        handler._send_json({"error": "图片尚未完成同步，请重试"}, 503)

def proxy(handler, path):
    """入口节点只访问主服务，失败时不写入本地剪切板。"""
    if not config.CLIPBOARD_PRIMARY_URL or not (
            path == "/api/clipboard" or path.startswith("/api/clipboard/")):
        return False
    if path == "/api/clipboard/backup":
        handler._send_json({"error": "备份请直接访问主服务"}, 403)
        return True
    if handler.headers.get("Transfer-Encoding"):
        handler._send_json({"error": "不支持分块请求体"}, 400)
        return True
    try:
        length = int(handler.headers.get("Content-Length", "0"))
    except ValueError:
        handler._send_json({"error": "无效 Content-Length"}, 400)
        return True
    limit = (config.CLIPBOARD_MAX_IMAGE + 16384 if path == "/api/clipboard/image"
             else config.CLIPBOARD_MAX_TEXT * 6 + 16384)
    if length < 0 or length > limit:
        handler._send_json({"error": "剪切板请求体超过上限"}, 413)
        return True
    started = False
    try:
        body = handler.rfile.read(length) if length else None
        if length and len(body) != length:
            handler._send_json({"error": "请求体不完整"}, 400)
            return True
        headers = {}
        if handler.headers.get("Content-Type"):
            headers["Content-Type"] = handler.headers["Content-Type"]
        request = urllib.request.Request(config.CLIPBOARD_PRIMARY_URL + handler.path,
                                         data=body, headers=headers, method=handler.command)
        # 不重试写请求，避免响应丢失时重复发布。
        try:
            response = urllib.request.urlopen(request, timeout=10)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            handler.send_response(response.code)
            for name in ("Content-Type", "Content-Length"):
                if response.headers.get(name):
                    handler.send_header(name, response.headers[name])
            handler.send_header("Cache-Control", "no-store")
            handler.end_headers()
            started = True
            shutil.copyfileobj(response, handler.wfile, config.CHUNK_SIZE)
    except (OSError, urllib.error.URLError):
        if started:
            handler.close_connection = True
        else:
            handler._send_json({"error": "NAS 剪切板主服务暂时不可用，请稍后重试"}, 503)
    return True

def handle_backup(handler):
    """在同一把锁内打包元数据和图片，生成一致的备份。"""
    token = handler.headers.get("Authorization", "")
    if (config.CLIPBOARD_PRIMARY_URL or not config.CLIPBOARD_BACKUP_TOKEN or
            not hmac.compare_digest(token.encode(),
                                    ("Bearer " + config.CLIPBOARD_BACKUP_TOKEN).encode())):
        handler._send_json({"error": "备份访问未授权"}, 403)
        return
    with tempfile.TemporaryFile(dir=config.DATA_DIR) as snapshot:
        with service.clipboard_lock:
            entries = service.load_entries()
            with zipfile.ZipFile(snapshot, "w", zipfile.ZIP_STORED) as archive:
                archive.writestr("clipboard.json", json.dumps(entries, ensure_ascii=False))
                if service.clipboard_store:
                    with tempfile.TemporaryDirectory(dir=config.DATA_DIR) as temporary:
                        database = os.path.join(temporary, "clipboard_sync.sqlite3")
                        service.clipboard_store.backup_database(database)
                        archive.write(database, "clipboard_sync.sqlite3")
                for entry in entries:
                    if entry.get("type") == "image":
                        name = (service.clipboard_store.get(entry["id"])["_file"] if service.clipboard_store
                                else entry["id"] + service.ext_from_mime(entry.get("mime")))
                        archive.write(os.path.join(config.CLIPBOARD_FILES_DIR, name),
                                      "clipboard_files/" + name)
        size = snapshot.tell()
        snapshot.seek(0)
        handler.send_response(200)
        handler.send_header("Content-Type", "application/zip")
        handler.send_header("Content-Length", str(size))
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        shutil.copyfileobj(snapshot, handler.wfile, config.CHUNK_SIZE)

def api_list(handler, query):
    """列出剪贴板条目。query 可带 q=<关键词> 做服务端过滤（仅匹配文字条目）。"""
    params = urllib.parse.parse_qs(query)
    q = (params.get("q", [""])[0] or "").strip().lower()
    with service.clipboard_lock:
        entries = service.clipboard_store.entries(status=True) if service.clipboard_store else service.load_entries()
    if q:
        entries = [e for e in entries
                   if e.get("type") == "text" and q in (e.get("text") or "").lower()]
    data = {"items": list(reversed(entries))}
    if service.clipboard_store:
        data["sync"] = service.clipboard_store.sync_status()
    handler._send_json(data)

def api_edit(handler):
    """编辑已发布的文字条目。body: {"id": "...", "text": "..."}"""
    data = handler._read_json_body()
    if data is None:
        return
    cid = data.get("id", "")
    text = data.get("text", "")
    if not isinstance(text, str) or not text.strip():
        handler._send_json({"error": "内容不能为空"}, 400)
        return
    if len(text.encode("utf-8")) > config.CLIPBOARD_MAX_TEXT:
        handler._send_json({"error": f"内容过大（上限 {config.CLIPBOARD_MAX_TEXT // 1024}KB）"}, 400)
        return
    with service.clipboard_lock:
        entries = service.load_entries()
        target = next((e for e in entries if e.get("id") == cid), None)
        if not target:
            handler._send_json({"error": "条目不存在"}, 404)
            return
        if target.get("type") != "text":
            handler._send_json({"error": "仅支持编辑文字条目"}, 400)
            return
        target["text"] = text
        target["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        service.save_entries(entries)
        updated = dict(target)
    handler._send_json({"ok": True, "entry": updated})

def api_add(handler):
    data = handler._read_json_body()
    if data is None:
        return
    text = data.get("text", "")
    if not isinstance(text, str) or not text.strip():
        handler._send_json({"error": "内容不能为空"}, 400)
        return
    if len(text.encode("utf-8")) > config.CLIPBOARD_MAX_TEXT:
        handler._send_json({"error": f"内容过大（上限 {config.CLIPBOARD_MAX_TEXT // 1024}KB）"}, 400)
        return
    entry = {
        "id": uuid.uuid4().hex,
        "type": "text",
        "text": text,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    service.add_entry(entry)
    handler._send_json({"ok": True, "entry": entry})

def api_add_image(handler):
    ctype = handler.headers.get("Content-Type", "")
    if "multipart/form-data" not in ctype:
        handler._send_json({"error": "需 multipart 上传"}, 400)
        return
    boundary = None
    for part in ctype.split(";"):
        part = part.strip()
        if part.startswith("boundary="):
            boundary = part[len("boundary="):].strip('"')
            break
    if not boundary:
        handler._send_json({"error": "缺少 boundary"}, 400)
        return

    content_length = int(handler.headers.get("Content-Length", 0))
    if content_length <= 0:
        handler._send_json({"error": "请求体为空"}, 400)
        return
    # 图片有体积上限，超限直接拒收
    if content_length > config.CLIPBOARD_MAX_IMAGE + 16384:
        handler._send_json(
            {"error": f"图片过大（上限 {config.CLIPBOARD_MAX_IMAGE_MB}MB）"}, 413
        )
        return

    img_data = None
    mime = "image/png"
    tmp_files = []
    try:
        for headers_text, kind, value in upload.iter_multipart(handler, 
            boundary, content_length, max_file_bytes=config.CLIPBOARD_MAX_IMAGE
        ):
            if kind != "file":
                continue
            tmp_path, filename, size, too_big = value
            tmp_files.append(tmp_path)
            if too_big:
                break
            mime = mimetypes.guess_type(filename or "")[0] or "image/png"
            with open(tmp_path, "rb") as f:
                img_data = f.read()
            break
    except Exception as e:
        handler._send_json({"error": f"图片上传失败: {e}"}, 500)
        return
    finally:
        for p in tmp_files:
            try:
                os.remove(p)
            except OSError:
                pass

    if not img_data:
        handler._send_json({"error": f"未找到图片数据或图片超过 {config.CLIPBOARD_MAX_IMAGE_MB}MB"}, 400)
        return
    cid = uuid.uuid4().hex
    ext = mimetypes.guess_extension(mime) or ".png"
    fpath = os.path.join(config.CLIPBOARD_FILES_DIR, cid + ext)
    with open(fpath, "wb") as f:
        f.write(img_data)
        f.flush()
        os.fsync(f.fileno())
    entry = {
        "id": cid,
        "type": "image",
        "mime": mime,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    service.add_entry(entry)
    handler._send_json({"ok": True, "entry": entry})

def api_delete(handler, cid):
    with service.clipboard_lock:
        entries = service.load_entries()
        target = next((e for e in entries if e.get("id") == cid), None)
        if not target:
            handler._send_json({"error": "条目不存在"}, 404)
            return
        new_entries = [e for e in entries if e.get("id") != cid]
        service.save_entries(new_entries)
        if target.get("type") == "image":
            try:
                os.remove(os.path.join(config.CLIPBOARD_FILES_DIR, target["id"] + service.ext_from_mime(target.get("mime"))))
            except OSError:
                pass
    handler._send_json({"ok": True})

def api_clear(handler):
    with service.clipboard_lock:
        entries = service.load_entries()
        service.save_entries([])
        for e in entries:
            if e.get("type") == "image":
                try:
                    os.remove(os.path.join(config.CLIPBOARD_FILES_DIR, e["id"] + service.ext_from_mime(e.get("mime"))))
                except OSError:
                    pass
    handler._send_json({"ok": True})

def api_file(handler, cid):
    with service.clipboard_lock:
        entries = service.load_entries()
        record = service.clipboard_store.get(cid) if service.clipboard_store else None
    entry = next((e for e in entries if e.get("id") == cid and e.get("type") == "image"), None)
    if not entry:
        handler._send_json({"error": "图片不存在"}, 404)
        return
    if service.clipboard_store and (not record or record.get("_deleted")):
        handler._send_json({"error": "图片不存在"}, 404)
        return
    name = (record["_file"] if service.clipboard_store
            else entry["id"] + service.ext_from_mime(entry.get("mime")))
    fpath = os.path.join(config.CLIPBOARD_FILES_DIR, name)
    if not os.path.isfile(fpath):
        handler._send_json({"error": "图片文件丢失"}, 404)
        return
    try:
        with open(fpath, "rb") as f:
            data = f.read()
        handler.send_response(200)
        handler.send_header("Content-Type", entry.get("mime", "image/png"))
        handler.send_header("Content-Length", str(len(data)))
        handler.end_headers()
        handler.wfile.write(data)
    except OSError as e:
        handler._send_json({"error": str(e)}, 500)

