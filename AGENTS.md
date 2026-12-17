# AGENTS.md

## 项目

局域网文件共享服务：

- 网页版 `http_server.py` + `web/index.html`：Python 3 标准库，零第三方依赖
- FTP 版 `ftp_server.py`：依赖 `pyftpdlib`
- 共享剪切板支持单机、双活、多节点（SQLite `data/clipboard_sync.sqlite3`）及 NAS 主服务 + Windows 入口
- Linux 部署脚本与单元位于 `deploy/`

## 常用命令

```bash
python3 http_server.py          # 启动网页版
python3 ftp_server.py           # 启动 FTP
python3 _test_http.py           # 先启动服务再运行
python3 -m unittest test_clipboard_dual test_clipboard_multi test_clipboard_primary \
  test_upload_integrity test_upload_permissions -v
```

## 开发约定

- 修改后运行相关测试；新增行为补集成测试，禁用 Mock
- 配置通过环境变量或 `server.env`（可用 `FILESHARE_CONFIG` 指定），密钥不写入代码或 Git
- 网页版保持标准库实现，不引入第三方依赖
- 上传保持原子发布：失败不发布残缺文件并清理中转；路径须清洗在 `SHARE_DIR` 内
- 剪切板同步改动须保持版本、删除标记与 SQLite 事务语义，不破坏多节点兼容
- 只改需求相关代码，遵循现有风格

## 运行时与敏感文件

不入库，不要提交或删除：`data/`、`shared/*`、`server.env`、`deploy/nodes.local.md`、`deploy/*.local.*`、`.workbuddy/`、`logs/`、`.venv/`

## 部署

- 先本地 commit 并 push，再登录服务器 `git pull` 或执行 `sudo bash /opt/fileshare/deploy/install_remote.sh`，禁止直接同步代码
- 服务只绑 `127.0.0.1`，经 SSH 隧道访问，不开放公网
- 部署后验证版本、服务状态与监听端口、实际请求；细节见 `README.md`
