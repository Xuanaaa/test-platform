# TestHub — AI 测试交付产物与效能度量平台

> **技术架构**：后端 `Python 3.12 + FastAPI + SQLAlchemy 2.0 + MySQL 8.0` ｜ 前端 `React 18 + Vite 5 + TypeScript + Ant Design 6`
>
> **平台定位**：
> - **交付产物挂载与 Review 中心**：集中接收外部 AI Agent 平台、UI 自动化 SDK（Playwright / Midscene / Allure 3）及 CI 推送的交付产物（测试点与功能用例脑图、测试方案、UI 自动化报告等），提供脑图纯预览（**无底部评审按钮、保留右侧原文证据溯源与完整 Markdown 高亮定位**）及 UI 自动化 **75% 宽度回放抽屉**。
> - **过程数据采集与指标度量**：提供标准化 OpenAPI（`/api/v1/ingest/*`）供外部 Agent / SDK / CI 上报产物与过程埋点，支持可配置指标口径与质量效能大盘。
> - **明确边界**：配置中心使用独立的管理、接入、同步和运行凭据。其他原有模块没有统一用户权限体系，Agent 的运行和对话由外部平台承载。

---

## 一、快速启动

### 1. 启动 MySQL 8.0
```bash
docker compose up -d mysql
```
*(若已有独立 MySQL 8.0，直接执行 `backend/sql/schema.sql` 并在 `backend/.env` 配置 `DATABASE_URL` 即可。)*

### 2. 启动后端（FastAPI）
```bash
cd backend
cp .env.example .env
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```
启动后访问 Swagger OpenAPI 文档：`http://127.0.0.1:8000/docs`

### 3. 启动前端（React 18 + Vite 5 + Ant Design 6）
```bash
cd frontend
npm install
npm run dev
```
启动后访问前端页面：`http://127.0.0.1:5173`

---

## 二、外部 Agent / SDK / CI 核心上报接口

| 接口 | 用途 |
| :--- | :--- |
| `POST /api/v1/ingest/knowledge-docs` | 上报需求原文 Markdown，后端自动按标题与段落切分 `tp_knowledge_block` 返回锚点 `block_key` |
| `POST /api/v1/ingest/mindmap-bundle` | 一次性上报测试点树 + 功能用例 + 原文证据引用，自动生成脑图交付产物 |
| `POST /api/v1/ingest/artifacts` | 上报通用交付产物（测试方案 Markdown、测试数据 JSON、验收总结等） |
| `POST /api/v1/ingest/ui-runs` | 接收 UI 自动化 SDK / GitLab CI 回调的执行批次、用例明细与 Allure 3 静态报告 URL |
| `POST /api/v1/ingest/telemetry/events` | 单条或批量上报过程埋点事件（按 `event_id` 幂等去重） |

## 三、配置中心和产品接入

在“项目配置 → 环境变量”中维护全平台和单项目变量。每条可覆盖全部环境，也可以让多个指定环境共用一个值，或按环境分别维护。支持可见、掩码、掩码并隐藏、受保护、展开引用、文件类型和运行时必填。

首次启用时，在已安装依赖的后端虚拟环境中运行以下命令。

```bash
cd backend
python -m app.config_keys init
```

生产使用 HTTPS。仅本机联调可在后端设置 `CONFIG_ALLOW_LOCAL_HTTP=true`，通过回环地址访问。使用生成的 `private/admin.token` 在设置页解锁。已有旧变量的实例升级前需备份并执行离线迁移，旧明文接口已下线。

- [配置维护、旧数据迁移、权限和加密接口](docs/configuration.md)
- [可分发的接入 Skill](.agents/skills/test-platform/SKILL.md) 和 [产品接入清单](examples/config/onboard.json)
- [GitLab CI 作业](examples/config/gitlab-ci.yml) 和 [容器入口](examples/config/Dockerfile)
