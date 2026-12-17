"""multipart 流式解析与上传原子发布。"""
import errno
import os
import re
import shutil
import socket
import tempfile
import threading

from .. import config, paths

upload_slots = threading.BoundedSemaphore(2)


def pump_until(buf, fill, sep, tail_keep, sink, limit=0):
    """把 buf 内容流式吐给 sink，直到遇到分隔符 sep。

    返回 (写入字节数, 是否超限)。
    buf 是滑动缓冲；tail_keep 保证分隔符跨 chunk 时不被切断。
    """
    written = 0
    while True:
        idx = buf.find(sep)
        if idx != -1:
            if limit and written + idx > limit:
                return written, True
            sink(bytes(buf[:idx]))
            written += idx
            del buf[:idx + len(sep)]
            return written, False
        # 没遇到分隔符：吐掉除尾部保留区外的内容
        if len(buf) > tail_keep:
            cut = len(buf) - tail_keep
            sink(bytes(buf[:cut]))
            written += cut
            del buf[:cut]
            if limit and written > limit:
                return written, True
        if not fill():
            raise ValueError("上传数据不完整，未收到文件结束边界，请重新上传")

def iter_multipart(handler, boundary, content_length, max_file_bytes=None):
    """流式解析 multipart/form-data，逐个 yield (headers_text, kind, value)。

    kind == "file"  → value = (临时文件路径, 原始文件名, 字节数, 是否超限)
    kind == "field" → value = bytes
    调用方负责删除临时文件。max_file_bytes 为单文件上限，None 取全局配置。
    """
    limit = config.MAX_UPLOAD_BYTES if max_file_bytes is None else max_file_bytes
    delim = b"--" + boundary.encode()
    CRLF = b"\r\n"
    tail_keep = len(delim) + 8

    buf = bytearray()
    remaining = [content_length]

    def fill():
        if remaining[0] <= 0:
            return False
        chunk = handler.rfile.read(min(config.CHUNK_SIZE, remaining[0]))
        if not chunk:
            raise ValueError("上传连接提前断开，请重新上传")
        remaining[0] -= len(chunk)
        buf.extend(chunk)
        return True

    def check_part_end():
        # 发布文件前确认下一个边界有效，最后一段还要收齐声明的请求长度。
        while len(buf) < 2:
            if not fill():
                raise ValueError("上传结束边界不完整")
        if buf[:2] == b"--":
            while remaining[0]:
                if len(buf) > 4:
                    raise ValueError("上传结束边界格式错误")
                fill()
            if bytes(buf) not in (b"--", b"--\r\n"):
                raise ValueError("上传结束边界格式错误")
        elif buf[:2] != CRLF:
            raise ValueError("上传分段边界格式错误")

    # 1) 定位第一个 boundary
    while buf.find(delim) == -1:
        if len(buf) > config.CHUNK_SIZE:
            raise ValueError("上传起始边界无效")
        if not fill():
            raise ValueError("上传起始边界缺失")
    del buf[:buf.find(delim) + len(delim)]

    while True:
        # 2) 判断是结束标记 "--" 还是下一个 part 的 CRLF
        while len(buf) < 2:
            if not fill():
                raise ValueError("上传结束边界不完整")
        if bytes(buf[:2]) == b"--":
            check_part_end()
            return
        if bytes(buf[:2]) != CRLF:
            raise ValueError("上传分段边界格式错误")
        del buf[:2]

        # 3) 读 part 头部
        while buf.find(CRLF + CRLF) == -1:
            if len(buf) > config.CHUNK_SIZE:
                raise ValueError("上传分段头部过大")
            if not fill():
                raise ValueError("上传分段头部不完整")
        hdr_end = buf.find(CRLF + CRLF)
        headers_text = bytes(buf[:hdr_end]).decode("utf-8", errors="ignore")
        del buf[:hdr_end + 4]

        filename = None
        for line in headers_text.split("\r\n"):
            if "filename=" in line:
                m = re.search(r'filename="([^"]*)"', line)
                if m:
                    filename = m.group(1)

        sep = CRLF + delim

        if filename is not None and filename != "":
            # 文件字段：流式落盘到中转目录
            fd, tmp_path = tempfile.mkstemp(prefix="up_", dir=config.SPOOL_DIR)
            try:
                with os.fdopen(fd, "wb") as fh:
                    written, too_big = pump_until(
                        buf, fill, sep, tail_keep, fh.write, limit
                    )
                if too_big:
                    # 超限：消费剩余内容，保证后续文件仍可解析。
                    pump_until(buf, fill, sep, tail_keep, lambda b: None)
                check_part_end()
            except BaseException:
                # 尚未 yield 的文件也必须清理，包括断流、超时和磁盘写入失败。
                os.remove(tmp_path)
                raise
            yield headers_text, "file", (tmp_path, filename, written, too_big)
        else:
            # 普通字段（dir 等）：内容很小，直接累到内存
            val = bytearray()
            _, too_big = pump_until(
                buf, fill, sep, tail_keep, val.extend, config.CLIPBOARD_MAX_TEXT
            )
            if too_big:
                raise ValueError("上传表单字段过大")
            check_part_end()
            yield headers_text, "field", bytes(val)

def save_upload(tmp_path, raw_name, rel_dir):
    """把中转文件搬进共享目录，保留上传时的相对路径结构。

    raw_name 形如 `file.txt`（普通上传）或 `dir/sub/file.txt`（文件夹上传），
    rel_dir 是本次上传的目标根目录。返回落盘后的相对路径，失败返回 None。
    同盘时用 os.replace，是瞬时 rename，不产生额外拷贝。
    """
    rel = paths.clean_rel_path(raw_name)
    if not rel:
        return None
    base_rel = paths.clean_rel_path(rel_dir) or ""
    target_path = paths.safe_join(config.SHARE_DIR, base_rel, *rel.split("/"))
    if target_path is None:
        return None
    target_dir = os.path.dirname(target_path)
    try:
        os.makedirs(target_dir, exist_ok=True)
    except OSError:
        return None
    target_path = paths.unique_path(target_path)
    # mkstemp 默认是 0600；正式发布前开放共享文件读取，避免曲库扫描首次访问被拒绝。
    # 保留中转期间的私有权限，跨盘搬运也会继承这里设置的权限。
    os.chmod(tmp_path, 0o644)
    try:
        os.replace(tmp_path, target_path)
    except OSError as e:
        if e.errno != errno.EXDEV and getattr(e, "winerror", None) != 17:
            raise
        # 跨盘先复制到目标盘临时文件，完成后发布，避免失败覆盖原文件。
        fd, staged = tempfile.mkstemp(prefix="up_", dir=target_dir)
        os.close(fd)
        try:
            shutil.copyfile(tmp_path, staged)
            os.chmod(staged, 0o644)
            os.replace(staged, target_path)
            os.remove(tmp_path)
        finally:
            if os.path.exists(staged):
                os.remove(staged)
    return os.path.relpath(target_path, config.SHARE_DIR).replace(os.sep, "/")

# ---- POST 处理 ----

def api_upload(handler):
    """处理文件上传（multipart/form-data）。"""
    if not upload_slots.acquire(blocking=False):
        handler.close_connection = True
        handler._send_json({"error": "正在处理其他上传，请稍后重试"}, 503)
        return
    try:
        handle_upload(handler)
    finally:
        upload_slots.release()

def handle_upload(handler):
    # 未读完请求体时关闭连接，防止残余数据被解释成下一条请求。
    handler.close_connection = True
    ctype = handler.headers.get("Content-Type", "")
    if "multipart/form-data" not in ctype:
        handler._send_json({"error": "需 multipart 上传"}, 400)
        return

    # 解析 boundary
    boundary = None
    for part in ctype.split(";"):
        part = part.strip()
        if part.startswith("boundary="):
            boundary = part[len("boundary="):].strip('"')
            break
    if not boundary or len(boundary) > 200:
        handler._send_json({"error": "缺少 boundary"}, 400)
        return

    try:
        content_length = int(handler.headers.get("Content-Length", 0))
    except ValueError:
        handler._send_json({"error": "请求长度无效"}, 400)
        return
    if content_length <= 0:
        handler._send_json({"error": "请求体为空"}, 400)
        return

    uploaded = []
    oversize = []
    skipped = []
    tmp_files = []
    rel_dir = ""  # dir 字段可能在前面的 part，需跨 part 保留

    try:
        # 同盘不会重复占用整份文件；跨盘则两边都要能容纳当前请求。
        for directory in (config.SPOOL_DIR, config.SHARE_DIR):
            if shutil.disk_usage(directory).free < content_length + 64 * 1024 * 1024:
                handler._send_json({"error": "磁盘可用空间不足，请清理后重新上传"}, 507)
                return
        for headers_text, kind, value in iter_multipart(handler, boundary, content_length):
            if kind == "field":
                if 'name="dir"' in headers_text:
                    rel_dir = value.decode("utf-8", errors="ignore").strip()
                continue

            tmp_path, filename, size, too_big = value
            tmp_files.append(tmp_path)
            rel_name = paths.clean_rel_path(filename)
            if too_big:
                oversize.append(rel_name or "?")
                continue
            saved = save_upload(tmp_path, filename, rel_dir)
            if saved is None:
                skipped.append(rel_name or "?")
                continue
            tmp_files.remove(tmp_path)
            uploaded.append(saved)
    except socket.timeout:
        handler._send_json({"error": "上传连接连续 10 分钟没有数据，请重新上传"}, 408)
        return
    except ValueError as e:
        handler._send_json({"error": str(e)}, 400)
        return
    except Exception as e:
        handler._send_json({"error": f"上传失败: {e}"}, 500)
        return
    finally:
        for p in tmp_files:
            try:
                os.remove(p)
            except OSError:
                pass

    if not uploaded and oversize:
        handler._send_json(
            {"error": f"文件超过上限 {config.MAX_UPLOAD_MB}MB：{', '.join(oversize[:5])}"}, 413
        )
        return

    resp = {
        "uploaded": uploaded[:500],
        "count": len(uploaded),
        "dir": paths.clean_rel_path(rel_dir) or "",
    }
    if len(uploaded) > 500:
        resp["truncated"] = True
    if oversize:
        resp["oversize"] = oversize[:50]
    if skipped:
        resp["skipped"] = skipped[:50]
    handler._send_json(resp)

