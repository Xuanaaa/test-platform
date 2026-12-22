# 01 · 自动化效果评测：产品全景、系统边界与端到端数据流

## 1. 为什么要做这套体系？

在接入自动化测试数字人之后，团队已经能看到“某个工单有没有结束”“某条 CI 流水线有没有绿”，但业务负责人仍然无法准确回答最关键的 7 个管理问题：

1. 交给数字人的手工用例，到底有多少真正转化为了可长期运行的自动化资产？
2. 数字人首次生成后，自己就能独立跑通多少？
3. 人工补充测试数据或业务知识后，累计能跑通多少？
4. 没跑通到底怪谁——上游手工用例写得差、缺业务知识、缺测试数据、环境挂了，还是脚本生成能力不行？
5. 跑绿的脚本是不是“假通过”（比如 AI 自愈时偷偷删掉了关键断言）？
6. 自动化运行产生的告警准不准，真正帮团队拦截了多少产品缺陷？
7. 为了交付这些自动化用例，业务数字人和评测系统分别烧了多少 Token、多少钱、花了多久？

本次在 QualityHub 建设的**自动化 Agent 线上效果评测体系**，就是用线上真实业务数据持续回答这 7 个问题，并且让每一个数字都能一键下钻到具体用例、执行回放、问题原因和人工审核记录。

---

## 2. 系统分工与职责边界

本次不另起炉灶新建独立平台，而是清晰划分四方职责：

| 角色 / 系统 | 负责做什么 | 绝对不能做什么（红线） |
| --- | --- | --- |
| **AgentOps / AutoWonder（业务数字人）** | 接收手工用例、生成/复用脚本、执行、自愈、向人提问、校验答复、放行下一轮、合入交付 | 不需要为评测重构一套全新的业务埋点 SDK |
| **QualityHub 评测 Agent（只读采集器）** | 定时/手动发现工单、只读拉取过程产物与证据、提取结构化事实、提出带证据的 Badcase 归因建议 | **禁止**派发业务任务、提交工单评论、改脚本或为了刷指标发起业务重跑 |
| **QualityHub 后端规则引擎** | 锁定范围、逐用例还原轮次、校验断言证据、对象去重、计算 9 项核心指标、冻结发布不可变快照 | 禁止把外部传来的百分比不经核验直接发布；禁止把缺失数据填成 `0` |
| **人工审核（QA / 负责人）** | 确认业务正确性、标记误通过、批准不可自动化豁免、判定告警真伪、评估缺陷可召回性、修正归因 | 人工改判生成新审核版本与新快照，**禁止**直接篡改原始执行报告 |

---

## 3. 整体架构与数据流图

```mermaid
flowchart TD
    subgraph EXT["外部数据源（只读接入）"]
        AW["AgentOps / AutoWonder\n工单 / 派发 / 文档 / 评论 / 轨迹"]
        QHLocal["QualityHub 本地资产\nUI执行报告 / 回放 / 交付物 / 遥测"]
        GL["GitLab / 交付清单\n分支 master / MR / 合入 SHA"]
        FS["飞书项目（预留只读入口）\n研发流程部空间过程缺陷"]
    end

    subgraph COLLECT["托管评测任务与只读采集层"]
        JOB["EvalJob 托管任务调度\n(扫描 / 单工单采集 / 仅重算)\n数据库租约防并发 + 断点续采游标"]
        EXT_AGENT["评测提取器（结构化优先）\n1. 先读文档/评论/活动\n2. 缺证据再读 Trace/Turn/Observation\n3. 脱敏清洗（禁存原始对话与密钥）"]
    end

    subgraph STORE["版本化业务事实库（MySQL）"]
        FACT["tp_eval_fact\n15类结构化业务事实（含版本链）"]
        CONFLICT["tp_eval_fact_conflict\n同版本内容冲突隔离区"]
        ANN["tp_eval_annotation\n不可变人工审核记录（永不被AI覆盖）"]
        PROC["tp_process_record\n同步写入 EVAL_FACT 阶段摘要\n与原有 UI_GEN 等完全隔离"]
    end

    subgraph ENGINE["确定性规则引擎（后端版本受控）"]
        GEN["generation.py\n范围锁定 + 逐用例独立轮次\n+ 有效通过校验 + 4项生成指标"]
        BIZ["business.py\n5项执行业务指标 + 11类Badcase\n+ 业务/评测成本性能独立分账"]
    end

    subgraph SNAP["不可变快照与展示层"]
        SNAP_DB["tp_eval_snapshot / view / member\n冻结事实与标注，固化分子分母成员清单"]
        DASH["质量大盘 · 自动化效果评测\n三大区域 + 多维筛选 + 指标配置"]
        DETAIL["过程明细 · 评测下钻与复核\n对象时间线 + 待复核 + 任务管理"]
    end

    AW --> JOB
    QHLocal --> JOB
    GL --> JOB
    FS -.->|"配置后自动启用"| JOB

    JOB --> EXT_AGENT
    EXT_AGENT -->|"幂等写入 / 版本升级"| FACT
    EXT_AGENT -->|"同版本哈希冲突"| CONFLICT
    FACT --> PROC

    FACT --> GEN
    FACT --> BIZ
    ANN -->|"人工结论优先"| GEN
    ANN -->|"人工结论优先"| BIZ

    GEN --> SNAP_DB
    BIZ --> SNAP_DB
    SNAP_DB --> DASH
    SNAP_DB --> DETAIL
    DETAIL -->|"提交人工复核"| ANN
    ANN -->|"同事务触发仅重算"| JOB
```

---

## 4. 托管评测任务与采集全流程（时序图）

下面这张时序图展示了从“发起扫描/采集”到“发布看板快照”的完整步骤，包含**结构化优先读取策略**、**全状态工单纳入**以及**故障隔离保护**：

```mermaid
sequenceDiagram
    autonumber
    actor User as 业务负责人 / 定时调度
    participant API as QualityHub API
    participant Job as EvalJob 任务引擎
    participant AW as AutoWonder 只读接口
    participant DB as 事实库 & 快照库

    User->>API: 发起项目扫描 (mode=scan) 或单工单采集 (mode=collect)
    API->>DB: 创建父任务 EvalJob (status=queued)
    Job->>DB: 获取数据库租约 (lease_owner + 过期时间)

    loop 分页扫描（按游标断点续采）
        Job->>AW: list_workitems(cursor, updated_since)
        AW-->>Job: 返回全部状态工单\n(成功 / 失败 / 取消 / 待补信息 / 运行中)
        Job->>DB: 与本页结果同一事务提交最新游标（绝不跳过失败页）
    end

    loop 为每个发现的工单创建子任务 (parent_id)
        Job->>AW: get_workitem + get_delivery_recovery
        Job->>AW: 优先读取结构化产物\n(list_workitem_documents / comments / activities)
        alt 结构化产物缺少执行证据或模型用量
            Job->>AW: 按需读取 get_dispatch_runtime_trace\n-> get_dispatch_turn -> get_dispatch_observation
        else 结构化产物证据完整
            Note over Job,AW: 跳过完整 Trace 读取，避免无效开销与噪音
        end
        Job->>Job: 脱敏校验（拦截敏感查询参数与原始对话）
        Job->>DB: 幂等写入 tp_eval_fact\n(重复跳过 / 升版追加 / 同版冲突隔离)
    end

    alt 全部或部分工单采集完成
        Job->>DB: 冻结当前活跃事实 + 人工审核记录
        Job->>DB: 运行 generation.py + business.py 规则引擎
        Job->>DB: 原子发布新快照 EvalSnapshot + 成员明细表
        Job-->>API: 任务状态 succeeded / partial，返回 snapshot_id
    else 外部 AutoWonder 服务超时或中断
        Job->>DB: 记录失败原因与重试次数 (status=failed)
        Note over DB: 上一次已发布快照完好保留，页面提示最近失败原因\n绝不阻断也不重试原业务工单
    end
```

---

## 5. 为什么强调“全状态工单纳入”与“冲突隔离”？

- **防止“幸存者偏差”导致指标虚高**：如果只采集执行成功的工单，失败、被用户取消、卡在等待人工补充的工单会被踢出分母，通过率会失真。系统在 `list_workitems` 发现阶段不做成功状态过滤，确保所有业务范围内的工单都进入统计。
- **防脏数据静默覆盖**：
  - 同一对象（`项目 + 类型 + 稳定对象ID + 版本号`）内容哈希完全一致 → **幂等跳过**，重复采集绝不重复计数。
  - 同一对象更高版本号到达 → **追加新版本**，旧版本保留历史链（`supersedes_id`）。
  - 同一对象更低版本号乱序补传 → **仅存历史归档**，不会用旧事实覆盖当前最新活跃事实。
  - 同一对象同版本号但内容不同 → **送入冲突隔离表**（`tp_eval_fact_conflict`），在看板发出告警提醒核验，绝不悄悄覆盖。

---

## 6. 外部系统接入现状与预留设计

| 外部系统 | 当前实现状态 | 说明 |
| --- | --- | --- |
| **AgentOps / AutoWonder** | 已内置完整只读适配器（HTTP REST + MCP JSON-RPC 双通道） | 支持全部 9 个只读方法，已通过全流程模拟工单验证；配置 `AUTOWONDER_BASE_URL` 或 `AUTOWONDER_MCP_URL` 即可直连公司内网环境 |
| **QualityHub 本地执行报告** | 已自动打通 | 按 `run_key` 自动关联本地 UI 执行报告与回放入口 |
| **外部批量上报 API** | 已开放 `POST /api/v1/ingest/evaluations` | 支持直接推送结构化业务事实；若附带外部预计算指标，后端会按规则复算并输出核对差异 |
| **飞书项目（缺陷源）** | 已预留 `FeishuProjectConnector` 标准入口 | 未配置时看板优雅提示“飞书项目暂未接入（已预留入口）”，不影响其他指标；后续配置 `FEISHU_PROJECT_BASE_URL` 和 `FEISHU_PROJECT_SPACE_KEY` 即可自动拉取过程缺陷 |
| **企业统一权限 / SSO** | 已预留 `_resolve_operator_context` 扩展点 | 延续不自建账号/角色表的约定；接入统一网关透传可信身份头后自动从“自报”升级为“可信身份” |
