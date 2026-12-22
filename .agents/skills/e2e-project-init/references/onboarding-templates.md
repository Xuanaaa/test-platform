# UI 自动化项目初始化标准模板

以下模板均不包含任何真实密码、令牌或生产密钥，可直接复制、替换成自己产品的名称与标识后提交进 Git。

## 1. `onboarding.json`（Test Platform 产品接入清单）

> 用途：供 `tp onboard` 一次性在平台建好产品项目和必填环境变量占位；密码类变量只声明名称和属性，不写明文值。

```json
{
  "project_key": "mall-trade",
  "name": "商城交易中心",
  "description": "商城交易中心 UI 自动化项目接入清单",
  "variables": [
    {
      "var_key": "BASE_URL",
      "environments": ["test", "staging"],
      "visibility": "visible",
      "required": true,
      "description": "被测环境入口网址，负责人：qa-commerce"
    },
    {
      "var_key": "E2E_USER",
      "environments": ["test", "staging"],
      "visibility": "visible",
      "required": true,
      "description": "自动化测试账号，负责人：qa-commerce"
    },
    {
      "var_key": "E2E_PASSWORD",
      "environments": ["test", "staging"],
      "visibility": "masked_and_hidden",
      "protected": true,
      "required": true,
      "description": "自动化测试账号密码（保存后不可查看，按季度轮换）"
    },
    {
      "var_key": "MIDSCENE_MODEL_API_KEY",
      "environments": ["test", "staging"],
      "visibility": "masked_and_hidden",
      "protected": true,
      "required": false,
      "description": "AI 视觉/失败排查模型密钥（启用 Midscene 或 AI 归因时填写）"
    }
  ]
}
```

## 2. `.test-platform.json`（由 `tp` 工具自动生成，可放心提交进 Git）

```json
{
  "project_key": "mall-trade",
  "project_id": "0123456789abcdef0123456789abcdef"
}
```

> 切勿往 `.test-platform.json` 里手动写入平台地址（`TP_URL`）、令牌（`TP_TOKEN`）或密码。

## 3. `.env.example`（可提交的变量示例文件，密码留空）

```dotenv
BASE_URL=https://staging.example.com
E2E_ENV=staging
E2E_USER=qa-demo
E2E_PASSWORD=
MIDSCENE_MODEL_BASE_URL=
MIDSCENE_MODEL_NAME=
MIDSCENE_MODEL_API_KEY=
```

## 4. `.gitlab-ci.yml`（流水线安全取密 + 自动上报标准模板）

```yaml
stages:
  - lint
  - test

variables:
  TP_URL: https://testhub.example.com
  E2E_ENV: staging

# 阶段一：规范检查，不合规直接拦在合并之前
e2e_lint_gate:
  stage: lint
  image: registry.example.com/qa/e2e-runner:latest
  script:
    - pnpm install --frozen-lockfile
    - npx e2e-lint --strict

# 阶段二：流水线向平台申请临时身份 -> 同步用例目录 -> 执行测试 -> 自动上报报告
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
    # 1. 同步静态用例目录到 Test Platform
    - npx e2e-catalog --upload --git-url "$CI_PROJECT_URL" --branch "$CI_COMMIT_REF_NAME"
    # 2. 通过 tp run 安全注入加密变量跑测试（严禁在脚本里开启 set -x 或打印环境变量）
    - |
      TEST_EXIT=0
      tp run --env "$E2E_ENV" -- pnpm run test:pw || TEST_EXIT=$?
      # 若启用了 Midscene YAML，取消下面这行注释：
      # tp run --env "$E2E_ENV" -- pnpm run test:midscene || TEST_EXIT=$?
      # 3. 无论用例是否失败，均生成融合报告并自动上报到 Test Platform
      tp run --env "$E2E_ENV" -- npx e2e-report \
        --name "${CI_PROJECT_NAME} E2E #${CI_PIPELINE_ID}" \
        --run-key "gl-${CI_PIPELINE_ID}" \
        --branch "$CI_COMMIT_REF_NAME" \
        --env "$E2E_ENV"
      exit $TEST_EXIT
```
