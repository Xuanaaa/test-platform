# 项目初始化验收与故障排查清单

## 一、初始化完成必检项（逐项打勾）

### 1. Test Platform 关联核验
- [ ] Test Platform「项目配置」中可见对应产品项目（`project_key` 与 `name` 准确）。
- [ ] Test Platform「项目配置 → 自动化仓库配置」中可见本仓库 `repo_key`、`git_url` 与默认分支。
- [ ] 仓库根目录已生成 `.test-platform.json`，且**仅包含** `project_key` 与 `project_id`。
- [ ] 若初始化了必填环境变量：已在「项目配置 → 环境变量」补全 `missing` 列表中的值，密码类为 `masked_and_hidden`，生产凭据开启 `protected`。

### 2. 五层仓库架构与门禁核验
- [ ] 目录符合五层边界：`cases/`、`specs/`、`contexts/global.md`、`nodes/`、`artifacts/`。
- [ ] `.gitignore` 已忽略 `artifacts/`、`.env`、`.env.tp-state`、`.midscene/`。
- [ ] `npx e2e-lint --strict` 输出 **0 Error**。

### 3. 自动上报端到端核验
- [ ] `npx e2e-catalog --upload` 成功，Test Platform「自动化用例目录」展示用例树与步骤。
- [ ] `pnpm run test:pw` 执行时，Test Platform「执行计划与报告」实时创建并更新运行批次。
- [ ] `npx e2e-report` 输出 `Platform Report: uploaded runKey=... -> /ui-runs/.../report`。
- [ ] 在 Test Platform 打开该报告链接，能正常查看汇总数据与 75% 宽度回放抽屉。
- [ ] 执行 `grep -rn "/Users/\|/home/\|file://" artifacts/allure-report/replay-data/` 输出为空（零绝对路径）。

### 4. 安全与入库核验
- [ ] `git status` 未追踪 `.env`、`.env.tp-state`、`artifacts/`、任何令牌或私钥文件。
- [ ] `.env.example` 与 `onboarding.json` 不包含任何真实密码、Token 或 API Key。

## 二、常见故障与排查

| 现象 | 常见原因 | 解决方案 |
| :--- | :--- | :--- |
| `tp onboard` 返回 `HTTP 401` | 未配置 `TP_TOKEN_FILE` 或使用了非 `provision` 令牌 | 联系平台负责人通过可信路径挂载 `provision` 令牌，或仅需建项目元数据时改用 `tp register-project` |
| `tp lookup/onboard` 提示 `本地已绑定不同项目` | 当前目录已有 `.test-platform.json` 指向另一项目 | 禁止盲目覆盖；先核对 `.test-platform.json` 与负责人确认后再手动处理差异 |
| `tp register-repo` 返回 `HTTP 409` | 该 `repo_key` 已绑定在其他产品项目下 | 确认是否命名冲突，更换唯一 `repo_key` 或先在平台解绑旧归属 |
| `e2e-report` 未自动上报到平台 | 未设置可信 `TP_URL`（或远程 URL 使用了非 HTTPS）或缺少 `.test-platform.json` | 检查 `echo $TP_URL`（远程须为 `https://`，仅本机回环允许 `http://`）以及 `.test-platform.json` 格式 |
| `e2e-lint` 报 `no-direct-playwright-import` | 在 `specs/` 直接从 `@playwright/test` 导入 | 改为 `import { test, expect, step, tagCase } from '@company/e2e-sdk/playwright'` |
| `tp run` 返回 `HTTP 409 缺少必填变量` | 某 `required: true` 变量尚未在平台配置值 | 打开 Test Platform「项目配置 → 环境变量」选择对应环境补填该变量值 |
