# AI 客服产品说明书问答

本项目是一个本地运行的 AI 客服 MVP。管理员导入产品说明书后，后端会把说明书内容写入向量库；客户咨询时，AI 会在全部已导入产品资料中检索相关信息并调用通义千问生成回答。

## 功能

- 静态前端：`HTML + CSS + JS`，无构建步骤。
- 后端：`FastAPI + LangChain + Chroma`。
- 模型：阿里云 DashScope 通义千问。
- 支持上传：`PDF / TXT / MD / DOCX / PNG / JPG / JPEG / WEBP`。
- 左侧导航分为 `对话` 和 `说明书管理`，默认进入对话。
- 对话：面向客户咨询，不绑定某一本说明书，基于全局向量库回答产品问题。
- 说明书管理：上传、索引、刷新、下载和删除产品说明书。
- 上传的说明书全局共享，用于生成产品信息向量库。
- 上传成功后保留原始文件，可从说明书列表下载；删除说明书会同步删除原文件和向量数据。
- 上传前会校验文件大小、PDF 页数、可读文本、说明书特征和高风险提示词攻击内容，拒绝时返回明确原因。
- 匿名会话：使用浏览器 cookie 保存 `session_id`，只用于隔离浏览器本地聊天历史。
- 聊天历史：仅保存在浏览器 `localStorage`。
- 来源展示：前端可开关回答来源片段。

## Ubuntu 开发环境

以下命令以 Ubuntu 22.04/24.04 的 bash 环境为准。

### 1. 安装系统依赖

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip curl
curl -LsSf https://astral.sh/uv/install.sh | sh
source "$HOME/.local/bin/env"
```

如果已经安装过 `uv`，只需要确认版本：

```bash
uv --version
```

### 2. 初始化项目

```bash
uv sync
cp .env.example .env
```

编辑 `.env`，填入：

```env
DASHSCOPE_API_KEY=你的_DashScope_API_Key
```

可选配置：

```env
DASHSCOPE_VISION_MODEL=qwen-vl-plus
MAX_MANUAL_FILE_MB=20
MAX_IMAGE_FILE_MB=10
MAX_PDF_PAGES=100
MIN_MANUAL_TEXT_CHARS=80
MAX_MANUAL_TEXT_CHARS=500000
```

启动服务：

```bash
uv run uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

打开：

```text
http://127.0.0.1:8000
```

## 测试

```bash
uv run pytest
```

测试会使用临时目录和假向量服务，不需要真实 DashScope API Key。

## Ubuntu 简单部署

以下示例假设项目放在 `/opt/ai-demo`，服务用户为 `ai-demo`，对外监听 `0.0.0.0:8000`。如果只在本机反向代理后访问，可以把 `APP_HOST` 保持为 `127.0.0.1`。

```bash
sudo useradd --system --create-home --shell /usr/sbin/nologin ai-demo
sudo mkdir -p /opt/ai-demo
sudo chown -R ai-demo:ai-demo /opt/ai-demo
```

将项目文件放入 `/opt/ai-demo` 后：

```bash
cd /opt/ai-demo
sudo -u ai-demo uv sync --frozen
sudo -u ai-demo cp .env.example .env
sudo -u ai-demo nano .env
```

部署 systemd 服务：

```bash
sudo cp deploy/ai-demo.service /etc/systemd/system/ai-demo.service
sudo systemctl daemon-reload
sudo systemctl enable --now ai-demo
sudo systemctl status ai-demo
```

查看日志：

```bash
journalctl -u ai-demo -f
```

## Docker Compose 部署

这是推荐的容器化部署方式。它会把上传文件、向量库和日志都持久化到宿主机 `./data`。

### 1. 准备环境

```bash
cp .env.example .env
```

编辑 `.env`，至少填入：

```env
DASHSCOPE_API_KEY=你的_DashScope_API_Key
```

### 2. 启动

```bash
docker compose up --build -d
```

### 3. 访问

```text
http://127.0.0.1:8000
```

### 4. 数据持久化

- 上传原文件保存在 `./data/uploads`
- 向量库保存在 `./data/chroma`
- 日志保存在 `./data/logs/app.log`
- 文档目录保存在 `./data/documents.json`

### 5. 常用命令

```bash
docker compose logs -f
docker compose down
docker compose down -v
```
