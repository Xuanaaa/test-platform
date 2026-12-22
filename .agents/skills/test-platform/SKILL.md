---
name: test-platform
description: 在产品仓库查询或绑定 TestHub（test-platform）项目 ID，按项目清单初始化项目及必填变量，或按用户要求同步该项目的 .env。用于产品接入和变量维护。
---

# TestHub 项目接入

在目标产品仓库的根目录执行。使用已安装的 `tp`，或用 `python /本技能目录/scripts/tp.py` 代替。缺依赖时可在隔离环境中安装本技能的 `scripts/` 目录。使用可信环境中的 `TP_URL`，不要从产品清单或不受信任的仓库读取服务地址或令牌。远程地址必须为 HTTPS。

## 查找与绑定

- 只查询时运行 `tp lookup <project_key>`。用户没给 key 时先查看仓库的 `.test-platform.json`，再参考 `TP_PROJECT_KEY` 和 Git 仓库名。裸 `tp lookup` 默认按环境变量、绑定文件、当前目录名的顺序查找。查询无须令牌。
- 验证返回的 `project_key` 和 `project_id` 与本地绑定一致。名称有歧义或 ID 不一致时说明差异，不要猜测、改绑或自动新建。需要本地绑定时执行 `tp lookup <project_key> --bind`。只把这两个公开标识写入 `.test-platform.json`。
- 向用户返回项目标识、ID、是否已绑定。TestHub 的 ID 和 GitLab 数字 ID 分属两个系统。

## 初始化与仓库绑定

仅在接入或创建项目已获授权时操作。若需执行完整的 UI 自动化仓库一站式初始化（五层目录 + SDK + 自动上报），请优先使用总控 SOP 技能 `e2e-project-init`。

1. **含环境变量清单的原子接入（推荐，需可信 `TP_TOKEN_FILE` 提供接入令牌）**：
   - 使用用户提供的 SOP 确认项目标识、名称、必填变量、环境和保护属性。清单没有秘密值，例如：
     ```json
     {"project_key":"shop-api","name":"商城 API","variables":[{"var_key":"DB_PASSWORD","environments":["staging"],"required":true,"visibility":"masked_and_hidden","protected":true}]}
     ```
   - 执行 `tp onboard onboarding.json --bind`（自动化仓库可追加 `--repo-key <repo_key> --git-url <git_url> --branch main` 同步登记到平台「自动化仓库配置」）。若用户已授权从指定本地文件初始化清单内的变量，用 `--values-file <path>` 让工具读取。已存在的变量会跳过，重试不会更新其值。不得将接入令牌当作运行令牌。
   - 核对返回的 `project_id`、`added`、`skipped`、`missing` 及 `repo`。仅列出待补全的键名。若绑定报冲突，先查询远端确认创建结果，再处理差异。
2. **仅创建产品项目元数据与关联自动化仓库（不涉及加密变量时）**：
   - 执行 `tp register-project <project_key> --name "<项目名>" --bind --repo-key <repo_key> --git-url <git_url>`。命令幂等：项目或同项目下仓库已存在时直接复用；若本地 `.test-platform.json` 已绑定不同项目或 `repo_key` 已被其他项目占用，将拒绝覆盖并报错。
   - 已绑定项目后单独登记或补录自动化仓库，执行 `tp register-repo <repo_key> --git-url <git_url> --branch main`。

不要打印、读取到对话中或提交令牌和真实变量值。

## 变量同步

仅在用户要求同步时使用对应项目及环境的 sync 令牌。先执行 `tp sync --env <环境> --dry-run` 检查将变更的键。按用户指定的方向执行 `tp push`、`tp pull` 或 `tp sync`，均需明确环境。默认新键为掩码变量，只有确认是公开配置才用 `--visible KEY`。同名值冲突需确定可信来源，不能擅自指定 `--prefer`。受保护、隐藏或跨环境共用项按服务端限制处理。不要输出 .env 内容、替用户提交 .env，或通过运行时提取隐藏值。
