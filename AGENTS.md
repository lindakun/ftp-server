# AGENTS.md

## 项目

局域网文件共享服务，Python 3 实现：

- 网页版：`fileshare/web/`（服务端）+ `web/`（前端静态资源）
- FTP 版：`fileshare/ftp/server.py`，依赖 `pyftpdlib`
- 剪切板：`fileshare/clipboard/`（`service.py`、`sync.py`、`backup.py`），支持单机、双活、多节点及 NAS 主服务 + Windows 入口
- 公共模块：`fileshare/config.py`、`fileshare/paths.py`、`fileshare/utils.py`
- 根目录 `http_server.py`、`ftp_server.py`、`clipboard_backup.py` 为兼容入口，保持外部命令与部署脚本可用

## 常用命令

```bash
python3 http_server.py          # 启动网页版
python3 ftp_server.py           # 启动 FTP
python3 tests/_test_http.py     # 先启动服务再运行
python3 -m unittest tests.test_clipboard_dual tests.test_clipboard_multi \
  tests.test_clipboard_primary tests.test_upload_integrity tests.test_upload_permissions -v
```

## 开发约定

- 修改后运行相关测试；新增行为补集成测试，禁用 Mock
- 配置通过环境变量或 `server.env`（可用 `FILESHARE_CONFIG` 指定），密钥不写入代码或 Git
- 网页版后端保持标准库实现，不引入第三方依赖；前端为原生静态文件，无构建步骤
- 上传保持原子发布：失败不发布残缺文件并清理中转；路径须清洗在 `SHARE_DIR` 内
- 剪切板同步改动须保持版本、删除标记与 SQLite 事务语义，不破坏多节点兼容
- 前端静态资源由服务端安全提供，新增文件放 `web/` 下并在 `web/index.html` 引用
- 只改需求相关代码，遵循现有风格

## 运行时与敏感文件

不入库，不要提交或删除：`data/`、`shared/*`、`server.env`、`deploy/nodes.local.md`、`deploy/*.local.*`、`.workbuddy/`、`logs/`、`.venv/`

## 部署

- 先本地 commit 并 push，再登录服务器 `git pull` 或执行 `sudo bash /opt/fileshare/deploy/install_remote.sh`，禁止直接同步代码
- 服务只绑 `127.0.0.1`，经 SSH 隧道访问，不开放公网
- 部署后验证版本、服务状态与监听端口、实际请求；细节见 `README.md`
