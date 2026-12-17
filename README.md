# 局域网文件共享服务器

- **网页版（推荐）**：浏览器打开，拖拽上传，Python 标准库，零第三方依赖
- **FTP 版**：匿名 FTP，依赖 pyftpdlib

网页版另含**共享剪切板**，用于多设备传文字和截图。

## 快速启动（Windows）

双击 `start.bat`，选 `1` 网页版（:8080）、`2` FTP（:21）或 `3` 全部，访问 `http://<本机IP>:8080`。`stop.bat` 按端口停止。

## 代码结构

```text
http_server.py 等根目录脚本   兼容入口
fileshare/    config、paths、utils、clipboard/、web/、ftp/
web/          前端静态资源（index.html、styles.css、js/）
deploy/       部署脚本与 systemd 单元
tests/        测试脚本
```

## 上传与剪切板

- 工具栏：上传文件（多选）、上传文件夹（保留目录结构）、新建文件夹；「上传到 `/xxx`」可改目标目录；支持拖拽
- 大文件夹分批（每批 ≤20 文件或 32MB），显示进度；单文件默认上限 4GiB，>32MB 独立发送不切片；断网/超时最多重试两次，无断点续传；连续 10 分钟无数据才超时
- 服务端 64KB 分块落盘，最多并发两个上传；上传前检查空间并保留 ≥64MB 余量；失败不发布残缺文件
- 空文件夹不上传；同名文件覆盖，被同名目录占用时改名 `xxx (文件1).ext`；超限文件跳过并提示；路径经清洗，`../`、绝对路径、`C:\` 压平到共享目录内
- 剪切板：发文字点「发布」；图片 `Ctrl+V` 或拖拽；按文字搜索高亮；「编辑」就地修改，`Ctrl+Enter` 保存、`Esc` 取消，带「已编辑」标记；最新在前，可单条删除或清空；存储 `data/clipboard.json` 与 `clipboard_files/`

## 局域网访问

| 客户端 | 用法 |
|--------|------|
| 浏览器（网页版） | `http://<服务器IP>:8080` |
| 浏览器 / 资源管理器（FTP） | `ftp://<服务器IP>:21`，可拖拽 |
| FileZilla 等 | IP、端口 21、匿名登录 |
| 命令行 | `ftp <服务器IP>`，用户名 anonymous |

文件位于 `shared/`。

### 剪切板多节点与双活

- **双活**：两台各存完整剪切板，离线可读写，恢复后双向补齐；普通文件不同步，无自动切换
- 数据存于 `data/clipboard_sync.sqlite3`（版本、确认、删除标记），约每 2 秒同步；并发编辑按版本号与节点名定序，删除优先且永久生效
- **多节点**：唯一 `CLIPBOARD_NODE_ID`、同一同步密钥与相同限制；`CLIPBOARD_PEERS` 为节点名到地址 JSON（如 `{"nas":"http://<IP>:8080"}`），建议两两互通；旧 `CLIPBOARD_PEER_URL` 仍支持双节点
- **NAS 主服务 + Windows 入口**：Windows 剪切板操作转发到 NAS，普通文件各自 `SHARE_DIR`，NAS 不可达返回 503；配置存 `server.env`（不入 Git），可用 `FILESHARE_CONFIG` 指定

启用/迁移前备份并停服；Git 更新后两台用不同节点名与同一 `CLIPBOARD_SYNC_TOKEN`：

```bash
# NAS（管理员权限）
sudo --preserve-env=CLIPBOARD_SYNC_TOKEN python3 /opt/fileshare-lan/deploy/configure_dual.py \
  --node <节点名> --peer http://<Windows_IP>:<端口>
sudo systemctl restart fileshare-lan
```

```powershell
# Windows
.venv\Scripts\python.exe deploy\configure_dual.py --node <节点名> --peer http://<NAS_IP>:<端口>
Start-ScheduledTask -TaskName FileShareWeb
```

端口以实际配置为准，用 `ss -tlnp` / `netstat -ano | findstr LISTENING` 确认；多节点用 `--peers`，`--http-port` 可改端口并更新对端与隧道 `--local-port`。单机加入集群前停服备份，可加 `--rekey-legacy`（仅限未建同步库的节点）；恢复多活数据须保留 SQLite 版本与删除标记。

**备份与恢复**：`GET /api/clipboard/backup`（Bearer `CLIPBOARD_BACKUP_TOKEN`，未配置或错误返回 403）生成含 JSON、图片与 SQLite 快照的 ZIP，失败不覆盖旧备份。NAS 每天北京时间 03:10 保留 14 份，Windows 开机及每小时保留 24 份（`<data-root>/backups`、`data/backups`）；手动 `python3 clipboard_backup.py --url http://<NAS_IP>:<端口> --output /path/to/backups --keep 14`。恢复：停主服务，解压备份到 `DATA_DIR`（先另存当前数据）后重启；整体回滚须两台停服后恢复同一完整备份。

**安装服务**（管理员权限，密钥从 `CLIPBOARD_BACKUP_TOKEN` 读取）：

```bash
# NAS
sudo --preserve-env=CLIPBOARD_BACKUP_TOKEN python3 /opt/fileshare-lan/deploy/install_lan.py \
  primary --host <NAS_IP> --port <端口> --user <有读写权限的用户> --data-root <数据盘路径>
```

```powershell
# Windows
.venv\Scripts\python.exe deploy\install_lan.py gateway --host 0.0.0.0 --port <入口端口> `
  --primary-url http://<NAS_IP>:<端口>
```

安装器创建配置、数据目录与服务定义，不改写代码；已有 `server.env` 时停止。服务名：`fileshare-lan`（备份 `fileshare-lan-backup.timer`）、`FileShareWeb`、`FileShareClipboardBackup`。云端隧道用 `deploy/clipboard_tunnel.py --install`（`--known-host` 须为云端可信公钥，NAS 用 `--local-host <NAS_IP>`），授权公钥后启动对应服务；云端备份用 `deploy/fileshare-backup.service`/`.timer`（`/var/lib/fileshare/backups`，北京时间 03:20 后保留 14 份）。

```bash
python3 -m unittest tests.test_clipboard_dual tests.test_clipboard_multi tests.test_clipboard_primary \
  tests.test_upload_integrity tests.test_upload_permissions -v
```

## 部署到 Linux（SSH 隧道，不开公网）

服务只绑 `127.0.0.1`，经 SSH 隧道访问；网页版仅需系统 Python 3。

```bash
sudo install -d -m 0755 -o $USER -g $USER /opt/fileshare
git clone https://github.com/lindakun/ftp-server.git /opt/fileshare
sudo bash /opt/fileshare/deploy/install_remote.sh
```

脚本创建用户 `fileshare`、`/var/lib/fileshare/{shared,data}`、`/etc/fileshare/env`、`fileshare.service` 并启动；重复执行安全，保留自定义配置，旧上限 `2048` 升级为 `4096`。

```bash
sudo systemctl restart fileshare          # 重启
journalctl -u fileshare -f                # 日志
sudo systemctl stop fileshare             # 停止
sudo systemctl disable --now fileshare    # 卸载
sudo bash /opt/fileshare/deploy/install_remote.sh   # 更新（git pull 并重启）
```

服务端只 `pull`，不要手改文件。其他节点：已有仓库 + systemd 用 `git -C <代码目录> pull --ff-only && sudo systemctl restart <服务名>`；Windows 计划任务用 `git -C <代码目录> pull --ff-only` 后重启 `FileShareWeb` 任务。代码目录应归执行 `git pull` 的用户所有，否则报 `dubious ownership`：`sudo chown -R <登录用户>:<主组> <代码目录>` 并 `git -C <代码目录> config --global --add safe.directory <代码目录>`。部署后验证：

```bash
git -C <代码目录> log --oneline -1                    # 版本
systemctl is-active <服务名>; ss -tlnp | grep <端口>   # 服务与监听
curl -s -o /dev/null -w "%{http_code}\n" http://<绑定地址>:<端口>/
```

绑定地址可能为局域网 IP，探测 `127.0.0.1` 返回 000 不代表异常。验证公网不可达需带对照组（已知开放端口通、目标端口不通）。SSH 隧道在 `~/.ssh/config` 对应主机加 `LocalForward 18080 127.0.0.1:18080` 与 `ExitOnForwardFailure yes`，或 `ssh -N -L 18080:127.0.0.1:18080 myserver`。

## 环境变量

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `HTTP_HOST` | `0.0.0.0` | 监听地址，`127.0.0.1` 仅本机 |
| `HTTP_PORT` | `8080` | 端口 |
| `SHARE_DIR` | `<项目目录>/shared` | 共享目录 |
| `DATA_DIR` | `<项目目录>/data` | 剪贴板与中转 |
| `MAX_UPLOAD_MB` | `4096` | 单文件上限，`0` 不限 |
| `CLIPBOARD_MAX_IMAGE_MB` | `20` | 单张图片上限 |
| `CLIPBOARD_MAX_ENTRIES` | `200` | 保留条数 |
| `CLIPBOARD_PRIMARY_URL` | 空 | 主服务地址，空则本地 |
| `CLIPBOARD_BACKUP_TOKEN` | 空 | 备份密钥，空则禁用备份 |
| `FILESHARE_CONFIG` | `<项目目录>/server.env` | 配置文件路径 |
| `CLIPBOARD_NODE_ID` | 空 | 双活节点唯一名称 |
| `CLIPBOARD_PEER_URL` | 空 | 双活对端地址 |
| `CLIPBOARD_PEERS` | 空 | 多节点映射 JSON（优先于旧配置） |
| `CLIPBOARD_SYNC_TOKEN` | 空 | 同步专用密钥 |
| `TZ` | 系统时区 | 设 `Asia/Shanghai` 修正时间 |

## 自测

启动服务器后运行 `python3 tests/_test_http.py`（Windows 用 `.venv\Scripts\python.exe tests/_test_http.py`）。

## 开机自启（Windows）

双击 `install_service.bat` 安装（UAC 确认）：开机自启、后台运行（`pythonw.exe`）、崩溃自动重启（1 分钟，最多 999 次）、日志 `logs/server.log`。默认网页版，同时装 FTP：`.venv\Scripts\python.exe install_service.py all`；卸载双击 `uninstall_service.bat`。管理命令：`schtasks /run|end /tn FileShareWeb`、`schtasks /query /tn FileShareWeb /v`。

## 修改配置（FTP 版）

`fileshare/ftp/server.py` 顶部配置区：`PORT`（默认 21）、`ANON_PERM`（权限字母 `e/l/r/a/M/m/w/d/f/T` 依次为切目录/列目录/下载/追加/改权限/建目录/上传/删除/重命名/改时间，去掉 `w` 禁上传）、`MAX_CONS`/`MAX_CONS_PER_IP`、`PASV_PORT_START`/`PASV_PORT_END`。

## 常见问题

- **局域网连不上（Windows）**：同一局域网、服务运行、IP 正确、防火墙放行 8080（FTP 另需 21 与 60000-60100）。
- **部署后打不开**：隧道开启、`systemctl is-active fileshare` 为 active、`curl 127.0.0.1:18080` 有响应。
- **能连上但传文件失败**：网页版查 `MAX_UPLOAD_MB`；FTP 查被动端口 60000-60100。
- **大文件失败 / 服务重启**：Linux `MemoryMax=256M` 超限会被停止；检查上限、磁盘与日志；断网最多重试两次。
- **密码访问**：网页版无鉴权，默认只绑 `127.0.0.1` 走 SSH 隧道；FTP 可在 `authorizer.add_anonymous(...)` 后加 `authorizer.add_user("用户名", "密码", SHARE_DIR, perm="elradfmwMT")`。
