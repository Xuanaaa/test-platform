---
name: e2e-project-init
description: >-
  新产品线 UI 自动化仓库一站式初始化 SOP 总控技能。覆盖需求信息确认、在 Test Platform（TestHub）
  自动创建产品项目并关联仓库、拉取 @company/e2e-sdk 并搭建五层目录架构、配置自动化代码与报告自动上报链路、
  编写首批冒烟用例、执行门禁与端到端上报验收及 GitLab CI 接入。用户要新建、初始化或接入 UI 自动化项目时优先使用。
---

# UI 自动化项目初始化总控 SOP（`e2e-project-init`）

本技能是新仓库接入统一 UI 自动化体系（`@company/e2e-sdk` + **Test Platform / TestHub**）的唯一总控入口。按以下 6 个阶段顺序执行，即可让新仓库一步具备“规范五层架构 + 双引擎用例编写能力 + Test Platform 项目自动创建关联 + 自动化执行/报告/用例目录自动上报”的完整闭环。

> **安全与工程红线（全程不可违背）**
> 1. 平台服务地址 `TP_URL` 与令牌 `TP_TOKEN_FILE` 必须来自可信运行环境，严禁写入 `.test-platform.json`、`onboarding.json`、代码或日志；远程地址必须为 HTTPS（仅本机回环联调允许 HTTP）。
> 2. `.test-platform.json` 仅包含公开的 `project_key` 与 `project_id`（可提交入 Git）；`.env`、`.env.tp-state` 与 `artifacts/` 严禁提交。
> 3. 密码类变量在 Test Platform 中默认设为 `masked_and_hidden`（保存后不可查看），生产凭据开启 `protected`。
> 4. `specs/` 严禁直接导入 `@playwright/test`，必须从 `@company/e2e-sdk/playwright` 导入 `test / expect / step / tagCase`，提交前必须通过 `e2e-lint --strict`。

---

## 阶段 0：确认初始化最小输入清单

在开始操作前，先与用户确认以下信息（已有 Git 仓库时可自动推断默认值，缺项再简短追问）：

| 字段 | 说明 | 示例 |
| :--- | :--- | :--- |
| `project_key` | Test Platform 稳定项目标识（`[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}`） | `mall-trade` |
| `project_name` | Test Platform 展示用产品项目名称 | `商城交易中心` |
| `repo_key` | 本自动化 Git 仓库标识（默认仓库目录名） | `mall-trade-e2e` |
| `git_url` / `branch` | 仓库 Git 地址与默认分支 | `https://gitlab.example.com/qa/mall-trade-e2e.git` / `main` |
| `engine` | 自动化引擎选型：`playwright`、`midscene-yaml` 或双引擎 `dual` | `dual` |
| `environments` | 目标测试环境名（标准：`dev`、`test`、`staging`、`prod`） | `test`、`staging` |
| `owner` | 默认用例责任人 / 团队标识 | `qa-commerce` |
| 必填环境变量清单 | 仅键名、环境、可见性、保护属性与负责人（**不含明文值**） | `BASE_URL`、`E2E_USER`、`E2E_PASSWORD` |

---

## 阶段 1：拉取 SDK 并初始化五层仓库架构

在目标产品自动化仓库根目录执行：

1. **安装依赖**（若使用 Midscene YAML，再追加 `@midscene/test`、`@midscene/web`）：
   ```bash
   pnpm add @company/e2e-sdk
   pnpm add -D @playwright/test zod
   # 若需安装浏览器内核：
   npx playwright install chromium
   ```
2. **执行脚手架一键初始化五层目录与标准配置文件**：
   ```bash
   npx e2e-init . \
     --project-key <project_key> \
     --project-name "<project_name>" \
     --repo-key <repo_key>
   ```
   脚手架自动创建（已存在文件不覆盖）：
   - **五层目录**：`cases/`（Midscene YAML）、`specs/`（Playwright）、`contexts/`（含 `global.md`）、`nodes/`（产品线复用 Node）、`artifacts/`（产物层）
   - **规范与门禁**：`eslint.config.mjs`、`playwright.config.ts`、`midscene.config.ts`、`.gitignore`（已忽略 `artifacts/`、`.env`、`.env.tp-state`）
   - **接入清单模板**：`onboarding.json`（无明文秘密）、`.env.example`（仅键名与非敏感默认值）、`package.json` 标准脚本（`lint` / `test:pw` / `catalog` / `catalog:upload` / `report` / `ci`）
3. **分发仓库规范与配套 Skills**：确保目标仓库具备 `AGENTS.md`、`.agents/rules/` 及配套技能目录（`test-platform`、`e2e-playwright-authoring`、`e2e-yaml-authoring`、`e2e-report-and-platform`）。

> 存量 Playwright / Midscene 仓库迁移可额外参照 `e2e-sdk-onboarding` 技能中的迁移检查清单逐项归位。

---

## 阶段 2：在 Test Platform 自动创建产品项目并关联仓库

使用 `test-platform` 技能提供的 `tp` CLI（若未全局安装，先执行 `python -m pip install <test-platform>/scripts` 或用 `python <scripts>/tp.py` 代替）。全程从可信环境读取 `TP_URL`：

```bash
export TP_URL=https://testhub.example.com
```

1. **先探测远端是否已有同名项目**（防止大小写冲突或误覆盖已有绑定）：
   ```bash
   tp lookup <project_key>
   ```
   - 若已存在且确认复用：直接绑定本地并登记仓库（见步骤 2c）。
   - 若返回 404 且已获准接入：按是否有接入令牌 `TP_TOKEN_FILE` 二选一。

2. **创建项目 + 生成 `.test-platform.json` + 关联自动化仓库**：
   - **路径 A（推荐，含配置中心必填变量初始化，需可信 `TP_TOKEN_FILE`）**：
     核对并更新仓库根目录的 `onboarding.json`（只写键名与属性，不写密码明文），执行：
     ```bash
     export TP_TOKEN_FILE=/run/secrets/testhub-provision
     tp onboard onboarding.json --bind \
       --repo-key <repo_key> \
       --git-url <git_url> \
       --branch <branch>
     ```
     该命令在同一流程内完成：原子创建产品项目 + 声明必填变量 + 生成 `.test-platform.json` + 登记自动化仓库到「项目配置 → 自动化仓库配置」。
     核对输出的 `project_id`、`added`、`skipped`、`missing` 及 `repo.repo_id`，仅提醒用户前往 Test Platform 环境变量页补填 `missing` 中的敏感值。
   - **路径 B（仅创建/关联项目元数据与自动化仓库，暂不初始化加密变量）**：
     ```bash
     tp register-project <project_key> \
       --name "<project_name>" \
       --description "<项目简介>" \
       --bind \
       --repo-key <repo_key> \
       --git-url <git_url> \
       --branch <branch>
     ```
   - **路径 C（项目已存在，仅补绑定本地与登记新仓库）**：
     ```bash
     tp lookup <project_key> --bind
     tp register-repo <repo_key> --git-url <git_url> --branch <branch>
     ```

3. **确认本地绑定文件合规**：检查 `.test-platform.json` 仅包含 `project_key` 与 `project_id` 两个公开字段，无 URL、无 Token，随后可提交入库。

---

## 阶段 3：打通自动上报链路与环境变量注入

当仓库根目录存在 `.test-platform.json` 且运行环境注入可信 `TP_URL` 时，`@company/e2e-sdk` **零额外代码自动启用三条上报链路**：

| 上报链路 | 触发方式 | 对接平台接口 | 平台呈现页面 |
| :--- | :--- | :--- | :--- |
| **实时执行计划与单条进度** | `playwright test`（`definePlaywrightConfig()` 自动挂载 `PlatformPlanReporter`） | `POST /api/v1/ingest/ui-runs/start` → `case-status` → `finish` | 「执行计划与报告」实时进度条 |
| **融合报告 + 遥测成本/性能** | `e2e-report`（默认自动上报，可用 `--no-upload` 关闭） | `POST /api/v1/ingest/ui-runs` 与 `/api/v1/ingest/telemetry/events` | 报告详情 75% 回放抽屉 & 质量效能大盘 |
| **静态用例资产目录** | `e2e-catalog --upload` | `POST /api/v1/ingest/ui-catalog` | 「自动化用例目录」仓库-模块树与可视化步骤 |

环境变量使用规则：
- 本地调试：基于 `.env.example` 创建本地 `.env`（不入 Git），或使用对应环境的 `sync` 令牌执行 `tp pull --env test` 同步非隐藏配置。
- CI / 容器运行：禁止写入明文 `.env`；在 Test Platform「项目配置 → 环境变量 → 访问令牌」单独授权 GitLab CI（`id_tokens.TP_TOKEN`）或签发限定环境的运行令牌，通过 `tp run --env staging -- <命令>` 安全注入。

---

## 阶段 4：编写首批业务冒烟用例与上下文知识

按所选引擎调用对应编写规范技能完成至少 1 条冒烟用例：
- **Playwright 用例**（遵循 `e2e-playwright-authoring`）：在 `specs/<module>/<feature>.spec.ts` 编写，统一从 `@company/e2e-sdk/playwright` 导入，显式调用 `tagCase({ module, owner })` 与 L1 `step('...')`，禁止硬编码密码。
- **Midscene YAML 用例**（遵循 `e2e-yaml-authoring`）：补全 `contexts/global.md` 与 `contexts/<module>.md`，跨产品通用步骤复用 `createStandardNodes`，产品线复用动作封装到 `nodes/` 并声明 `title` 与 `description`，在 `cases/<module>/*.yaml` 编写用例且密码使用 `${ENV_VAR}`。

---

## 阶段 5：门禁校验与端到端上报验收

按顺序执行以下 4 步，全部通过方可视为初始化完成：

```bash
# 1. 代码与五层架构门禁（必须 0 Error）
npx e2e-lint --strict

# 2. 同步静态用例目录到 Test Platform
npx e2e-catalog --name "<project_name>" --upload

# 3. 执行冒烟用例（Playwright 自动实时上报执行计划）
pnpm run test:pw
# 如启用 Midscene YAML：pnpm run test:midscene

# 4. 生成融合报告并自动上报到 Test Platform
npx e2e-report --name "<project_name> E2E 自动化报告"
```

验收检查项（完整核对表见 [初始化验收与排查清单](./references/acceptance-checklist.md)）：
1. `npx e2e-lint --strict` 退出码为 `0`（0 Error）。
2. `e2e-catalog --upload` 输出 `Platform Sync: synced <N> case(s)`，在 Test Platform「自动化用例目录」可见当前项目与仓库。
3. `e2e-report` 输出 `Platform Report: uploaded runKey=... -> /ui-runs/.../report`，在 Test Platform「执行计划与报告」可打开回放抽屉且无 404/绝对路径。
4. `git status` 确认已跟踪 `.test-platform.json`、`onboarding.json`、`.env.example`，且未包含 `artifacts/`、`.env`、`.env.tp-state` 或任何密钥。

---

## 阶段 6：接入 GitLab CI 自动化流水线

复制 [标准化接入模板](./references/onboarding-templates.md) 中的 `.gitlab-ci.yml` 到仓库根目录，在 Test Platform「项目配置 → 环境变量 → 访问令牌 → GitLab CI 作业授权」完成 GitLab Project ID 与环境名绑定后，推送分支触发首轮流水线验证。

> 配套技能速查：`test-platform`（平台项目/变量管理）、`e2e-sdk-onboarding`（存量仓库迁移）、`e2e-playwright-authoring`（Playwright 用例编写）、`e2e-yaml-authoring`（Midscene YAML 与 Node 编写）、`e2e-report-and-platform`（融合报告与失败自愈协议）。
