# UI 自动化项目初始化标准模板

以下模板均不包含任何真实密码、Token 或生产凭据，可直接复制并替换占位符后提交入库。

## 1. `onboarding.json`（Test Platform 产品接入清单）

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
      "description": "被测环境入口地址，负责人：qa-commerce"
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
      "description": "自动化测试账号密码，保存后不可查看，季度轮换"
    },
    {
      "var_key": "MIDSCENE_MODEL_API_KEY",
      "environments": ["test", "staging"],
      "visibility": "masked_and_hidden",
      "protected": true,
      "required": false,
      "description": "视觉/诊断大模型 API Key（启用 Midscene 或 AI 归因时必填）"
    }
  ]
}
```

## 2. `.test-platform.json`（由 `tp` CLI 自动生成，可提交入 Git）

```json
{
  "project_key": "mall-trade",
  "project_id": "0123456789abcdef0123456789abcdef"
}
```

> 严禁在 `.test-platform.json` 中手动写入 `TP_URL`、`TP_TOKEN` 或任何环境密钥。

## 3. `.env.example`（可提交示例，禁止填写真实密钥）

```dotenv
BASE_URL=https://staging.example.com
E2E_ENV=staging
E2E_USER=qa-demo
E2E_PASSWORD=
MIDSCENE_MODEL_BASE_URL=
MIDSCENE_MODEL_NAME=
MIDSCENE_MODEL_API_KEY=
```

## 4. `.gitlab-ci.yml`（接入 Test Platform 加密配置 + 自动上报）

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
    # 1. 同步静态用例资产目录到 Test Platform
    - npx e2e-catalog --upload --git-url "$CI_PROJECT_URL" --branch "$CI_COMMIT_REF_NAME"
    # 2. 通过 tp run 安全注入加密变量执行双引擎测试（禁止 set -x / printenv）
    - |
      TEST_EXIT=0
      tp run --env "$E2E_ENV" -- pnpm run test:pw || TEST_EXIT=$?
      # 若启用 Midscene YAML：
      # tp run --env "$E2E_ENV" -- pnpm run test:midscene || TEST_EXIT=$?
      # 3. 无论用例是否失败，均生成融合报告并自动上报至 Test Platform
      tp run --env "$E2E_ENV" -- npx e2e-report \
        --name "${CI_PROJECT_NAME} E2E #${CI_PIPELINE_ID}" \
        --run-key "gl-${CI_PIPELINE_ID}" \
        --branch "$CI_COMMIT_REF_NAME" \
        --env "$E2E_ENV"
      exit $TEST_EXIT
```
