"""运行辅助：本机地址、大小格式化与数据目录清理。"""
import os
import re
import socket
import subprocess
import sys

from . import config


def get_local_ip():
    """获取本机局域网 IP，优先返回真实物理网卡 IP，跳过 VPN/虚拟网卡。"""
    # 虚拟/回环网卡前缀，这些 IP 不是真实局域网地址
    # 127.x = 回环; 169.254.x = 未获取 DHCP; 198.18.x = 性能测试/VPN 虚拟网卡
    virtual_prefixes = ("127.", "169.254.", "198.18.")
    try:
        if sys.platform == "win32":
            out = subprocess.run(
                ["ipconfig"], capture_output=True, timeout=3
            ).stdout.decode("gbk", errors="ignore")
            ips = re.findall(r"IPv4[^\d]*([\d.]+)", out)
        elif sys.platform == "darwin":
            # macOS 没有 ip 命令，用 ifconfig（只取 inet，排除 inet6）
            out = subprocess.run(
                ["ifconfig"], capture_output=True, timeout=3
            ).stdout.decode(errors="ignore")
            ips = re.findall(r"inet (\d+\.\d+\.\d+\.\d+)", out)
        else:
            out = subprocess.run(
                ["ip", "-4", "addr"], capture_output=True, timeout=3
            ).stdout.decode(errors="ignore")
            ips = re.findall(r"inet ([\d.]+)", out)
        lan_ips = [ip for ip in ips if not ip.startswith(virtual_prefixes)]
        if lan_ips:
            return lan_ips[0]
        if ips:
            return ips[0]
    except Exception:
        pass
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


def human_size(size):
    """把字节数转成人类可读大小。"""
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if abs(size) < 1024.0:
            return f"{size:.1f} {unit}" if unit != "B" else f"{size} {unit}"
        size /= 1024.0
    return f"{size:.1f} PB"


def ensure_data_dirs():
    os.makedirs(config.DATA_DIR, exist_ok=True)
    os.makedirs(config.CLIPBOARD_FILES_DIR, exist_ok=True)
    os.makedirs(config.SPOOL_DIR, exist_ok=True)


def cleanup_spool():
    """清理上次遗留的上传中转临时文件（进程异常退出时可能残留）。"""
    try:
        for name in os.listdir(config.SPOOL_DIR):
            try:
                os.remove(os.path.join(config.SPOOL_DIR, name))
            except OSError:
                pass
    except OSError:
        pass
