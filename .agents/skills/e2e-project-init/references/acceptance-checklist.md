# 项目初始化验收与常见报错排查清单

## 一、上线前必检清单（逐项确认打勾）

### 1. Test Platform 项目与仓库关联
- [ ] 在 Test Platform「项目配置」中能看到本产品项目，且中英文名称无误。
- [ ] 在 Test Platform「项目配置 → 自动化仓库配置」中能看到本仓库的 `repo_key`、Git 地址与默认分支。
- [ ] 仓库根目录已生成 `.test-platform.json`，且**仅包含** `project_key` 与 `project_id` 两个公开字段。
- [ ] 若用清单初始化了必填变量：已前往平台「环境变量」补填缺失值，密码类均为“保存后不可查看”（`masked_and_hidden`），生产凭据已开启“限制读取”（`protected`）。

### 2. 标准目录结构与代码规范检查
- [ ] 仓库符合标准五层目录：`cases/`、`specs/`、`contexts/global.md`、`nodes/`、`artifacts/`。
- [ ] `.gitignore` 已屏蔽 `artifacts/`、`.env`、`.env.tp-state`、`.midscene/`。
- [ ] 运行 `npx e2e-lint --strict` 结果为 **0 报错**。

### 3. 自动上报闭环验证
- [ ] 运行 `npx e2e-catalog --upload` 成功，在 Test Platform「自动化用例目录」能看到模块树和步骤。
- [ ] 运行 `pnpm run test:pw` 时，Test Platform「执行计划与报告」实时创建并更新了本次批次进度。
- [ ] 运行 `npx e2e-report` 后终端打印 `Platform Report: uploaded runKey=... -> /ui-runs/.../report`。
- [ ] 在 Test Platform 点开该批次报告，能看到汇总数据和每一步的操作截图回放，无断图。
- [ ] 确认报告中不含本机绝对路径：`grep -rn "/Users/\|/home/\|file://" artifacts/allure-report/replay-data/` 输出为空。

### 4. 安全入库复核
- [ ] `git status` 中不包含 `.env`、`.env.tp-state`、`artifacts/` 或任何令牌、私钥文件。
- [ ] `.env.example` 与 `onboarding.json` 中没有任何真实密码、Token 或 API Key。

---

## 二、常见报错与处理办法

| 看到的现象 / 报错 | 常见原因 | 处理办法 |
| :--- | :--- | :--- |
| `tp onboard` 提示 `HTTP 401` | 没配置接入凭证 `TP_TOKEN_FILE`，或误用了同步/运行令牌 | 联系平台管理员挂载可信路径的 `provision` 接入凭证；如果只建项目元数据，改用 `tp register-project` |
| 提示 `本地已绑定不同项目，拒绝覆盖` | 当前仓库已有 `.test-platform.json` 指向另一个项目 | 不要盲目覆盖；先和项目负责人确认归属后再手动处理差异 |
| `tp register-repo` 提示 `HTTP 409` | 该 `repo_key` 已经被其他产品项目占用 | 更换不重复的 `repo_key`（建议 `<project_key>-e2e`），或先在平台解绑旧仓库 |
| 跑完 `e2e-report` 平台上看不到报告 | 没设置 `TP_URL`，或线上地址不是 `https://`，或缺少 `.test-platform.json` | 检查 `echo $TP_URL`（线上须为 `https://`，仅本机调试允许 `http://127.0.0.1`）以及 `.test-platform.json` |
| `e2e-lint` 报 `no-direct-playwright-import` | 在 `specs/` 中直接写了 `from '@playwright/test'` | 改为 `import { test, expect, step, tagCase } from '@company/e2e-sdk/playwright'` |
| `tp run` 提示 `HTTP 409 缺少必填变量` | 清单里标记为必填的变量在当前环境还没填值 | 打开 Test Platform「项目配置 → 环境变量」，切到对应环境补填值 |
