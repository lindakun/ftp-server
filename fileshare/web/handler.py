"""HTTP 请求入口：路由分发、JSON 响应与静态资源。"""
from http.server import BaseHTTPRequestHandler
import json
import mimetypes
import os
import urllib.parse

from .. import config, paths
from . import clipboard_api, files, upload


class FileHandler(BaseHTTPRequestHandler):
    """HTTP 文件管理请求处理器。"""

    server_version = "FileShare/1.0"
    timeout = 600

    def log_message(self, format, *args):
        print(f"[{self.log_date_time_string()}] {self.client_address[0]} {format % args}")

    def _send_bytes(self, body, content_type, code=200):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, data, code=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._send_bytes(body, "application/json; charset=utf-8", code)

    def _serve_web(self, path):
        rel = "index.html" if path in ("/", "/index.html") else urllib.parse.unquote(path.lstrip("/"))
        target = paths.safe_join(config.WEB_DIR, rel)
        if not target or not os.path.isfile(target):
            self._send_json({"error": "Not Found"}, 404)
            return
        content_type = mimetypes.guess_type(target)[0] or "application/octet-stream"
        if content_type.startswith("text/") or content_type in ("application/javascript", "application/json"):
            content_type += "; charset=utf-8"
        with open(target, "rb") as f:
            body = f.read()
        self._send_bytes(body, content_type)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/api/clipboard/sync" or path.startswith("/api/clipboard/sync/file/"):
            clipboard_api.handle_sync(self, parsed)
            return
        if path == "/api/clipboard/backup":
            clipboard_api.handle_backup(self)
            return
        if clipboard_api.proxy(self, path):
            return

        if path == "/api/list":
            files.api_list(self, parsed.query)
        elif path.startswith("/api/download/"):
            files.api_download(self, path[len("/api/download/"):])
        elif path == "/api/clipboard":
            clipboard_api.api_list(self, parsed.query)
        elif path.startswith("/api/clipboard/file/"):
            clipboard_api.api_file(self, path[len("/api/clipboard/file/"):])
        else:
            self._serve_web(path)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/api/clipboard/sync":
            clipboard_api.handle_sync(self, parsed)
            return
        if clipboard_api.proxy(self, path):
            return

        if path == "/api/upload":
            upload.api_upload(self)
        elif path == "/api/mkdir":
            files.api_mkdir(self)
        elif path == "/api/delete":
            files.api_delete(self)
        elif path == "/api/rename":
            files.api_rename(self)
        elif path == "/api/download-zip":
            files.api_download_zip(self)
        elif path == "/api/clipboard":
            clipboard_api.api_add(self)
        elif path == "/api/clipboard/image":
            clipboard_api.api_add_image(self)
        elif path == "/api/clipboard/clear":
            clipboard_api.api_clear(self)
        elif path == "/api/clipboard/edit":
            clipboard_api.api_edit(self)
        else:
            self._send_json({"error": "Not Found"}, 404)

    def do_DELETE(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if clipboard_api.proxy(self, path):
            return
        if path.startswith("/api/clipboard/"):
            cid = path[len("/api/clipboard/"):]
            if cid:
                clipboard_api.api_delete(self, cid)
            else:
                self._send_json({"error": "缺少 id"}, 400)
        else:
            self._send_json({"error": "Not Found"}, 404)

    def _read_json_body(self):
        content_length = int(self.headers.get("Content-Length", 0))
        if content_length == 0:
            self._send_json({"error": "请求体为空"}, 400)
            return None
        try:
            body = self.rfile.read(content_length)
            return json.loads(body.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            self._send_json({"error": f"JSON 解析失败: {e}"}, 400)
            return None
