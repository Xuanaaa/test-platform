# UI 自动化新项目接入与 Test Platform 上报操作指南（SOP）

> **文档版本**：v1.0 ｜ **适用范围**：各产品线 UI 自动化新仓库初始化、存量仓库标准化改造及 Test Platform（TestHub）接入
>
> **阅读建议**：
> - **部门负责人 / 非技术 Leader（约 3 分钟）**：重点阅读 **第一部分（第 1–3 章）**，了解为什么要统一这套做法、能解决什么问题、各方怎么配合，以及项目上线看哪 5 项验收结果。
> - **测试 Leader（约 5 分钟）**：重点关注 **第 2–3 章与第 6–8 章**，用于安排新老项目落地节奏、明确团队红线，并直接用文末签核表做上线验收。
> - **一线测试同学（约 15–30 分钟完成接入）**：直接看 **第二部分（第 4–7 章）**，支持两种方式——交给 AI 助手一键跑完，或按步骤复制命令完成。

---

## 第一部分：方案概览、协同分工与验收标准（面向部门负责人与测试 Leader）

### 1. 为什么要做这套标准？能解决什么问题？

过去各产品线各自搭建 UI 自动化项目时，经常会遇到四类“老大难”问题：
1. **起步慢、重复造轮子**：每开一个新项目都要东拼西凑找模板、改配置，往往要花半天到两天，还容易漏掉关键配置。
2. **写法五花八门、交接难**：不同人写的目录结构、步骤命名、报错处理都不一样，用例挂了找不到责任人，换人维护成本极高。
3. **测试账号密码有泄露风险**：账号密码直接写在脚本或配置文件里，一不小心就会被提交到代码库，存在安全隐患。
4. **测试结果散落各处、数据看不见**：自动化跑完的结果留在个人电脑或零散的流水线日志里，测试 Leader 和部门负责人看不到各产品线的真实覆盖情况、通过率趋势和 AI 调用花费。

为了解决这些问题，我们把 **统一 UI 自动化脚手架（`@company/e2e-sdk`）**、**Test Platform（TestHub）测试平台** 以及 **AI 初始化助手（`e2e-project-init`）** 打通成一套标准化流程，带来四个直接收益：

| 关注点 | 过去的情况 | 落地本 SOP 后的效果 |
| :--- | :--- | :--- |
| **建仓效率** | 手工搭架子、改配置，耗时 0.5–2 天且易出错 | 按本指南或通过 AI 助手执行，**半小时内完成建仓、建项目与联调上线** |
| **平台建档关联** | 需手工去平台建项目、再单独配置仓库信息，常出现对应不上 | 初始化时**自动在 Test Platform 建好产品项目并绑定仓库**，后续无需反复手工维护 |
| **测试结果自动汇总** | 各团队自行拼脚本传报告，经常断联或格式不统一 | 绑定一次后，**每次跑测试都会自动把实时进度、操作回放报告、用例清单和 AI 成本同步到平台看板** |
| **质量与安全兜底** | 靠人工 Code Review 查漏补缺，容易漏掉明文密码和违规写法 | 提交前自动过一遍规范检查，不合规直接拦住；**密码统一由平台加密保管，保存后任何人都看不到明文** |

---

### 2. 全流程长什么样？（一张图看懂）

整个接入过程只需要做一次“初始化建仓与关联”，之后日常写用例、跑回归、出报告全部自动串联到 Test Platform：

```mermaid
flowchart LR
    subgraph S1["第一步：一次性初始化（约 15–30 分钟）"]
        A["启动初始化<br/>AI 助手一键执行 或 按手册操作"] --> B["自动搭建标准目录与规范检查"]
        B --> C["在 Test Platform 自动建产品项目<br/>并关联当前自动化仓库"]
        C --> D["仓库生成项目绑定名片<br/>.test-platform.json（不含任何密码）"]
    end

    subgraph S2["第二步：日常编写与执行（持续进行）"]
        E["测试同学按统一模板写用例<br/>支持 Playwright 与 AI 自然语言 YAML"] --> F["提交前自动合规检查<br/>缺责任人 / 含明文密码直接拦住"]
        F --> G["本地或流水线运行测试<br/>运行前由平台安全下发加密账号密码"]
    end

    subgraph S3["第三步：自动上报与平台可视（无需手工操作）"]
        H["用例清单自动同步<br/>平台可按模块浏览所有用例"]
        I["执行进度实时可见<br/>正在跑哪条、成败如何即时刷新"]
        J["可视化报告自动入库<br/>支持步骤截图回放、失败原因分析与成本统计"]
        K["Test Platform 统一质量看板<br/>覆盖率 · 通过率 · 失败归因 · AI 花费一目了然"]
        H --> K
        I --> K
        J --> K
    end

    D --> E
    G --> H
    G --> I
    G --> J
```

#### 标准目录结构一览（全公司统一长相，换项目零学习成本）

每个新初始化的自动化仓库都会自动长成统一的“五层结构”，职责清清楚楚：

| 目录 | 放什么内容 | 好处是什么 |
| :--- | :--- | :--- |
| `specs/` 与 `cases/` | 自动化测试用例（`specs/` 放 Playwright 脚本，`cases/` 放 AI 自然语言 YAML 用例） | 写用例有固定归宿，且每条用例必须标明**所属模块**和**责任人** |
| `contexts/` | 写给 AI 看的业务说明书（全局约定 + 各模块说明） | 把业务术语、页面规矩沉淀下来，不用每条用例反复重复交代 |
| `nodes/` | 本产品线可复用的公共操作步骤（跨产品通用登录/跳转由 SDK 直接提供） | 避免复制粘贴代码，页面微调只需改一处 |
| `artifacts/` | 运行过程中自动生成的报告、截图等临时产物 | 自动生成和清理，**绝不提交到代码库**，保持仓库干净 |
| `@company/e2e-sdk` | 公司统一维护的底层工具包 | 统一负责录屏式步骤截图、密码打码、生成报告、AI 排查失败原因和自动上报平台 |

---

### 3. 各角色怎么分工？有哪些底线？怎么验收？

#### 3.1 各角色职责分工

| 角色 | 负责的事情 |
| :--- | :--- |
| **测试同学 / 项目接入负责人** | 准备好产品名称、仓库地址和需要的测试账号清单；按本手册完成仓库初始化、关联 Test Platform、编写首批冒烟用例并完成联调；定期维护测试账号密码 |
| **测试 Leader** | 确定本团队产品线的统一命名（项目标识、仓库标识）；推动新仓按本 SOP 建仓、老仓按计划迁移；对照下方 5 项标准把关验收 |
| **平台管理员** | 提供公司内网可信的 Test Platform 地址和首次接入凭证；配合开通流水线（GitLab CI）的自动取密授权 |
| **部门 Leader / 管理方** | 无需关心底层代码细节，直接在 Test Platform 看板查看各产品线接入进度、用例资产数量、回归通过率、失败问题分类及 AI 模型花费 |

#### 3.2 必须守住的 5 条底线

1. **统一入口，不绕开工具包**：写 Playwright 用例必须走公司统一的 SDK 封装，不能绕开直接调用原生框架，否则步骤回放、密码打码和自动上报都会失效。
2. **每条用例必有归属、步骤清晰**：每条用例必须写明“属于哪个模块、谁负责”，操作要按业务动作分组（如“登录账号”“提交订单”），让报告和回放一目了然。
3. **密码和密钥绝不进代码库**：任何代码、YAML、说明文档和日志里都禁止写明文密码；密码统一录进 Test Platform 环境变量，设为**“保存后不可查看”**，生产环境敏感账号额外开启**“限制读取”**。
4. **平台绑定只存公开名片**：仓库里提交的 `.test-platform.json` 只记录项目的公开编号（相当于“门牌号”），绝不放平台网址、令牌或密码；平台网址和通行凭证由运行环境安全提供。
5. **报告轻量化，不产生臃肿文件**：报告统一由工具生成，全报告共用一个轻量回放器，禁止导出大体积视频文件，也禁止把临时报告提交进 Git。

#### 3.3 产品线“接入达标”的 5 项验收标准（Leader 验收直接看这 5 条）

一个产品线完成初始化接入后，满足以下 5 项即可正式验收通过：

| 序号 | 验收维度 | 怎么算达标 | 在哪里核验 |
| :---: | :--- | :--- | :--- |
| 1 | **平台已建档并关联仓库** | Test Platform 里能看到这个产品项目，项目下已挂好对应自动化仓库，代码库里已提交 `.test-platform.json` | 平台「项目配置 → 自动化仓库配置」 |
| 2 | **目录与代码规范全绿** | 仓库符合标准目录结构，运行规范检查（`e2e-lint`）达到 **0 报错** | 本地或流水线检查日志 |
| 3 | **用例资产在平台可见** | 仓库里的用例已同步到平台，能按模块点开看每条用例的步骤和责任人 | 平台「自动化用例目录」 |
| 4 | **跑完自动上报且能看回放** | 跑完冒烟用例后，平台自动出现本次执行记录，点开报告能流畅播放每一步操作截图 | 平台「执行计划与报告」 |
| 5 | **账号加密且流水线跑通** | 测试密码已设为“保存后不可查看”，流水线无需明文 `.env` 即可自动跑通并上报 | 平台「环境变量」与流水线执行记录 |

---

## 第二部分：一线测试接入实操手册（一步一步照着做）

### 4. 最省事的方式：让 AI 助手按技能自动帮你初始化（推荐）

如果你的开发环境支持 AI Agent 技能（如 Codex / Antigravity / T3 Code 等），只需要把仓库里的 `.agents/skills/e2e-project-init` 和 `.agents/skills/test-platform` 目录放进你的项目或个人技能目录，然后在新建的自动化仓库根目录里，直接把下面这段话填好发给 AI 助手：

```text
请使用 $e2e-project-init 帮我初始化当前 UI 自动化仓库：
- 项目标识（project_key）: mall-trade
- 项目名称（project_name）: 商城交易中心
- 自动化仓库标识（repo_key）: mall-trade-e2e
- Git 仓库地址: https://gitlab.example.com/qa/mall-trade-e2e.git
- 默认分支: main
- 用例写法: 双引擎（同时使用 Playwright 和 Midscene YAML）
- 测试环境: test, staging
- 默认责任人: qa-commerce
```

AI 助手会严格按下面的标准流程，自动帮你把目录搭好、在 Test Platform 上建好项目并绑上仓库、写好首批示例用例并跑完验收。如果清单里有需要你亲自填写的敏感密码，AI 只会列出缺失的**变量名**，提醒你到平台页面手工补填，全程不碰你的明文密码。

---

### 5. 手工逐步操作指南（共 6 步，可直接复制命令）

如果你想自己动手一步步操作，或者排查某一步的细节，按以下 6 步顺序执行即可。

#### 第 1 步：准备好基础工具与平台地址

> **这一步做什么**：确认本机装好了运行环境，装好连接 Test Platform 的命令行工具 `tp`，并告诉终端平台网址是什么。

确认本机已安装 Node.js（20 及以上）、pnpm、Python（3.10 及以上），然后执行：

```bash
# 1. 安装 Test Platform 命令行工具 tp（本机首次接入执行一次即可）
python3 -m pip install /path/to/test-platform/.agents/skills/test-platform/scripts

# 2. 在当前终端设置 Test Platform 平台地址
# 说明：正式/团队环境必须使用 https://；仅本机开发调试允许 http://127.0.0.1:8000
export TP_URL=https://testhub.example.com
```

#### 第 2 步：安装统一 SDK，一键生成标准目录和配置文件

> **这一步做什么**：拉取公司统一的 `@company/e2e-sdk`，自动建好标准五层目录、规范检查配置、接入清单模板和常用脚本命令。

在你的新自动化仓库根目录执行：

```bash
# 1. 初始化项目并安装核心依赖（如果还要用 AI 自然语言 YAML 用例，再追加 @midscene/test @midscene/web）
pnpm init
pnpm add @company/e2e-sdk
pnpm add -D @playwright/test zod
npx playwright install chromium

# 2. 一键初始化标准目录和模板文件（把下面的标识和中文名替换成你自己的产品）
npx e2e-init . \
  --project-key mall-trade \
  --project-name "商城交易中心" \
  --repo-key mall-trade-e2e
```

**看到什么算成功**：终端打印 `✅ Five-layer E2E workspace initialized!`，并且仓库里多出下面这些文件（已有文件不会被覆盖）：

```text
mall-trade-e2e/
├── .env.example             # 环境变量示例清单（只放变量名，绝不放真实密码，可提交）
├── .gitignore               # 已自动屏蔽 artifacts/、.env、.env.tp-state 等禁止入库文件
├── onboarding.json          # 给 Test Platform 用的接入清单（无明文密码，可提交）
├── package.json             # 已内置 lint / test:pw / catalog:upload / report / ci 快捷命令
├── eslint.config.mjs        # 代码规范自动检查配置
├── playwright.config.ts     # Playwright 配置（绑定平台后自动开启实时进度上报）
├── midscene.config.ts       # Midscene AI 用例配置
├── contexts/global.md       # 给 AI 看的全局业务说明
├── nodes/sample-nodes.ts    # 产品线公共操作节点示例
├── specs/sample/example.spec.ts   # Playwright 示例用例
├── cases/sample/example.yaml      # Midscene YAML 示例用例
└── artifacts/               # 临时报告与截图目录（严禁提交到 Git）
```

> **贴心提醒**：建议顺手把公司规范 `AGENTS.md`、`.agents/rules/` 和 `.agents/skills/` 一并复制到新仓库，这样后面团队其他人或 AI 帮你写用例时都会自动遵守同一套规矩。

#### 第 3 步：在 Test Platform 自动建好产品项目并关联当前仓库

> **这一步做什么**：让 Test Platform 认识这个新产品项目和自动化仓库，并在本地生成绑定名片 `.test-platform.json`。绑定完成后，后面所有测试运行都会自动归属到这个项目下。

先查一下平台上是不是已经有同名项目，避免重复建或撞名：

```bash
tp lookup mall-trade
```

然后按你的实际情况，从下面 **3 种场景任选 1 种**执行：

- **场景 A（推荐）：建项目的同时把必填环境变量清单一起建好**
  *适用条件*：平台管理员已给你配置了接入凭证文件（`TP_TOKEN_FILE`）。
  先打开仓库里的 `onboarding.json`，核对需要的变量名（如 `BASE_URL`、`E2E_USER`、`E2E_PASSWORD`）和适用环境，**注意不要在里面填密码明文**，然后执行：
  ```bash
  export TP_TOKEN_FILE=/run/secrets/testhub-provision
  tp onboard onboarding.json --bind \
    --repo-key mall-trade-e2e \
    --git-url https://gitlab.example.com/qa/mall-trade-e2e.git \
    --branch main
  ```
  执行后会打印出新建的项目 ID、新增变量列表、以及还缺值的变量名（`missing`）。请打开 Test Platform 的「**项目配置 → 环境变量**」，把 `missing` 里的密码补填进去即可。

- **场景 B：先在平台建好产品项目并关联仓库，环境变量稍后再到网页上配**
  *适用条件*：手头暂时没有接入凭证，只想先把项目空间和仓库关联建好。
  ```bash
  tp register-project mall-trade \
    --name "商城交易中心" \
    --description "商城交易中心 UI 自动化项目" \
    --bind \
    --repo-key mall-trade-e2e \
    --git-url https://gitlab.example.com/qa/mall-trade-e2e.git \
    --branch main
  ```

- **场景 C：产品项目之前已经在平台上建过了，现在只是新挂一个自动化仓库**
  ```bash
  tp lookup mall-trade --bind
  tp register-repo mall-trade-e2e \
    --git-url https://gitlab.example.com/qa/mall-trade-e2e.git \
    --branch main
  ```

**看到什么算成功**：根目录生成了 `.test-platform.json`，内容只有下面两个公开字段（可以放心提交到 Git）：

```json
{
  "project_key": "mall-trade",
  "project_id": "0123456789abcdef0123456789abcdef"
}
```

#### 第 4 步：编写第一批业务冒烟用例

> **这一步做什么**：把模板里的示例替换成你产品真正的核心主流程（建议先写 1–3 条核心冒烟用例跑通闭环）。

- **写 Playwright 用例**（放在 `specs/<模块名>/<功能名>.spec.ts`）：
  ```ts
  import { expect, step, tagCase, test } from '@company/e2e-sdk/playwright';

  test('订单结算 - 登录后核对金额并提交', async ({ page }) => {
    // 1. 声明所属模块和责任人（方便平台按模块统计、挂了知道找谁）
    await tagCase({
      module: 'checkout',
      owner: 'qa-commerce',
      feature: '订单结算',
      severity: 'critical',
      tags: ['p0', 'smoke'],
    });

    // 2. 按业务步骤组织操作（SDK 会自动给每一步截图，密码框自动打码成 ******）
    await step('登录测试账号', async () => {
      await page.goto('/login');
      await page.locator('#username').fill(process.env.E2E_USER!);
      await page.locator('input[type="password"]').fill(process.env.E2E_PASSWORD!);
      await page.getByRole('button', { name: '登录' }).click();
      await expect(page).toHaveURL(/dashboard/);
    });
  });
  ```
- **写 AI 自然语言 YAML 用例**（放在 `cases/<模块名>/<用例名>.yaml`）：
  - 文件顶部写清 `meta.module`（模块）和 `meta.owner`（责任人）。
  - 密码一律用 `${E2E_PASSWORD}` 占位，不能写死明文。
  - 登录、打开网页等通用动作直接用 SDK 自带的 `common.*` 节点，页面背景规矩写进 `contexts/<模块名>.md`。

> **起名小贴士**：
> - 用例标题建议 **10–25 个字**，格式用 `场景 - 干什么并验证什么`（例如：`订单结算 - 核对金额并提交`），报告里一眼就能看懂，不会被截断。
> - 如果某条用例专门测“输错密码弹错误提示”这类**负向场景**，记得加上标签 `tags: ['negative']`，避免 AI 巡检把预期内的报错误判成线上 Bug。

#### 第 5 步：本地跑通“规范检查 → 用例同步 → 执行测试 → 报告自动上报”

> **这一步做什么**：把整条自动化链路在本地真刀真枪验一遍，确认代码合规，并且 Test Platform 上能看到你的用例和回放报告。

本地调试时，可以先照着 `.env.example` 在本机建一份 `.env` 填上测试环境地址和账号（**千万别提交到 Git**），也可以用同步令牌执行 `tp pull --env test` 拉取非隐藏配置。确认当前终端已经设置了 `TP_URL` 后，依次跑这 4 条命令：

```bash
# 1. 跑规范检查（必须 0 报错才能往下走）
npx e2e-lint --strict

# 2. 把仓库里的用例目录同步到 Test Platform
npx e2e-catalog --name "商城交易中心" --upload

# 3. 跑 Playwright 冒烟用例（执行过程中，平台会自动出现“执行中”的实时进度）
pnpm run test:pw

# 4. 生成融合报告并自动上报到 Test Platform（同时自动汇总 AI 成本与耗时）
npx e2e-report --name "商城交易中心 E2E 自动化报告"
```

**怎么确认这一步彻底成功了？看以下 4 处结果**：
1. 终端出现 `Platform Sync : synced <N> case(s)` → 说明用例清单已上平台。
2. 终端出现 `Platform Report : uploaded runKey=... -> /ui-runs/.../report` → 说明报告已自动入库。
3. 打开 Test Platform 网页检查三个页面：
   - **项目配置 → 自动化仓库配置**：能看到你的仓库 `mall-trade-e2e`。
   - **自动化用例目录**：左侧树里能点开看你的模块、用例和步骤。
   - **执行计划与报告**：列表顶部出现刚才跑的批次，点开能流畅查看操作截图回放。
4. 最后核对一下本机待提交文件，确保没有把临时报告或 `.env` 误加进 Git：
   ```bash
   git status --short
   ```

#### 第 6 步：接入 GitLab CI 流水线（做到无人值守、免明文密码运行）

> **这一步做什么**：把自动化接到日常发版或定时回归流水线里，让流水线每次执行时自动向 Test Platform 领一张“临时通行证”拿到加密账号密码，跑完自动把报告推回平台。

1. **在平台开通流水线授权**：打开 Test Platform「**项目配置 → 环境变量 → 访问令牌 → GitLab CI 作业授权**」，填入该仓库的 **GitLab 数字项目 ID** 和对应的环境名（比如 `staging`），保持默认的“仅允许受保护分支/标签”即可。
2. **在仓库根目录新建 `.gitlab-ci.yml`**（完整模板见 [标准化模板文件](../.agents/skills/e2e-project-init/references/onboarding-templates.md)）：
   ```yaml
   stages:
     - lint
     - test

   variables:
     TP_URL: https://testhub.example.com
     E2E_ENV: staging

   # 阶段一：规范检查，不合规直接挡在合并之前
   e2e_lint_gate:
     stage: lint
     image: registry.example.com/qa/e2e-runner:latest
     script:
       - pnpm install --frozen-lockfile
       - npx e2e-lint --strict

   # 阶段二：安全取密 -> 同步用例目录 -> 跑测试 -> 自动上报报告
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
   > **安全红线**：流水线脚本里禁止打开命令调试回显（`set -x`），禁止打印所有环境变量（`env` / `printenv`），也禁止把 `.env` 当作构建产物归档。

---

### 6. 老项目（存量仓库）怎么平滑迁移？

如果团队手上已经有写好的 Playwright 或 Midscene 老仓库，不需要推倒重来，按下面 4 步改造即可接入：

1. **目录归位**：把现有 Playwright 脚本移到 `specs/<模块名>/`，YAML 用例移到 `cases/<模块名>/`，分散在提示词里的业务背景整理到 `contexts/global.md` 和 `contexts/<模块名>.md`，把 `artifacts/` 加入 `.gitignore`。
2. **Playwright 改造**：把脚本顶部的 `@playwright/test` 替换成 `@company/e2e-sdk/playwright`，给每条用例补上 `tagCase({ module, owner })`，把零散点击操作按业务阶段包进 `await step('...')`，删掉以前手工写的截图和录视频代码（SDK 已经全自动接管）。
3. **Midscene 改造**：把通用登录、跳转换成 SDK 自带的 `createStandardNodes`，产品线自定义节点补齐中文 `title`，统一经过 SDK 的录制装饰器注册。
4. **绑定并验收**：按上面第 3 步把老仓库绑到 Test Platform，再跑一遍第 5 步确认规范全绿、报告成功入库即可。

---

### 7. 遇到报错怎么办？（常见问题速查表）

| 你看到的提示或现象 | 常见原因 | 怎么解决 |
| :--- | :--- | :--- |
| `tp onboard` 提示 **HTTP 401** | 没配置接入凭证 `TP_TOKEN_FILE`，或错把同步/运行令牌当成了接入令牌 | 找平台管理员获取接入凭证路径；如果只是先建项目和绑仓库，直接改用第 3 步的**场景 B**（`tp register-project`） |
| 提示 **“本地已绑定不同项目，拒绝覆盖”** | 仓库里已经有一份 `.test-platform.json`，指向了另一个项目 | 不要直接强行覆盖；先和项目负责人核对到底该归属哪个项目，确认后再人工调整 |
| `tp register-repo` 提示 **HTTP 409** | 这个仓库标识（`repo_key`）已经被平台上的其他项目占用了 | 换一个不重复的标识（建议用 `<项目标识>-e2e`），或先去平台把旧归属解绑 |
| 跑完测试，Test Platform 上看不到报告 | 终端没配 `TP_URL`，或者填的线上地址不是 `https://`，或者缺少 `.test-platform.json` | 确认 `echo $TP_URL` 有值且正式环境为 `https://`，并确认仓库根目录有 `.test-platform.json` |
| 规范检查报 `no-hardcoded-secrets` | 代码或 YAML 里写死了密码、Token 或 API Key | 把密码移到 Test Platform「环境变量」里（选“保存后不可查看”），代码里改成读取环境变量 |
| `tp run` 提示 **HTTP 409 缺少必填变量** | 清单里标了“运行前必须填写”的某个变量，在当前环境还没填值 | 打开 Test Platform「项目配置 → 环境变量」，切换到对应环境补填即可 |

---

### 8. 附录：上线验收签核表与配套资料

#### 产品线接入验收签核表（供测试 Leader 与项目负责人核对）

| 验收项 | 负责角色 | 完成确认 |
| :--- | :--- | :---: |
| Test Platform 已建好产品项目，且“自动化仓库配置”已显示本仓库 | 测试负责人 | ☐ |
| 仓库已提交 `.test-platform.json`（只含项目标识和 ID）与无明文密码的 `onboarding.json` | 测试负责人 | ☐ |
| 运行 `npx e2e-lint --strict` 达到 **0 报错** | 测试负责人 | ☐ |
| `e2e-catalog --upload` 与 `e2e-report` 已成功上报，平台上能正常看用例树和步骤回放 | 测试负责人 | ☐ |
| 账号密码均设为“保存后不可查看”，GitLab CI 已开通授权且代码库中无 `.env` / 密钥 | 平台管理员 & 测试负责人 | ☐ |

#### 相关资料索引

- **AI 一键初始化总控技能**：[`.agents/skills/e2e-project-init/SKILL.md`](../.agents/skills/e2e-project-init/SKILL.md)
- **Test Platform 接入与环境变量同步技能**：[`.agents/skills/test-platform/SKILL.md`](../.agents/skills/test-platform/SKILL.md)
- **配置中心权限、环境变量规则与安全说明**：[`docs/configuration.md`](configuration.md)
- **日常用例编写与报告排查技能（Midscene 仓库内）**：`e2e-sdk-onboarding`、`e2e-playwright-authoring`、`e2e-yaml-authoring`、`e2e-report-and-platform`
