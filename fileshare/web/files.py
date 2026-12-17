"""文件列表、下载、目录与批量打包接口。"""
from datetime import datetime
import os
import shutil
import tempfile
import urllib.parse
import zipfile

from .. import config, paths, utils


def api_list(handler, query):
    """列出指定目录下的文件。query: path=<相对路径>"""
    params = urllib.parse.parse_qs(query)
    rel_path = params.get("path", [""])[0]
    target = paths.safe_join(config.SHARE_DIR, rel_path)
    if target is None or not os.path.isdir(target):
        handler._send_json({"error": "无效目录"}, 400)
        return

    items = []
    for name in sorted(os.listdir(target)):
        full = os.path.join(target, name)
        try:
            st = os.stat(full)
        except OSError:
            continue
        items.append({
            "name": name,
            "is_dir": os.path.isdir(full),
            "size": st.st_size if os.path.isfile(full) else 0,
            "size_text": utils.human_size(st.st_size) if os.path.isfile(full) else "-",
            "modified": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
        })

    # 构建上级目录路径
    parent = os.path.dirname(rel_path.rstrip("/")) if rel_path else ""
    if rel_path and not rel_path.endswith("/"):
        parent = rel_path.rsplit("/", 1)[0] if "/" in rel_path else ""

    handler._send_json({
        "path": rel_path,
        "parent": parent if rel_path else "",
        "items": items,
    })

def api_download(handler, rel_path):
    """下载文件（流式发送，不把整个文件读进内存）。"""
    rel_path = urllib.parse.unquote(rel_path)
    target = paths.safe_join(config.SHARE_DIR, rel_path)
    if target is None or not os.path.isfile(target):
        handler._send_json({"error": "文件不存在"}, 404)
        return

    filename = os.path.basename(target)
    try:
        size = os.path.getsize(target)
    except OSError as e:
        handler._send_json({"error": str(e)}, 500)
        return

    handler.send_response(200)
    handler.send_header("Content-Type", "application/octet-stream")
    # RFC 5987 处理中文文件名
    encoded = urllib.parse.quote(filename)
    handler.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{encoded}")
    handler.send_header("Content-Length", str(size))
    handler.end_headers()
    try:
        with open(target, "rb") as f:
            shutil.copyfileobj(f, handler.wfile, config.CHUNK_SIZE)
    except (OSError, BrokenPipeError, ConnectionResetError):
        pass  # 客户端中断，正常现象


def api_mkdir(handler):
    """创建目录。body: {"path": "...", "name": "..."}"""
    data = handler._read_json_body()
    if data is None:
        return
    rel_dir = data.get("path", "")
    name = os.path.basename(data.get("name", ""))
    if not name:
        handler._send_json({"error": "目录名不能为空"}, 400)
        return
    target = paths.safe_join(config.SHARE_DIR, rel_dir, name)
    if target is None:
        handler._send_json({"error": "无效路径"}, 400)
        return
    try:
        os.makedirs(target, exist_ok=False)
        handler._send_json({"ok": True})
    except FileExistsError:
        handler._send_json({"error": "目录已存在"}, 400)
    except OSError as e:
        handler._send_json({"error": str(e)}, 500)

def api_delete(handler):
    """删除文件或目录。body: {"path": "..."}"""
    data = handler._read_json_body()
    if data is None:
        return
    rel_path = data.get("path", "")
    target = paths.safe_join(config.SHARE_DIR, rel_path)
    if target is None or not os.path.exists(target):
        handler._send_json({"error": "路径不存在"}, 404)
        return
    try:
        if os.path.isdir(target):
            shutil.rmtree(target)
        else:
            os.remove(target)
        handler._send_json({"ok": True})
    except OSError as e:
        handler._send_json({"error": str(e)}, 500)

def api_rename(handler):
    """重命名。body: {"path": "...", "name": "新名字"}"""
    data = handler._read_json_body()
    if data is None:
        return
    rel_path = data.get("path", "")
    new_name = os.path.basename(data.get("name", ""))
    if not new_name:
        handler._send_json({"error": "新名字不能为空"}, 400)
        return
    target = paths.safe_join(config.SHARE_DIR, rel_path)
    if target is None or not os.path.exists(target):
        handler._send_json({"error": "原路径不存在"}, 404)
        return
    new_path = os.path.join(os.path.dirname(target), new_name)
    try:
        os.rename(target, new_path)
        handler._send_json({"ok": True})
    except OSError as e:
        handler._send_json({"error": str(e)}, 500)

def api_download_zip(handler):
    """批量下载：把多个文件/文件夹打包成 zip。body: {"paths": ["file1", "dir/file2"]}"""
    data = handler._read_json_body()
    if data is None:
        return
    paths = data.get("paths", [])
    if not paths:
        handler._send_json({"error": "未选择文件"}, 400)
        return

    # 收集所有有效路径
    valid = []
    for rel in paths:
        target = paths.safe_join(config.SHARE_DIR, rel)
        if target and os.path.exists(target):
            valid.append((rel, target))
    if not valid:
        handler._send_json({"error": "无有效文件"}, 404)
        return

    # 打包成 zip：先写中转文件再流式发送，避免整个 zip 常驻内存
    tmp_zip = None
    try:
        fd, tmp_zip = tempfile.mkstemp(suffix=".zip", prefix="zip_", dir=config.SPOOL_DIR)
        with os.fdopen(fd, "wb") as fh:
            with zipfile.ZipFile(fh, "w", zipfile.ZIP_DEFLATED) as zf:
                for rel, target in valid:
                    if os.path.isdir(target):
                        # 文件夹：递归添加，保留相对路径结构
                        for root, dirs, files in os.walk(target):
                            for fn in files:
                                full = os.path.join(root, fn)
                                arcname = os.path.relpath(full, config.SHARE_DIR)
                                zf.write(full, arcname)
                    else:
                        # 单文件：用文件名作为 zip 内路径
                        zf.write(target, os.path.basename(target))

        size = os.path.getsize(tmp_zip)
        handler.send_response(200)
        handler.send_header("Content-Type", "application/zip")
        handler.send_header("Content-Disposition", 'attachment; filename="files.zip"')
        handler.send_header("Content-Length", str(size))
        handler.end_headers()
        with open(tmp_zip, "rb") as f:
            shutil.copyfileobj(f, handler.wfile, config.CHUNK_SIZE)
    except (OSError, BrokenPipeError, ConnectionResetError):
        pass  # 客户端中断或磁盘异常
    finally:
        if tmp_zip:
            try:
                os.remove(tmp_zip)
            except OSError:
                pass

