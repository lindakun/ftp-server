"""共享目录与上传路径的安全拼接和清洗。"""
import os
import re


def safe_join(base, *paths):
    """安全拼接路径，防止路径穿越（../ 攻击），返回绝对路径或 None。"""
    base = os.path.abspath(base)
    target = os.path.abspath(os.path.join(base, *paths))
    if target == base or target.startswith(base + os.sep):
        return target
    return None


def clean_rel_path(raw):
    """清洗上传文件携带的相对路径，返回 `a/b/c.txt` 形式的安全相对路径。

    兼容三种来源：
      - 普通上传：只有文件名
      - 文件夹上传（webkitdirectory / webkitRelativePath）：a/b/c.txt
      - 拖拽目录或 Windows 来源：a\\b\\c.txt、C:\\x\\y.txt

    丢弃空段、`.`、`..` 与控制字符，因此 `../../etc/passwd` 会被压成 `etc/passwd`，
    永远逃不出共享根目录。返回 None 表示没有可用路径。
    """
    if not raw:
        return None
    s = raw.replace("\\", "/")
    if re.match(r"^[A-Za-z]:", s):  # 去掉 Windows 盘符
        s = s[2:]
    parts = []
    for seg in s.split("/"):
        # 去掉控制字符与路径分隔符本身
        seg = "".join(ch for ch in seg if ch >= " " and ch not in "/\\")
        seg = seg.strip()
        if not seg or seg in (".", ".."):
            continue
        parts.append(seg)
    return "/".join(parts) if parts else None


def unique_path(path):
    """目标路径若已被同名目录占用，追加后缀避让，避免覆盖失败。"""
    if not os.path.isdir(path):
        return path
    d = os.path.dirname(path)
    stem, ext = os.path.splitext(os.path.basename(path))
    for i in range(1, 100):
        cand = os.path.join(d, f"{stem} (文件{i}){ext}")
        if not os.path.exists(cand):
            return cand
    return path
