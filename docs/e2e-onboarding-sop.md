# UI 自动化项目初始化与 Test Platform 接入标准作业程序（SOP）

> **文档版本**：v1.0 ｜ **适用体系**：`@company/e2e-sdk`（Playwright + Midscene YAML 双引擎）× **Test Platform（TestHub）**
>
> **阅读指引**：
> - **管理与评审视角（约 3 分钟）**：请重点阅读 **第一部分（第 1–3 章）**，快速了解建设目标、端到端闭环架构、安全治理红线、角色分工与接入验收标准。
> - **工程师接入实操（约 15–30 分钟完成接入）**：请直接按 **第二部分（第 4–7 章）** 逐项复制命令执行，或在 AI 编程工具中调用 `$e2e-project-init` 技能自动完成初始化。

---

## 第一部分：方案总览、治理体系与验收标准（管理与评审视角）

### 1. 建设背景与核心价值

过去各产品线新建 UI 自动化仓库普遍存在四个共性问题：**目录与编码风格各自为政**、**缺少统一门禁导致用例质量不可控**、**测试账号密码散落在代码或明文 `.env` 存在泄露风险**、**执行结果停留在本地或孤立 CI 无法进入 Test Platform 统一看板**。

本次通过将 **`@company/e2e-sdk` 五层工程规范**、**Test Platform（TestHub）项目与加密配置中心** 以及 **AI Agent 标准化初始化技能（`e2e-project-init`）** 深度整合，实现了新项目接入的“四统一”闭环：

| 痛点维度 | 改造前 | 改造后（本 SOP 落地效果） |
| :--- | :--- | :--- |
| **初始化周期** | 手工拷贝模板、改配置、建项目，耗时 0.5–2 天且易遗漏 | `e2e-init` + `tp` CLI / `$e2e-project-init` 技能，**30 分钟内完成标准建仓与平台上报联调** |
| **平台项目关联** | 手工在平台新建项目、手工维护仓库与运行参数，容易配错 | 初始化阶段**自动创建/复用 Test Platform 产品项目并关联仓库**，生成可提交的 `.test-platform.json` |
| **自动化数据上报** | 各仓自行拼接上报脚本，报告与大盘数据经常断联 | 只要仓库绑定 `.test-platform.json` 且运行环境注入 `TP_URL`，SDK **零侵入自动上报实时执行计划、融合回放报告、静态用例目录与 AI 成本遥测** |
| **质量与安全门禁** | 裸写 Playwright 步骤、缺少责任人标签、密码明文入库 | `e2e-lint --strict` 强制阻断不合规代码；密码类变量在 Test Platform 强制 **加密信封传输 + 保存后不可查看（`masked_and_hidden`）+ CI OIDC 短期身份注入** |

---

### 2. 端到端接入与自动上报闭环架构

```mermaid
flowchart LR
    subgraph S1["1. 初始化阶段（一次性）"]
        A["触发 $e2e-project-init 或人工执行 SOP"] --> B["npx e2e-init 搭建五层架构与门禁"]
        B --> C["tp onboard / register-project<br/>自动创建 Test Platform 产品项目并关联仓库"]
        C --> D["生成可提交的 .test-platform.json<br/>仅含 project_key 与 project_id"]
    end

    subgraph S2["2. 研发与 CI 执行阶段（日常持续）"]
        E["按规范编写 Playwright / Midscene 用例"] --> F["npx e2e-lint --strict<br/>架构 / 步骤 / 标签 / 脱敏门禁"]
        F --> G["tp run 安全注入环境变量执行测试"]
    end

    subgraph S3["3. 自动上报与 Test Platform 可视化"]
        H["静态用例目录同步<br/>POST /api/v1/ingest/ui-catalog"]
        I["实时执行计划进度<br/>POST /api/v1/ingest/ui-runs/start|case-status|finish"]
        J["融合报告与 AI 成本遥测<br/>POST /api/v1/ingest/ui-runs & telemetry/events"]
        K["Test Platform 质量效能大盘<br/>自动化用例目录 · 执行计划 · 75% 回放抽屉 · 成本/P95"]
        H --> K
        I --> K
        J --> K
    end

    D --> E
    G --> H
    G --> I
    G --> J
```

#### 仓库标准五层架构（强约束）

| 层级 | 目录 | 职责与治理边界 |
| :--- | :--- | :--- |
| **用例层（Case）** | `specs/`、`cases/` | `specs/` 放 Playwright 脚本，`cases/` 放 Midscene YAML；强制标注 `module` 与 `owner` |
| **知识上下文层（Context）** | `contexts/` | 维护全局 `contexts/global.md` 与模块级 `contexts/<module>.md`，统一注入 AI 知识，严禁含凭据 |
| **通用节点层（Node）** | `nodes/` | 产品线复用 Playwright 自定义 Node；跨产品通用动作收口到 SDK `createStandardNodes` |
| **产物层（Artifacts）** | `artifacts/` | 统一沉淀 `allure-results`、`allure-report`、`case-catalog`；由 SDK 自动清理，**严禁入 Git** |
| **通用 SDK 层** | `@company/e2e-sdk` | 封装双引擎 Proxy 录制、密码自动脱敏、Allure 3 + 共享回放器、AI 失败归因、门禁与自动上报 |

---

### 3. 角色分工、安全红线与准出验收标准

#### 3.1 角色分工（RACI）

| 角色 | 核心职责 |
| :--- | :--- |
| **产品线 QA / 自动化负责人** | 确定 `project_key`、`repo_key`、环境范围与必填变量清单；完成初始化建仓、首批冒烟用例编写与平台验收；维护测试账号轮换 |
| **Test Platform 管理员** | 提供可信平台 HTTPS 地址 `TP_URL` 与接入令牌（`provision.token`）；协助配置 GitLab 信任根与受保护分支 CI 作业授权 |
| **研发 / 测试日常编写人员** | 遵守 `AGENTS.md` 与编写 Skills（`e2e-playwright-authoring` / `e2e-yaml-authoring`），提交 MR 前确保 `e2e-lint --strict` 通过 |
| **团队管理者 / 评审方** | 在 Test Platform 大盘统一查看各产品线接入覆盖率、用例资产规模、执行通过率、失败归因分布与 AI 调用成本 |

#### 3.2 不可违背的工程与安全红线

1. **禁止直引 Playwright**：`specs/` 严禁直接 `import ... from '@playwright/test'`，统一从 `@company/e2e-sdk/playwright` 导入 `test`、`expect`、`step`、`tagCase`。
2. **两级步骤与归属强制**：所有 Playwright 操作须包裹在业务语义清晰的 `await step('...')` 中；每条用例必须声明 `module` 与 `owner`。
3. **凭据零明文入库**：严禁在代码、YAML、`contexts/`、`.env.example`、`onboarding.json` 或日志中出现真实密码、Token 或 API Key；密码类变量统一设为 `masked_and_hidden`（保存后不可查看），生产凭据开启 `protected`（限制读取）。
4. **服务地址与绑定边界**：`.test-platform.json` 仅保存公开的 `project_key` 与 `project_id`；`TP_URL` 与令牌必须由可信运行环境注入（远程地址强制 HTTPS）。
5. **播放器与数据分离**：报告由 `e2e-report` 统一生成单份共享回放器 + 轻量 JSON + 相对路径截图，严禁复制单文件大 HTML 或开启视频导出。

#### 3.3 产品线完成接入的 5 项硬性验收标准

一个新产品线在 Test Platform 完成初始化接入并可宣布“已达标上线”，必须同时满足：

| 序号 | 验收维度 | 硬性达标条件 | 验收凭据 |
| :---: | :--- | :--- | :--- |
| 1 | **平台项目与仓库关联** | Test Platform 已存在对应产品项目及自动化仓库配置，仓库已提交 `.test-platform.json` | 平台「项目配置 → 自动化仓库配置」截图 + Git 提交记录 |
| 2 | **五层架构与门禁合规** | 目录符合五层边界，`npx e2e-lint --strict` 为 **0 Error** | CI Lint 阶段绿灯日志 |
| 3 | **静态用例资产可视** | `e2e-catalog --upload` 执行成功，平台可见模块树与步骤详情 | 平台「自动化用例目录」页面可见 |
| 4 | **自动上报与回放可用** | `test:pw` + `e2e-report` 自动上报平台，可在平台打开 75% 宽度回放抽屉且无绝对路径 | 平台「执行计划与报告」可正常回放 |
| 5 | **配置安全与 CI 闭环** | 密码已设为 `masked_and_hidden`，CI 通过 `id_tokens.TP_TOKEN` + `tp run` 无明文运行 | `.gitlab-ci.yml` 与平台「访问令牌」绑定记录 |

---

## 第二部分：同事接入实操手册（可直接照做）

### 4. 快速入口：使用 AI Agent 技能一键初始化（推荐）

如果你的开发环境支持 Skills（如 Codex / Antigravity / T3 Code / IDE Agent），直接将 `.agents/skills/e2e-project-init` 与 `.agents/skills/test-platform` 放到工作区或团队 Skill 目录，然后在目标自动化仓库根目录向 Agent 发送以下指令即可：

```text
请使用 $e2e-project-init 初始化当前 UI 自动化仓库：
- project_key: mall-trade
- project_name: 商城交易中心
- repo_key: mall-trade-e2e
- git_url: https://gitlab.example.com/qa/mall-trade-e2e.git
- 默认分支: main
- 引擎: dual（Playwright + Midscene YAML）
- 目标环境: test, staging
- 默认责任人: qa-commerce
```

Agent 将自动按 SOP 完成脚手架生成、Test Platform 建项与仓库关联、冒烟用例编写和本地门禁/上报验收；对于需要你手工在 Test Platform 页面补填的敏感密码（`missing` 列表），Agent 会明确列出键名提示你前往配置。

---

### 5. 人工逐步实操指南（6 步完成接入）

#### 第 1 步：准备运行环境与工具

确认本机已安装 Node.js >= 20、pnpm、Python >= 3.10，然后安装 Test Platform CLI（`tp`）：

```bash
# 从 test-platform 仓库安装 tp CLI（仅首次需要）
python3 -m pip install /path/to/test-platform/.agents/skills/test-platform/scripts

# 在可信终端配置 Test Platform 服务地址（生产/团队环境必须为 HTTPS；仅本机联调允许 127.0.0.1 HTTP）
export TP_URL=https://testhub.example.com
```

#### 第 2 步：拉取 `@company/e2e-sdk` 并初始化五层仓库架构

在新建的自动化仓库根目录执行：

```bash
# 1. 初始化依赖（若使用 Midscene YAML，可再追加 @midscene/test @midscene/web）
pnpm init
pnpm add @company/e2e-sdk
pnpm add -D @playwright/test zod
npx playwright install chromium

# 2. 运行 SDK 脚手架一键初始化五层架构、门禁配置、接入清单模板与标准脚本
npx e2e-init . \
  --project-key mall-trade \
  --project-name "商城交易中心" \
  --repo-key mall-trade-e2e
```

执行后仓库将自动具备以下标准结构（已存在文件不会被覆盖）：

```text
mall-trade-e2e/
├── .env.example             # 可提交：仅键名与非敏感默认值
├── .gitignore               # 已忽略 artifacts/、.env、.env.tp-state、.midscene/
├── onboarding.json          # 可提交：Test Platform 产品项目与必填变量清单（无明文秘密）
├── package.json             # 含 lint / test:pw / catalog / catalog:upload / report / ci 脚本
├── eslint.config.mjs        # 统一门禁配置
├── playwright.config.ts     # definePlaywrightConfig()（绑定后自动挂载 PlatformPlanReporter）
├── midscene.config.ts       # 双引擎 Node 装饰与上下文注入配置
├── contexts/
│   └── global.md            # 全局 AI 上下文知识
├── nodes/
│   └── sample-nodes.ts      # 产品线自定义 Playwright Node 示例
├── specs/
│   └── sample/example.spec.ts
├── cases/
│   └── sample/example.yaml
└── artifacts/               # 产物层（严禁提交到 Git）
```

> 建议同时将公司规范 `AGENTS.md`、`.agents/rules/` 与 `.agents/skills/`（`e2e-project-init`、`test-platform`、`e2e-playwright-authoring`、`e2e-yaml-authoring`、`e2e-report-and-platform`）复制到新仓库，确保后续所有同事和 AI Agent 均遵守同一规范。

#### 第 3 步：在 Test Platform 自动创建产品项目并关联仓库

先检查目标 `project_key` 是否已存在，防止命名冲突：

```bash
tp lookup mall-trade
```

根据实际情况选择以下三条路径之一：

- **路径 A（推荐，同步初始化必填环境变量，需管理员提供的 `provision` 令牌）**：
  先编辑仓库根目录的 `onboarding.json`（确认业务变量名、环境与负责人，**严禁在清单里填密码明文**），再执行：
  ```bash
  export TP_TOKEN_FILE=/run/secrets/testhub-provision
  tp onboard onboarding.json --bind \
    --repo-key mall-trade-e2e \
    --git-url https://gitlab.example.com/qa/mall-trade-e2e.git \
    --branch main
  ```
  命令会返回 `project_id`、`created`、`added`、`skipped`、`missing` 以及 `repo` 登记结果，并在根目录自动写入 `.test-platform.json`（仅含 `project_key` 和 `project_id`）。若有 `missing` 键名，请打开 Test Platform「项目配置 → 环境变量」补填敏感值。

- **路径 B（仅自动创建产品项目并绑定自动化仓库，暂不通过清单创建加密变量）**：
  ```bash
  tp register-project mall-trade \
    --name "商城交易中心" \
    --description "商城交易中心 UI 自动化项目" \
    --bind \
    --repo-key mall-trade-e2e \
    --git-url https://gitlab.example.com/qa/mall-trade-e2e.git \
    --branch main
  ```

- **路径 C（产品项目已在平台存在，仅绑定当前新仓库）**：
  ```bash
  tp lookup mall-trade --bind
  tp register-repo mall-trade-e2e \
    --git-url https://gitlab.example.com/qa/mall-trade-e2e.git \
    --branch main
  ```

验证本地绑定文件（可直接提交入 Git）：

```bash
cat .test-platform.json
# 预期输出仅含两个公开标识：
# {
#   "project_key": "mall-trade",
#   "project_id": "<32位十六进制ID>"
# }
```

#### 第 4 步：编写首批规范化业务冒烟用例

- **Playwright 用例（`specs/<module>/<feature>.spec.ts`）**：
  ```ts
  import { expect, step, tagCase, test } from '@company/e2e-sdk/playwright';

  test('订单结算 - 登录后核对金额并提交', async ({ page }) => {
    await tagCase({
      module: 'checkout',
      owner: 'qa-commerce',
      feature: '订单结算',
      severity: 'critical',
      tags: ['p0', 'smoke'],
    });

    await step('登录测试账号', async () => {
      await page.goto('/login');
      await page.locator('#username').fill(process.env.E2E_USER!);
      await page.locator('input[type="password"]').fill(process.env.E2E_PASSWORD!);
      await page.getByRole('button', { name: '登录' }).click();
      await expect(page).toHaveURL(/dashboard/);
    });
  });
  ```
- **Midscene YAML 用例（`cases/<module>/<case>.yaml`）**：
  在头部声明 `meta.module` 和 `meta.owner`，密码字段使用 `${E2E_PASSWORD}` 占位符，通用操作复用 SDK `common.*` 节点，模块业务背景沉淀到 `contexts/<module>.md`。

> 命名规范：用例标题控制在 10–25 字（`[场景] - [核心动作与校验终点]`），L1 `step()` 控制在 6–18 字；负向异常校验用例显式打标 `tags: ['negative']`。

#### 第 5 步：执行门禁与端到端自动上报验收

配置本地测试环境地址（可使用不入库的本地 `.env`，或通过 `tp pull --env test` 拉取非隐藏配置），确保当前终端已设置可信 `TP_URL`，按顺序执行四步验收：

```bash
# 1. 质量门禁（必须 0 Error）
npx e2e-lint --strict

# 2. 静态提取并上传用例目录到 Test Platform
npx e2e-catalog --name "商城交易中心" --upload

# 3. 执行 Playwright 冒烟用例（自动实时向 Test Platform 上报执行计划）
pnpm run test:pw

# 4. 生成融合报告并自动上报至 Test Platform（同时上传成本/性能遥测）
npx e2e-report --name "商城交易中心 E2E 自动化报告"
```

验收检查结果：
1. 终端出现 `Platform Sync : synced <N> case(s) -> project=mall-trade, repo=mall-trade-e2e`。
2. 终端出现 `Platform Report : uploaded runKey=... -> /ui-runs/.../report`。
3. 打开 Test Platform：
   - **项目配置 → 自动化仓库配置**：已显示 `mall-trade-e2e`。
   - **自动化用例目录**：左侧树已出现该仓库及模块用例。
   - **执行计划与报告**：列表已出现最新批次，点击可打开 75% 宽度回放抽屉，动作截图与步骤树完整。
4. 本地校验无绝对路径泄露且无敏感文件待提交：
   ```bash
   grep -rn "/Users/\|/home/\|file://" artifacts/allure-report/replay-data/ || echo "OK: zero absolute paths"
   git status --short
   ```

#### 第 6 步：接入 GitLab CI 流水线（安全免明文运行）

1. 在 Test Platform 进入「**项目配置 → 环境变量 → 访问令牌 → GitLab CI 作业授权**」，绑定该仓库的 **GitLab 数字 Project ID** 与准确的环境名（如 `staging`），默认保持仅允许受保护分支/标签。
2. 在仓库根目录创建 `.gitlab-ci.yml`（可直接使用 [`onboarding-templates.md`](../.agents/skills/e2e-project-init/references/onboarding-templates.md) 中的完整模板）：
   ```yaml
   stages:
     - lint
     - test

   variables:
     TP_URL: https://testhub.example.com
     E2E_ENV: staging

   e2e_lint_gate:
     stage: lint
     image: registry.example.com/qa/e2e-runner:latest
     script:
       - pnpm install --frozen-lockfile
       - npx e2e-lint --strict

   e2e_run_and_report:
     stage: test
     image: registry.example.com/qa/e2e-runner:latest
     id_tokens:
       TP_TOKEN:
         aud: test-platform
     environment:
       name: staging
       action: verify
     rules:
       - if: '$CI_COMMIT_REF_PROTECTED == "true"'
     script:
       - pnpm install --frozen-lockfile
       - npx e2e-catalog --upload --git-url "$CI_PROJECT_URL" --branch "$CI_COMMIT_REF_NAME"
       - |
         TEST_EXIT=0
         tp run --env "$E2E_ENV" -- pnpm run test:pw || TEST_EXIT=$?
         tp run --env "$E2E_ENV" -- npx e2e-report \
           --name "${CI_PROJECT_NAME} E2E #${CI_PIPELINE_ID}" \
           --run-key "gl-${CI_PIPELINE_ID}" \
           --branch "$CI_COMMIT_REF_NAME" \
           --env "$E2E_ENV"
         exit $TEST_EXIT
   ```
   > 严禁在 CI 脚本中使用 `set -x`、`env`、`printenv` 或归档 `.env` 文件。

---

### 6. 存量自动化仓库迁移速查

若当前仓库已有存量 Playwright 或 Midscene 代码，只需额外完成以下改造（详见 `e2e-sdk-onboarding` 技能）：
1. **目录归位**：Playwright 迁至 `specs/<module>/`，Midscene YAML 迁至 `cases/<module>/`，背景提示词抽至 `contexts/global.md` 与 `contexts/<module>.md`，产物统一收敛至 `artifacts/` 并加入 `.gitignore`。
2. **Playwright 替换**：将 `@playwright/test` 导入替换为 `@company/e2e-sdk/playwright`，补齐 `tagCase({ module, owner })`，用 `await step(...)` 包裹顶层裸操作，删除手工截图与视频录制配置。
3. **Midscene 替换**：`rawPage` 传给 `PlaywrightAgent`，Proxy 包装页传给业务 Node；通用登录/跳转下沉到 `createStandardNodes`，自定义 Node 补齐 `title` 并统一经 `withPlaywrightRecording` 装饰。
4. **平台绑定**：执行第 3 步绑定 Test Platform 项目与仓库，随后运行第 5 步完成全量门禁与上报验证。

---

### 7. 常见问题排查（FAQ）

| 报错 / 现象 | 原因 | 解决方法 |
| :--- | :--- | :--- |
| `tp onboard` 报 `HTTP 401` | 未配置 `TP_TOKEN_FILE` 或使用了同步/运行令牌替代接入令牌 | 通过可信路径挂载 `provision` 令牌；如只需建项目元数据改用 `tp register-project` |
| `本地已绑定不同项目，拒绝覆盖` | 当前仓库 `.test-platform.json` 指向其他 `project_key` / `project_id` | 联系负责人核实项目归属，确认无误后再人工更新 `.test-platform.json` |
| `tp register-repo` 报 `HTTP 409` | 该 `repo_key` 已被其他项目占用 | 更换全局唯一 `repo_key`（建议 `<project_key>-e2e`）或先在平台解绑旧仓库 |
| 执行测试后平台无执行记录 | 未设置 `TP_URL`，或远程地址未使用 `https://`，或缺少 `.test-platform.json` | 检查 `TP_URL` 与 `.test-platform.json`；本机联调仅允许 `http://127.0.0.1:<port>` |
| `e2e-lint` 报 `no-hardcoded-secrets` | 代码或 YAML 中存在明文密码/Token | 移至 Test Platform 环境变量（`masked_and_hidden`），代码内改用 `process.env.XXX` 或 `${XXX}` |
| `tp run` 报 `HTTP 409 缺少必填变量` | 清单中声明为 `required: true` 的变量在当前环境未填值 | 前往 Test Platform「项目配置 → 环境变量」选择对应环境补填值 |

---

### 8. 附录：接入验收签核表与配套索引

#### 接入签核表

| 验收项 | 责任人 | 状态 |
| :--- | :--- | :--- |
| Test Platform 已建产品项目并完成 `repo_key` 仓库绑定 | QA 负责人 | ☐ |
| `.test-platform.json`（仅含 `project_key` / `project_id`）与 `onboarding.json` 已入库 | QA 负责人 | ☐ |
| `npx e2e-lint --strict` 门禁 0 Error | QA 负责人 | ☐ |
| `e2e-catalog --upload` 与 `e2e-report` 已成功上报并在平台正常展示回放 | QA 负责人 | ☐ |
| 敏感变量已设为 `masked_and_hidden`，CI OIDC 授权完成且无明文 `.env` 入库 | 平台管理员 & QA | ☐ |

#### 配套规范与技能索引

- **项目初始化总控 Skill**：[`.agents/skills/e2e-project-init/SKILL.md`](../.agents/skills/e2e-project-init/SKILL.md)
- **Test Platform 接入与变量同步 Skill**：[`.agents/skills/test-platform/SKILL.md`](../.agents/skills/test-platform/SKILL.md)
- **配置维护、加密接口与安全规范**：[`docs/configuration.md`](configuration.md)
- **Midscene 仓库工程规范与编写 Skills**：`e2e-sdk-onboarding`、`e2e-playwright-authoring`、`e2e-yaml-authoring`、`e2e-report-and-platform`
