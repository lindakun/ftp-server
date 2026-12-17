"""网页版服务启动与剪切板集群初始化。"""
from datetime import datetime
import json
import os
import sys
from http.server import ThreadingHTTPServer

from .. import config, utils
from ..clipboard import service
from ..clipboard.sync import ClipboardCluster, ClipboardStore, peer_config
from .handler import FileHandler


def main():
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except Exception:
        pass

    if sys.executable.endswith("pythonw.exe"):
        log_dir = os.path.join(config.BASE_DIR, "logs")
        os.makedirs(log_dir, exist_ok=True)
        log_file = open(os.path.join(log_dir, "server.log"), "a", encoding="utf-8", buffering=1)
        sys.stdout = log_file
        sys.stderr = log_file
        print(f"\n{'='*52}\n[{datetime.now()}] 服务启动（后台模式）\n{'='*52}")

    os.makedirs(config.SHARE_DIR, exist_ok=True)
    os.makedirs(config.WEB_DIR, exist_ok=True)
    utils.ensure_data_dirs()
    utils.cleanup_spool()

    if config.CLIPBOARD_NODE_ID:
        if config.CLIPBOARD_PRIMARY_URL:
            raise ValueError("双活节点不能同时配置主服务转发")
        peers = peer_config(config.CLIPBOARD_NODE_ID,
                            json.loads(config.CLIPBOARD_PEERS) if config.CLIPBOARD_PEERS else None,
                            config.CLIPBOARD_PEER_URL)
        service.clipboard_store = ClipboardStore(
            config.DATA_DIR, config.CLIPBOARD_NODE_ID, config.CLIPBOARD_MAX_ENTRIES, service.ext_from_mime
        )
        service.clipboard_sync = ClipboardCluster(
            service.clipboard_store, peers, config.CLIPBOARD_SYNC_TOKEN,
            service.clipboard_lock, config.CLIPBOARD_MAX_IMAGE, legacy=not config.CLIPBOARD_PEERS
        )

    server = ThreadingHTTPServer((config.HOST, config.PORT), FileHandler)
    if service.clipboard_sync:
        service.clipboard_sync.start()

    ip = utils.get_local_ip()
    loopback_only = config.HOST in ("127.0.0.1", "localhost", "::1")
    print("=" * 52)
    print("  HTTP 文件共享服务器已启动（网页版）")
    print("=" * 52)
    print(f"  监听地址   : {config.HOST}:{config.PORT}" + ("（仅本机，未开公网）" if loopback_only else ""))
    print(f"  共享目录   : {config.SHARE_DIR}")
    print(f"  数据目录   : {config.DATA_DIR}")
    print(f"  上传上限   : {str(config.MAX_UPLOAD_MB) + ' MB' if config.MAX_UPLOAD_MB else '不限'}")
    print(f"  权限       : 上传 + 下载 + 删除")
    print("=" * 52)
    if loopback_only:
        print("  已绑定回环地址，需通过 SSH 隧道访问。本机执行：")
        print(f"    ssh -N -L {config.PORT}:127.0.0.1:{config.PORT} <你的服务器别名>")
        print(f"  然后浏览器打开 http://127.0.0.1:{config.PORT}")
    else:
        print("  同一局域网内的设备用浏览器打开：")
        print(f"    http://{ip}:{config.PORT}")
    print("-" * 52)
    print("  按 Ctrl+C 停止服务器")
    print()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务器已停止，拜拜~")
        server.shutdown()
