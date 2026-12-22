---
name: e2e-project-init
description: >-
  新产品线 UI 自动化仓库一站式初始化操作指南（总控技能）。帮助测试同学按标准流程完成：
  信息确认、拉取统一 SDK 并搭建标准五层目录、在 Test Platform（TestHub）自动创建产品项目并关联仓库、
  打通测试执行与报告自动上报、编写首批冒烟用例、执行规范验收及 GitLab CI 接入。
  当用户要新建、初始化或接入 UI 自动化项目时优先使用。
---

# UI 自动化项目一站式初始化指南（`e2e-project-init`）

本技能用于带领测试同学或 AI 助手，按标准步骤把一个新的产品线 UI 自动化仓库从零搭好，并自动对接到 **Test Platform（TestHub）**。按以下 6 个阶段顺序执行，即可让新仓库一步具备“统一目录结构 + 规范用例写法 + 平台自动建项目关联 + 跑完自动上报报告与用例目录”的完整能力。

> **全程必须守住的 4 条安全与规范底线**
> 1. **平台地址和凭证只从可信环境读取**：`TP_URL` 和 `TP_TOKEN_FILE` 不能写进 `.test-platform.json`、`onboarding.json`、代码或日志里；线上正式地址必须为 HTTPS（仅本机开发调试允许 HTTP）。
> 2. **敏感文件绝不提交进 Git**：`.test-platform.json` 只保存公开的项目标识与项目 ID（可放心提交）；`.env`、`.env.tp-state` 和 `artifacts/` 严禁入库。
> 3. **密码类配置加密保管**：密码类变量在 Test Platform 里默认设为“保存后不可查看”（`masked_and_hidden`），生产敏感凭据开启“限制读取”（`protected`）。
> 4. **统一通过 SDK 写用例并过检**：`specs/` 目录中禁止直接引用 `@playwright/test`，统一从 `@company/e2e-sdk/playwright` 导入 `test / expect / step / tagCase`，提交前必须通过 `e2e-lint --strict` 检查（0 报错）。

---

## 阶段 0：先确认基本信息（缺哪项就简洁问清）

在动手建仓前，先和用户核对以下几项基础信息（如果当前目录已有 Git 仓库，可先自动推断默认值再让用户确认）：

| 需要确认的信息 | 说明 | 参考示例 |
| :--- | :--- | :--- |
| `project_key` | Test Platform 上的项目英文标识（只能用字母、数字、`_`、`.`、`-`） | `mall-trade` |
| `project_name` | 平台上展示的中文产品名称 | `商城交易中心` |
| `repo_key` | 当前自动化仓库标识（默认取目录名） | `mall-trade-e2e` |
| `git_url` / `branch` | Git 仓库地址和默认分支 | `https://gitlab.example.com/qa/mall-trade-e2e.git` / `main` |
| 用例引擎选择 | 只用 `playwright`、只用 `midscene-yaml`，或两者都用（`dual`） | `dual` |
| 测试环境列表 | 常用标准环境名：`dev`、`test`、`staging`、`prod` | `test`、`staging` |
| 默认责任人 | 方便平台按人聚合和告警归属 | `qa-commerce` |
| 必填环境变量清单 | 只需确认变量名、环境、是否隐藏密码和负责人（**不要收集明文密码**） | `BASE_URL`、`E2E_USER`、`E2E_PASSWORD` |

---

## 阶段 1：安装统一 SDK，搭建标准五层目录

在目标产品自动化仓库的根目录执行：

1. **安装核心依赖**（如果选用 Midscene AI 自然语言用例，再补充安装 `@midscene/test` 和 `@midscene/web`）：
   ```bash
   pnpm add @company/e2e-sdk
   pnpm add -D @playwright/test zod
   # 如需安装浏览器内核：
   npx playwright install chromium
   ```
2. **用脚手架一键生成标准目录和配置文件**：
   ```bash
   npx e2e-init . \
     --project-key <project_key> \
     --project-name "<project_name>" \
     --repo-key <repo_key>
   ```
   执行后会自动建好以下内容（已有文件不会覆盖）：
   - **标准五层目录**：`cases/`（AI 自然语言 YAML 用例）、`specs/`（Playwright 脚本）、`contexts/`（含 `global.md` 业务说明书）、`nodes/`（本产品复用步骤）、`artifacts/`（报告与截图临时目录）
   - **规范检查与运行配置**：`eslint.config.mjs`、`playwright.config.ts`、`midscene.config.ts`、`.gitignore`（已自动屏蔽 `artifacts/`、`.env`、`.env.tp-state`）
   - **平台接入模板**：`onboarding.json`（无明文密码）、`.env.example`（只含变量名与非敏感默认值）、`package.json` 常用脚本（`lint` / `test:pw` / `catalog` / `catalog:upload` / `report` / `ci`）
3. **同步仓库规范与配套技能**：确认目标仓库已放入 `AGENTS.md`、`.agents/rules/` 和配套技能（`test-platform`、`e2e-playwright-authoring`、`e2e-yaml-authoring`、`e2e-report-and-platform`）。

> 如果是改造老仓库（存量 Playwright / Midscene 项目），请结合 `e2e-sdk-onboarding` 技能里的迁移清单逐步归位。

---

## 阶段 2：在 Test Platform 自动建好产品项目并关联仓库

使用 `test-platform` 技能自带的 `tp` 命令行工具（本机未安装时，先执行 `python3 -m pip install <test-platform>/scripts`，或直接用 `python3 <scripts>/tp.py` 运行）。平台地址统一从可信终端环境变量读取：

```bash
export TP_URL=https://testhub.example.com
```

1. **先查一下平台上有没有同名项目**（防止大小写撞名或误改已有绑定）：
   ```bash
   tp lookup <project_key>
   ```
   - 如果平台已存在该项目且确认复用：走下面的 **方式 C** 直接绑定本地并登记仓库。
   - 如果返回 404 且已获准接入：按手头是否有接入凭证（`TP_TOKEN_FILE`）选择 **方式 A** 或 **方式 B**。

2. **创建项目 + 生成 `.test-platform.json` + 登记自动化仓库**：
   - **方式 A（推荐：同时建好项目和必填环境变量，需要可信 `TP_TOKEN_FILE` 接入凭证）**：
     先核对仓库根目录的 `onboarding.json`（确认变量名、环境和是否隐藏，**严禁填写真实密码**），再执行：
     ```bash
     export TP_TOKEN_FILE=/run/secrets/testhub-provision
     tp onboard onboarding.json --bind \
       --repo-key <repo_key> \
       --git-url <git_url> \
       --branch <branch>
     ```
     一条命令自动完成：创建产品项目 + 建好必填变量清单 + 生成 `.test-platform.json` + 在平台「自动化仓库配置」登记本仓库。
     向用户反馈 `project_id`、`added`（新增变量）、`skipped`（跳过已有）、`missing`（待补值键名）及仓库绑定结果，只列出 `missing` 的变量名并提醒用户去平台页面手工补填密码。
   - **方式 B（仅创建产品项目并关联仓库，环境变量稍后到网页上维护）**：
     ```bash
     tp register-project <project_key> \
       --name "<project_name>" \
       --description "<项目简介>" \
       --bind \
       --repo-key <repo_key> \
       --git-url <git_url> \
       --branch <branch>
     ```
   - **方式 C（产品项目已在平台存在，仅绑定本仓库）**：
     ```bash
     tp lookup <project_key> --bind
     tp register-repo <repo_key> --git-url <git_url> --branch <branch>
     ```

3. **检查本地绑定名片**：确认 `.test-platform.json` 里**只有** `project_key` 和 `project_id` 两个公开字段，不含网址和密码，可直接提交进 Git。

---

## 阶段 3：确认自动上报链路与环境变量用法

只要仓库根目录有 `.test-platform.json`，且运行环境配置了可信 `TP_URL`，`@company/e2e-sdk` **不需要再写任何上报代码，自动打通以下 3 条上报**：

| 自动上报内容 | 何时触发 | 平台展示位置 |
| :--- | :--- | :--- |
| **实时执行进度** | 运行 `playwright test` 时（SDK 配置已自动挂载实时上报器） | 「执行计划与报告」实时查看运行状态 |
| **融合报告与 AI 成本统计** | 运行 `e2e-report` 时（默认开启，传 `--no-upload` 可临时关闭） | 报告详情页回放抽屉 & 质量效能看板 |
| **仓库静态用例目录** | 运行 `e2e-catalog --upload` 时 | 「自动化用例目录」按仓库和模块浏览用例 |

环境变量使用提醒：
- **本地调试**：照 `.env.example` 新建本地 `.env`（绝不提交），或用对应环境的同步令牌执行 `tp pull --env test` 拉取非隐藏变量。
- **CI / 容器运行**：绝不在代码或镜像里存明文 `.env`；在平台「项目配置 → 环境变量 → 访问令牌」单独开通 GitLab CI 授权或签发运行令牌，通过 `tp run --env staging -- <命令>` 安全注入。

---

## 阶段 4：编写首批业务冒烟用例

根据所选引擎，遵循对应编写技能落地至少 1 条核心冒烟用例：
- **Playwright 用例**（参考 `e2e-playwright-authoring`）：写在 `specs/<模块>/<功能>.spec.ts`，统一从 `@company/e2e-sdk/playwright` 导入，写明 `tagCase({ module, owner })` 并用 `await step('...')` 分组，不写死密码。
- **Midscene YAML 用例**（参考 `e2e-yaml-authoring`）：补齐 `contexts/global.md` 和 `contexts/<模块>.md`，登录/跳转优先用 SDK `common.*` 标准节点，本产品复用步骤写进 `nodes/` 并声明清晰的中文 `title`，YAML 里的密码用 `${ENV_VAR}` 占位。

---

## 阶段 5：本地四步验收（全绿再提交）

按顺序跑完下面 4 条命令，全部通过即完成初始化：

```bash
# 1. 规范检查（必须 0 报错）
npx e2e-lint --strict

# 2. 同步静态用例清单到 Test Platform
npx e2e-catalog --name "<project_name>" --upload

# 3. 执行冒烟用例（Playwright 会自动向平台实时上报进度）
pnpm run test:pw
# 如启用 Midscene YAML：pnpm run test:midscene

# 4. 生成融合报告并自动上报到 Test Platform
npx e2e-report --name "<project_name> E2E 自动化报告"
```

核对以下 4 项结果（详细核对与报错排查见 [初始化验收与排查清单](./references/acceptance-checklist.md)）：
1. `npx e2e-lint --strict` 为 **0 报错**。
2. `e2e-catalog --upload` 提示同步成功，在 Test Platform「自动化用例目录」能看到本仓库用例。
3. `e2e-report` 输出 `Platform Report: uploaded runKey=... -> /ui-runs/.../report`，在 Test Platform「执行计划与报告」能流畅打开步骤回放且无断图。
4. `git status` 确认待提交文件中包含 `.test-platform.json`、`onboarding.json`、`.env.example`，且不包含 `artifacts/`、`.env`、`.env.tp-state` 或任何密钥。

---

## 阶段 6：接入 GitLab CI 流水线

复制 [标准化模板文件](./references/onboarding-templates.md) 中的 `.gitlab-ci.yml` 到仓库根目录，在 Test Platform「项目配置 → 环境变量 → 访问令牌 → GitLab CI 作业授权」绑定 GitLab 数字项目 ID 和环境名，推送后验证首轮流水线跑通即可。

> **配套技能索引**：`test-platform`（平台项目/变量同步）、`e2e-sdk-onboarding`（存量老仓库迁移）、`e2e-playwright-authoring`（Playwright 用例编写）、`e2e-yaml-authoring`（Midscene YAML 与自定义节点编写）、`e2e-report-and-platform`（融合报告与失败原因排查）。
