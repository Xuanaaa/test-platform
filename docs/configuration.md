# 配置维护与产品接入规范

## 生效规则

直接打开“项目配置 → 环境变量”或访问 `/settings?tab=env`。所有平台访问者默认都有管理权限，无需登录或输入管理令牌。项目标题旁可复制完整的 TestHub 项目 ID。

进入页面或切换项目时默认选中 **Test**。四个常用环境为 DEV、Test、Stage、Prod，新项目对应的环境名依次为 `dev`、`test`、`staging`、`prod`。已有项目使用 `stage` 或名称大小写不同时，页面沿用已有名称。如果两个名称同时存在，优先在常用入口显示标准名称，另一个可从“其他环境”单独查看。历史上的 `default` 和 `pre-prod` 也保留在“其他环境”。CI 和容器须使用准确的环境名，可从当前环境的“接入与同步”中复制 `TP_ENV`。

新增变量时默认勾选当前环境。例如，Test 和 Stage 地址不同，就在两个环境各新增一次 `API_BASE_URL`。地址相同时，新增一次并勾选两个环境，之后修改会同时影响这两个环境。

列表按当前环境展示，每个键只显示一行。展开“其他同名配置”可维护被覆盖的值。搜索和来源筛选只匹配当前显示的配置。列表包括限制读取的变量，作业运行时只对已获授权的配置按下表从上到下覆盖。

| 顺序 | 层级 | 环境 | 用例 |
| --- | --- | --- | --- |
| 1 | 全平台 | 全部 `*` | 通用时区 |
| 2 | 全平台 | 指定环境 | 多个测试环境共用的代理地址 |
| 3 | 单项目 | 全部 `*` | 某个产品的服务名 |
| 4 | 单项目 | 指定环境 | 某个产品的生产数据库地址 |

一条配置可选择多个环境，共用同一份值、属性和版本。需要独立轮换时，分别建多条同名配置。同一层级的同名键在同一指定环境只允许一条，重叠时整次写入返回 409。全部环境的默认值可以与指定环境的覆盖值并存。环境名大小写敏感，支持 `review/42` 这样的具体名称。仅 `*` 表示通配，不解析 `review/*`。

键名使用字母、数字和下划线，首字符不能是数字，最长 128 字符。推荐大写。值最多 10,000 字符，禁止 NUL。保留 `TP_TOKEN`、`TP_TOKEN_FILE`、`TP_PROJECT_ID`、`TP_PROJECT_KEY` 给工具使用。

### 保存后如何查看变量值

| 页面选项 | 接口字段 `visibility` | 使用方式 |
| --- | --- | --- |
| 直接显示 | `visible` | 打开列表即可查看，适合网址等普通配置 |
| 点击后查看 | `masked` | 默认用圆点遮住。有权限的人可以点击查看 15 秒，切换环境时立即收起。允许使用有相应权限的同步令牌拉取 |
| 保存后不可查看 | `masked_and_hidden` | 适合密码和密钥。管理、同步和接入接口均不能读回，只能换新值。获授权的作业或容器仍可在运行时使用 |

后两种方式要求至少 8 个字符，不得含空白或等于自身键名。“保存后不可查看”只能在创建时设置，保存后不能改成其他方式。“点击后查看”改为“直接显示”需重新输入值。

### 使用规则

- **限制读取**（`protected`）只发给来自受保护分支或标签的 GitLab 作业，或显式授权的可信部署。同步令牌无法读写受保护值。保护范围取自服务端授权，不接受请求自行声明分支状态。未授权的受保护项不参与覆盖或必填检查，生产环境建议绑定时同时限制分支和标签。
- **允许引用其他变量**（`expand`）仅对“直接显示”的值开放。运行时按最终集合解析 `$KEY`、`${KEY}`，用 `$$` 表示美元符号。不会执行 shell 命令。引用不存在、未授权、形成循环或引用文件变量时拒绝启动。管理和同步呈现原始模板。
- **文件**类型在运行容器内生成权限为 0600 的临时文件，进程拿到其路径。正常退出后删除。**运行前必须填写**（`required`）允许先创建占位符，缺值时整个取值请求失败，只报告缺失键名。

## 平台权限接入点

当前未建立本地账号、角色或登录会话。**所有能访问管理接口的人都能修改变量、查看设为“点击后查看”的值和签发运行令牌**。隐藏值仍不能通过管理页读回，但持有合适运行令牌的调用者能在运行时获取它们。对接统一权限前，只在可信网络使用，或由网关限制人员和来源。加密传输不能替代身份校验。

[配置权限依赖](../backend/app/services/config_permissions.py) 的 `get_config_permissions(request, project_id)` 是管理接口的统一接入点。后端每次请求都重新检查授权。未来可以直接替换函数实现，或在应用装配时注册 FastAPI 依赖覆盖。由统一平台验证当前用户并计算该项目的权限。不要直接信任客户端提交的用户、角色或权限字段。接入后若上游不可用应拒绝访问。

```python
from fastapi import Request
from app.services.config_permissions import ConfigPermissions, get_config_permissions

# 示例中的 company_auth 由企业身份服务提供，返回已验证的权限对象
async def company_permissions(request: Request, project_id: str) -> ConfigPermissions:
    grants = await company_auth.config_grants(request, project_id)
    return ConfigPermissions.model_validate(grants)

app.dependency_overrides[get_config_permissions] = company_permissions
```

| 返回字段 | 授权范围 |
| --- | --- |
| `read` | 读取变量列表和可见值，其他管理操作也要求此权限 |
| `write_project`、`write_global` | 分别新增、编辑、删除项目和全平台变量 |
| `reveal_project`、`reveal_global` | 分别显式查看项目和全平台设为“点击后查看”的值，不包含隐藏值 |
| `manage_access` | 管理 GitLab 作业授权、签发和撤销同步及运行令牌 |

默认依赖显式授予全部权限。自定义提供方返回的 `ConfigPermissions` 中未指定的字段默认为关闭。变量列表的加密响应包含 `permissions`，页面据此显示操作入口。前端使用同源请求，后续可沿用统一平台的会话。默认管理接口拒绝带有 Authorization 头的自动化调用。

## 首次启用与升级

后端引导信息保留在部署环境中。数据库连接、配置密钥文件和可信 GitLab 签发方必须在读取业务变量之前可用。不要把这些凭据作为全平台变量下发。

```bash
cd backend
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m app.config_keys init
```

初始化拒绝覆盖现有文件。默认目录为 `backend/private/`，可通过 `CONFIG_KEY_FILE` 指定配置密钥文件路径。生产环境把生成的文件分开保管。

| 文件 | 使用方 | 权限 |
| --- | --- | --- |
| `config.json` | 后端，只读挂载 | 包含服务端传输私钥、存储密钥和接入令牌的摘要。所有副本共用，单独加密备份 |
| `provision.token` | 可信接入自动化 | 可在各项目新增缺失配置和创建项目，不能读取值、覆盖已有项、绑定 CI 或签发令牌 |

原有密钥文件可直接复用，无须重新初始化。服务端已停用旧的 `admin.token`，忽略旧文件里的对应摘要。密钥文件必须远离静态资源目录。丢失存储密钥会导致旧值无法恢复。修改密钥文件后需重启所有后端实例，切勿直接用新文件覆盖旧存储密钥。配置中心缺少密钥时返回 503。生产使用 HTTPS，反向代理只信任指定代理 IP 的转发头，并关闭请求体、认证头和响应体日志。禁止将不受信任的报告脚本与管理页面部署在同一源。仅本机开发可以设置 `CONFIG_ALLOW_LOCAL_HTTP=true`，同时限制客户端和 Host 为回环地址。

### 旧平台升级

先备份数据库并停止所有旧版写入进程，确保新版本能读取上述密钥。默认启动会创建新表。关闭自动建表的环境可以执行 [MySQL 建表脚本](../backend/sql/schema.sql) 中的配置中心段落。使用旧 `tp_project_env_var` 表的实例在切流前执行

```bash
cd backend
source .venv/bin/activate
python -m app.config_keys migrate-legacy
```

该命令先补建缺表，再用单个事务按原项目和具体环境迁移。原密钥转成“保存后不可查看”，旧短密码也会保留，后续轮换须满足新规则。历史的 `default` 仍是名为 default 的环境。成功后清空迁移过的旧行，重复执行为零条。键名不合法或冲突时整体回滚。回滚部署需要同时恢复数据库备份和旧服务。旧备份、binlog 仍可能包含明文，请限制访问并轮换历史密钥。原 `/api/v1/projects/{id}/env-vars` 明文接口已移除。

## 产品接入和 Skill

将 [.agents/skills/test-platform](../.agents/skills/test-platform) 整个目录复制到产品项目的 `.agents/skills/`，或安装到团队的 Skill 目录。Python 3.10 及以上可以独立安装 CLI。在仓库根目录执行

```bash
python -m pip install ./.agents/skills/test-platform/scripts
export TP_URL=https://testhub.example.com
tp lookup shop-api
```

准备 [项目清单](../examples/config/onboard.json)，将项目标识、名称、环境和必填项改为产品约定。接入服务可从本机受控文件读取初始值。清单内不要提交凭据。

```bash
export TP_TOKEN_FILE=/run/secrets/testhub-provision
tp onboard onboarding.json --bind
# 首次创建时也可以从文件读取已声明的同名键
# tp onboard onboarding.json --values-file .env --bind
```

项目与变量在同一事务创建。已有同名同环境项会跳过，重试不会重置密码或属性。检查 `added`、`skipped`、`missing`，需要更新已有项时走管理页或对应的同步接口。GitLab 作业授权通过“访问令牌”面板另行绑定，接入令牌不能授权 CI。清单没有预设全公司的必填键，按实际产品 SOP 声明。

已有项目可用 `tp lookup shop-api --bind` 生成只含 `project_id` 和 `project_key` 的 `.test-platform.json`。此文件可以提交，绑定冲突时不会覆盖。Skill 可从仓库里查找 ID。CLI 优先用显式 `TP_PROJECT_ID`，其次用绑定文件。平台 URL 始终从可信部署环境的 `TP_URL` 读取。原有项目元数据查询和创建接口仍沿用平台现有的访问策略，不授予任何变量权限。

## .env 和 GitLab 迁移

在“访问令牌”签发 **.env 同步**令牌。每个令牌绑定项目、一个环境和到期时间。令牌只在签发时显示一次，丢失时撤销并重发。使用外部密钥文件或 `TP_TOKEN`，两者同时存在时优先文件。不要把令牌放到正在同步的 .env 里。

```bash
export TP_TOKEN_FILE=/run/secrets/testhub-sync
export TP_ENV=staging
tp sync --file .env --dry-run
tp push --file .env --visible API_BASE_URL --visible TIMEOUT
tp pull --file .env
tp sync --file .env
```

| 命令 | 行为 |
| --- | --- |
| `push` | 以本地值更新项目，不删除远端多余键。新键默认为“点击后查看”，明确非敏感键可重复指定 `--visible KEY`。保留已有键的显示方式和使用规则 |
| `pull` | 用项目配置更新本地同名值并补充缺失项，保留本地其他键，不下载全平台、隐藏或受保护值 |
| `sync` | 双向补齐，以上次同步为基准自动合并单端变更。首次值不一致或双方都改了同一项时停止，确认来源后用 `--prefer local` 或 `--prefer remote`。不会根据缺失键推断删除 |

同步基线写在同目录的 `.env.tp-state`，只含与令牌、服务、项目和环境绑定的 HMAC 指纹及键名，权限为 0600。请加入 .gitignore。轮换令牌或删除该文件会重新进行首次比对。三种命令都支持 `--dry-run`，只输出键名。跨环境继承项可以拉取，不能通过单一环境回写。全环境共用项用绑定 `*` 的同步令牌配合 `--env '*'` 维护，指定多个环境共用的项从平台编辑。隐藏值可首次填充未受保护的本环境占位符，之后仅从管理页轮换。拉取不会清除本地残留的旧秘密。同步使用 dotenv 语法按字面读值，拒绝重复键、错误行和符号链接。写入前核对旧内容，临时文件用 0600 权限原子替换，不执行 `source`。跨主机和文件系统没有分布式事务，若远端已更新而本地写入失败，检查冲突再重新同步。

从 GitLab 项目级变量迁移时，在可信环境注入 `GITLAB_URL` 和有读取权限的 `GITLAB_TOKEN`，平台侧使用接入令牌。先确认目标项目和源 GitLab 数字 ID 匹配。

```bash
export TP_TOKEN_FILE=/run/secrets/testhub-provision
export GITLAB_URL=https://gitlab.example.com
tp import-gitlab shop-api 1234
tp import-gitlab shop-api 1234 --apply
```

预览只输出键名、范围和可见性。显式执行后按 GitLab 的 protected、raw、variable_type、masked 和 hidden 导入。隐藏值或源端未提供的值只建必填占位符，需重新录入。非具体环境通配、掩码变量展开等不兼容项需先在源清单中整理。该命令不删除源变量，也不读取群组或实例变量。切换前比对键名、环境、来源和必填状态，再在受控作业中验证，最后清理旧副本和临时令牌。

## CI 与容器

1. 服务端为 GitLab 配置可信的 `CONFIG_GITLAB_ISSUER=https://gitlab.example.com` 和 `CONFIG_GITLAB_AUDIENCE=test-platform`。签名密钥来自该实例的 `/oauth/discovery/keys`。
2. 在管理页“访问令牌 → GitLab CI 作业授权”绑定 GitLab 数字 ID 和准确的环境名。默认只允许受保护分支或标签。普通自动化仓库登记不能授予变量权限。若允许全部引用，普通分支仍拿不到受保护值。
3. 参考 [作业模板](../examples/config/gitlab-ci.yml)，用 `id_tokens.TP_TOKEN` 获取短期身份。在可信镜像中安装 `tp`，提供绑定文件或 `TP_PROJECT_ID`。CLI 从 `TP_ENV` 或 `CI_ENVIRONMENT_NAME` 获得环境，服务端复核签名、签发方、受众、时效和作业声明。不要同时设置其他 `TP_TOKEN_FILE`。
4. 部署容器可采用 [Dockerfile](../examples/config/Dockerfile)。在编排系统中挂载该项目、该环境的运行令牌为只读秘密，只向可信部署授予受保护值。运行用户需要有读取令牌的权限。每次启动都会拉取最新有效集合，失败时应用不会启动。常驻进程的环境变量不会自动变化，轮换后滚动重启。

```bash
export TP_URL=https://testhub.example.com
export TP_TOKEN_FILE=/run/secrets/testhub-runtime
tp run --env staging -- python -m app
```

工具将合并结果放入子进程环境，文件类型注入临时路径，同时提供 `TP_PROJECT_ID` 和 `TP_PROJECT_KEY`。平台同名值覆盖父进程已有值。启动前移除同名的 GitLab 和镜像旧配置，避免已删除或无权读取的项仍从父进程继承。子进程不会继承平台令牌变量。工具转发终止信号和退出码，在标准输出与错误流中替换完整的掩码原值。编码、截断、外部日志及应用自行写出的文件无法保证脱敏。只向可信代码注入秘密，禁止打印环境、开启调试追踪或将秘密存入镜像层、构建缓存、报告和制品。

## 外部接口约定

推荐直接复用 [Python 客户端](../.agents/skills/test-platform/scripts/tp.py) 的 `Client.call` 或 [TypeScript 客户端](../frontend/src/api/configuration.ts)。接入、同步、运行接口使用 `Authorization: Bearer <token>`。平台管理接口沿用上述权限依赖，当前不需要此请求头。所有配置 POST 的正文只有 `{"sealed":"<compact JWE>"}`，拒绝明文变量。密钥通过 `GET /api/v1/config/public-key` 获取，传输层仍须校验证书。

客户端每次生成独立的 32 字节响应密钥。将 `{"path":"完整 API 路径","data":{...},"reply_key":"密钥的无填充 base64url"}` 以 UTF-8 编码，使用 RSA-OAEP-256 与 A256GCM 加密。响应以同一信封格式使用 dir 与 A256GCM 加密。错误仅返回状态和安全提示，配置响应禁止缓存。数据库中所有业务变量值均为 Fernet 密文，访问令牌仅保存摘要。

| 方法与路径 | 凭据 | data 或用途 |
| --- | --- | --- |
| `GET /api/v1/projects/by-key/{key}` | 原项目元数据策略 | 返回项目，字段 `id` 即项目 ID |
| `POST /api/v1/config/onboard` | 接入 | 产品清单，返回 project_id、project_key、created、added、skipped、missing |

下表均为 POST，相对前缀为 `/api/v1/config/projects/{project_id}/`。

| 路径 | 凭据 | data |
| --- | --- | --- |
| `variables/list` | 平台权限 | 空对象，返回 permissions、可见值和其他变量的元数据 |
| `variables/save` | 平台权限 | 清单中的变量对象，另加 `scope` 为 project 或 global。编辑时带 id、revision 和完整属性，省略 value 保留原值 |
| `variables/delete`、`variables/reveal` | 平台权限 | id、revision。仅 masked 可显式查看 |
| `gitlab/bind`、`gitlab/unbind` | 平台权限 | gitlab_id 字符串、env_name 和可选的 protected_only |
| `tokens/issue` | 平台权限 | name、purpose（sync 或 runtime）、env_name、protected、days（1 至 365，默认 30） |
| `tokens/list`、`tokens/revoke` | 平台权限 | 分别传空对象、令牌 id |
| `sync/pull` | 同步 | env_name，返回项目变量、可写状态和版本 |
| `sync/push` | 同步 | env_name、changes 数组，每项包含 var_key、value，更新另传 id、revision，新增可指定 visibility |
| `runtime` | GitLab 作业、运行 | env_name，返回 project_id、project_key 和最终 variables（var_key、value、variable_type、sensitive） |

401 表示身份无效或过期，403 表示访问超出授权范围，409 表示冲突或缺少运行必填项，422 表示格式或属性不合法。批量初始化或同步每次最多 500 项，请求信封上限 4,000,000 字符。
