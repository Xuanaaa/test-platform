# 04 · 用户操作旅程、不可变快照、人工复核与配置中心闭环

本篇从日常使用者的视角，串联展示：
1. **质量大盘 → 指标下钻 → 过程明细 → 人工复核 → 自动重算**的完整页面旅程；
2. **不可变快照与并发冲突保护**背后的协作时序；
3. 本次同步升级的**配置中心与环境变量安全治理**操作闭环。

---

## 1. 页面布局：平滑融入现有导航（不新增一级菜单）

为了降低团队学习成本，本次不新建独立门户，而是复用原有两大核心入口，并在顶部提供清晰的视图切换器：

- **质量大盘**（`/dashboard`）：默认进入 **`自动化效果评测`**，可随时切回 **`原有指标`**（原有采纳率、UI 通过率、SDK 遥测观测完整保留，互不替代）。
- **过程明细**（`/process-records`）：默认进入 **`自动化效果评测`**（含“业务评测明细 / 待人工复核 / 评测任务管理”三子视图）；如果通过旧看板带旧参数跳转过来，自动切回 **`原有记录`**，100% 兼容历史书签与操作习惯。

---

## 2. 业务同学的一天：看板下钻与复核旅程

```mermaid
flowchart LR
    S1["1. 打开质量大盘\n默认看到最新快照\n三大区域 + 多维筛选"] -->|"点击某指标卡的\n分子 / 分母 / 未计入 / 待判"| S2["2. 携带 snapshot_id + filter_id\n跳转至过程明细"]
    S1 -->|"点击用例状态胶囊\n或 Badcase 柱条"| S2
    S1 -->|"点击「指标配置」"| CFG["自定义展示名称 / 顺序 /\n启用开关 / 下钻目标\n（公式与规则编码只读）"]

    S2 --> S3["3. 过程明细页\n展示固定快照下的精确对象列表\n支持一键切分母/分子/未计入/待判"]
    S3 -->|"点击任意对象行"| S4["4. 打开详情与复核抽屉\n• 源用例：逐轮结论 + 完整证据时间线\n• 产品/需求/告警/缺陷：对应业务实体视图\n• 受控外链跳转报告 / MR / AutoWonder"]

    S4 -->|"执行 6 类人工复核操作"| S5["5. 提交审核\n自动附带版本号防并发冲突\n同事务入库 + 触发重算任务"]
    S5 --> S6["6. 新快照发布完成\n旧快照保持不变\n用户主动点击「切换到新快照」验证变化"]
    S6 -->|"点击「返回效果看板」"| S1
```

### 抽屉内支持的 6 类人工复核动作

| 复核场景 | 操作对象 | 人工动作 | 重算后影响的指标 |
| --- | --- | --- | --- |
| **1. 修正 Badcase 归因** | `badcase` | 从 11 类受控分类中选择并确认主因 | Badcase 主因分布统计 |
| **2. 确认用例业务正确性** | `delivery` | 确认“业务正确”或“存在业务错误” | 用例准确率、抽检覆盖率 |
| **3. 标记误通过** | `attempt` / `case` | 将看似跑绿但实际断言无效的执行标为误通过 | 撤销依赖该无效证据的首轮/二轮通过，计入误通过数 |
| **4. 批准不可自动化豁免** | `case` | 批准该源用例人工豁免（不扣减分母 N） | 自动化转化率（并集）、人工豁免数 |
| **5. 判定告警真伪** | `alert` | 判定为“真实缺陷 / 误报 / 待确认” | 告警准确率、告警判定覆盖率 |
| **6. 评估人工缺陷可召回性** | `defect` | 评估“可被自动化发现 / 不适合自动化” | 自动化可召回率 |

---

## 3. 核心机制时序图：人工改判、并发防冲突与快照不可变

这是整套系统保证**数据可信度与审计追溯**最关键的交互时序：

```mermaid
sequenceDiagram
    autonumber
    actor QA1 as 审核人 A
    actor QA2 as 审核人 B
    participant UI as QualityHub 前端抽屉
    participant API as Evaluation API
    participant DB as MySQL（事实 / 审核 / 快照）

    Note over UI,DB: 两人同时打开快照 S1（用例 K1 首轮通过 1/3，当前标注版本 rev=0）

    QA1->>UI: 对执行尝试 att-k1 点击「标记误通过」\n填写原因：断言只验了标题未验金额
    UI->>API: POST /evaluations/annotations\n(expected_revision=0, field=false_positive, value=true)

    rect rgb(240, 249, 255)
        Note over API,DB: 同一数据库事务原子执行
        API->>DB: 校验当前 revision == 0（通过）
        API->>DB: 追加不可变记录 EvalAnnotation (rev=1, 原值→true, 审核人/时间/原因)
        API->>DB: 绝不修改原始 UiExecutionRun / EvalFact 执行结果！
        API->>DB: 创建重算任务 EvalJob (mode=recompute, trigger=annotation)
    end

    API->>DB: 执行重算引擎（加载最新人工标注，人工结论覆盖 AI 推断）
    DB-->>API: 发布全新快照 S2（首轮通过更新为 0/3）
    API-->>UI: 返回新标注 + job_id (snapshot_id=S2)

    Note over QA1,UI: 当前页面仍固定在 S1，并弹出绿色提示「新快照 S2 已就绪，点击切换」

    QA2->>UI: 在未刷新的旧页面上也提交标注 (expected_revision=0)
    UI->>API: POST /evaluations/annotations (expected_revision=0)
    API->>DB: 检测到当前 revision=1 ≠ 0
    API-->>UI: 返回 HTTP 409 冲突提示「标注已被他人更新，请刷新后重试」

    Note over DB: 后续任何时候重新评测 / 重新采集：\n对同一对象版本，人工确认结论始终优先，绝不会被 AI 覆盖！
```

---

## 4. 附录：配置中心与环境变量安全治理（本次同步交付）

除了自动化效果评测体系，本分支也同步完成了**项目配置 → 环境变量管理、安全加密传输与新产品接入 SOP** 的企业级改造。从产品视角看，它解决了“配置散落在 `.env` 和 GitLab CI、密码明文传输、新项目接入成本高”三大痛点。

### 4.1 环境变量管理界面设计

- **按环境隔离视角**：顶部固定 **DEV / Test / Stage / Prod** 四个标准环境标签，默认选中 **Test**；同名变量在当前环境只展示一条最终生效值，彻底消除“看到一堆同名 `BASE_URL` 发懵”的困扰。
- **多环境共享与单环境覆盖**：右侧参考 GitLab CI 的抽屉式编辑体验；勾选多个环境即可共用同一份值，单独为某环境新增同名变量即可覆盖全平台/默认值。
- **通俗中文可见性**：用直观中文替代晦涩术语：
  - **直接显示**（普通配置）
  - **点击后查看**（`masked`，默认脱敏，点击临时查看；切换环境立即收起）
  - **保存后不可查看**（`masked_and_hidden`，写入即不可再明文回显，适合数据库密码、高危密钥）
- **权限预留**：遵循“先不自建账号和角色表”的约定，当前页面默认开放管理、无需手贴管理令牌，后端通过统一扩展接口（`config_permissions.py`）预留企业权限对接；CI 与容器的自动化取数继续严格走独立机器身份校验。

### 4.2 配置中心端到端安全取数与同步时序

```mermaid
sequenceDiagram
    autonumber
    actor Dev as 开发 / 测试同学
    participant UI as QualityHub 环境变量页
    participant CFG as 配置中心后端（JWE 加密）
    participant CLI as Skills / tp.py CLI
    participant CI as GitLab CI / 运行容器

    Dev->>UI: 在 Test / Stage / Prod 维护项目变量\n（设置可见性、保护开关、必填项）
    UI->>CFG: 获取服务端公钥 → 浏览器端 JWE 加密信封提交\n（全链路禁止明文传输密钥）
    CFG->>CFG: 服务端加密落库（masked_and_hidden 永不回显）

    Note over Dev,CLI: 场景 A：新产品接入 & 本地 .env 双向同步
    Dev->>CLI: 触发 e2e-project-init / test-platform Skill
    CLI->>CFG: 注册/查询稳定 project_key & project_id + 校验必填变量
    CLI->>CLI: 生成仅含标识的 .test-platform.json（不含密钥）
    CLI->>CFG: 预览差异（pull / push）→ 确认后双向同步本地 .env

    Note over CI,CFG: 场景 B：CI 流水线与部署容器安全拉取最新全量变量
    CI->>CFG: GitLab CI 携带 OIDC 短期身份令牌\n或容器携带限定环境的运行令牌
    CFG->>CFG: 校验项目绑定 + 环境范围 + protected 读取限制
    CFG-->>CI: 返回加密信封 → 运行时内存中解密注入子进程\n（禁止打印环境、禁止归档 .env，退出自动清理）
```

---

## 5. 本地验收快速入口

完成本地服务启动后，可直接访问以下页面体验完整闭环：

- **自动化效果评测看板**：`http://127.0.0.1:5173/dashboard?view=evaluation`
- **评测明细、待复核与任务管理**：`http://127.0.0.1:5173/process-records?view=evaluation`
- **项目配置与环境变量管理**：`http://127.0.0.1:5173/settings?tab=env`
