# 领域知识库智能问答与辅助决策系统 — 启动与部署指南

一套三层架构的领域知识库智能问答系统：

| 层 | 技术 | 目录 | 说明 |
|---|---|---|---|
| 阶段一 · RAG 核心 | Python 3.11+ / FastAPI | `src/rag/` | 解析→召回→重排→生成→强制溯源→语义缓存 |
| 阶段二 · Agentic 层 | Python | `src/rag/agent/` | 三层漏斗路由 / 环形循环 / FLARE / 记忆 / 工具 / 冲突仲裁 |
| 阶段三 · 高可用网关 | Java 17 / Spring Cloud Gateway | `gateway/` | 鉴权 / 多租户 / 限流 / 熔断 / 降级 / 可观测 |

> **重要：本项目开箱即用（默认全 `mock`，零外部依赖即可跑通全链路）。**
> 只有在需要真实问答效果时，才需要按下文 [第 3 节](#3-需要你自行准备的外部依赖必读) 接入外部模型 API 或下载中间件。

---

## 目录

1. [环境要求](#1-环境要求)
2. [5 分钟快速启动（全 mock，无需任何外部依赖）](#2-5-分钟快速启动全-mock无需任何外部依赖)
3. [需要你自行准备的外部依赖（必读）](#3-需要你自行准备的外部依赖必读)
4. [生产部署（接真实模型 + 中间件）](#4-生产部署接真实模型--中间件)
5. [Java 网关部署（阶段三）](#5-java-网关部署阶段三)
6. [配置项总表](#6-配置项总表)
7. [接口清单](#7-接口清单)
8. [常见问题与已知限制](#8-常见问题与已知限制)

---

## 1. 环境要求

| 组件 | 版本 | 用途 | 是否必需 |
|---|---|---|---|
| Python | ≥ 3.11 | 阶段一/二运行 | 必需 |
| pip | 最新 | 装 Python 依赖 | 必需 |
| JDK | 17（已验证 Temurin 17.0.17） | 阶段三网关 | 仅用网关时 |
| Maven | ≥ 3.9（已验证 3.9.9） | 构建网关 | 仅用网关时 |

Python 侧本体仅依赖 `pydantic` / `pydantic-settings`，其余全部为**可选依赖**（extras），按需安装。

---

## 2. 5 分钟快速启动（全 mock，无需任何外部依赖）

`mock` 模式下 Embedder / Reranker / LLM 全部为确定性本地实现，**不联网、不下载模型、不占用 GPU**，用于跑通链路、开发与测试。

```powershell
# 1. 初始化项目环境
# 脚本把 Python、依赖缓存和临时文件全部放在当前 D 盘项目目录
.\scripts\bootstrap.ps1

# 2. 复制配置（默认即为全 mock）
Copy-Item .env.example .env

# 3. 命令行导入文档并问答
rag config                       # 打印当前配置
rag ingest data/raw/sample.md    # 导入并建索引
rag versions                     # 查看索引版本

# 4. 启动 HTTP 服务
uvicorn rag.service.api:app --reload    # 默认 http://127.0.0.1:8000
```

调用示例：

```powershell
# 导入（path 相对于 data/raw；管理员令牌与租户头均必需）
$adminHeaders = @{"X-Admin-Token"="local-admin-token-change-me-32-chars"; "X-Tenant-Id"="default"}
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/ingest -Headers $adminHeaders -ContentType application/json -Body '{"path":"sample.md"}'

# 问答（正常外部调用应走 Java 网关；此处为内部服务调试）
$internalHeaders = @{"X-Internal-Token"="local-internal-token-change-me-32chars"; "X-Tenant-Id"="default"}
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/query -Headers $internalHeaders -ContentType application/json -Body '{"question":"安装设备前需要确认什么电压"}'
```

运行测试确认环境就绪：

```powershell
.\scripts\verify.ps1      # Python lint/test/eval + Java test
```

磁盘边界可单独审计；它会拒绝位于 C 盘的仓库，并验证项目缓存、构建和临时写入根均在 D 盘：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\assert-disk-boundary.ps1
```

评测命令也可单独执行：

```powershell
.\.runtime\venv\Scripts\python.exe -m rag.eval
.\.runtime\venv\Scripts\python.exe -m rag.agent.eval
```

RAG 门禁分别报告关键词召回、期望来源召回、答案准确率、有效引用准确率和无答案降级准确率；Agent 门禁报告路由准确率、循环护栏合规率和已声明断言通过率。阈值由 `RAG_EVALUATION__*` 配置，任一指标不达标时进程返回非零退出码。

---

## 3. 需要你自行准备的外部依赖（必读）

下表列出所有「需要接 API」或「需要下载/部署中间件」的位置。**默认全部为 mock，可全部跳过。** 只有切换到真实实现时才需要。

| 能力 | 默认 | 真实选项 | 你需要做什么 | 联网/下载 |
|---|---|---|---|---|
| **Embedding 模型**（向量化） | `mock` | `bge` | 安装 `sentence-transformers`；首次运行**自动从 HuggingFace 下载**模型 `BAAI/bge-small-zh-v1.5`（约 100MB） | 需联网下载模型权重（可离线预置） |
| **Reranker 模型**（重排） | `mock` | `bge` | 同上，下载 `BAAI/bge-reranker-base`（约 1.1GB） | 需联网下载模型权重 |
| **LLM**（答案生成） | `mock` | `openai` | **接一个 OpenAI 兼容的 API**（OpenAI 官方 / Ollama / vLLM / 通义 / DeepSeek 等），提供 `base_url` + `api_key` + `model` | 需可访问该 API 端点 |
| **向量/稀疏索引**（持久化） | `sqlite` | `postgres` / `memory` / `chroma` | 多节点生产模式必须使用 PostgreSQL + pgvector | 集群需部署 PostgreSQL |
| **网关鉴权密钥** | 无（失败关闭） | 环境变量 | 设置 `GATEWAY_AUTH_SECRET`（HS256 密钥，≥32 字符），并由鉴权中心签发 JWT | 无 |
| **网关分布式限流** | 内存令牌桶 | Redis Lua 原子令牌桶 | `GATEWAY_DISTRIBUTED_ENABLED=true` 后多网关共享配额并失败关闭 | 需部署 Redis |

### 3.1 需要「接 API」的地方 → 只有 **LLM**

LLM 是唯一需要外部 API 的组件。它走 **OpenAI 兼容协议**，因此可对接：

- **OpenAI 官方**：`base_url=https://api.openai.com/v1`，`api_key=sk-...`
- **本地 Ollama**（推荐本地免费方案）：`base_url=http://localhost:11434/v1`，`api_key=ollama`，`model=qwen2.5`
- **vLLM / 通义千问 / DeepSeek / Moonshot 等**任何兼容 `/chat/completions` 的服务

> Embedding / Reranker 的 `bge` 走**本地模型推理**（非 API），不需要 key，只需首次下载模型权重。若你想用 API 化的 embedding，需要自行扩展 `build_embedder`（当前工厂仅支持 `mock`/`bge`）。

### 3.2 需要「下载中间件/模型」的地方

- **BGE 模型权重**：切 `bge` 时由 `sentence-transformers` 自动从 HuggingFace 拉取；国内网络建议设置镜像 `HF_ENDPOINT=https://hf-mirror.com` 或提前离线放置到本地缓存目录。
- **SQLite 持久化索引**：默认启用，无需安装额外组件；向量、BM25 语料与版本元数据均可跨进程恢复。
- **Chroma 向量库（可选扩展）**：当前 `chroma` 后端仍为预留接口，切换前需实现适配器。
- **Ollama**（若选本地 LLM）：从 https://ollama.com 下载安装，`ollama pull qwen2.5` 后运行。
- **Redis**：多节点模式共享 RAG/网关缓存、Agent 记忆、索引互斥锁和网关配额。

---

## 4. 生产部署（接真实模型 + 中间件）

多节点工程基线使用 `compose.production.yaml`。复制 `.env.production.example` 为受控的
`.env.production`，从秘密管理系统注入所有值后执行：

```powershell
$env:DOCKER_CONFIG="D:\llm\ag_project_demo\.runtime\docker-config"
docker compose --env-file .env.production -f compose.production.yaml config --quiet
docker compose --env-file .env.production -f compose.production.yaml build
docker compose --env-file .env.production -f compose.production.yaml up -d
```

该拓扑包含 2 个 RAG、2 个 Gateway、Nginx、PostgreSQL/pgvector 和 Redis。首次入库通过
`127.0.0.1:8001` 的管理接口完成；只有租户 `/ready` 成功后才能切入外部流量。详细步骤和
扩缩容/恢复要求见 [运行运维手册](docs/运行运维手册.md)。

### 4.1 安装完整依赖

```powershell
pip install -e ".[parse,retrieval,serve]"
# retrieval extras 包含 sentence-transformers / chromadb / rank-bm25 / numpy
# 若用 openai LLM，另需：
pip install openai
```

### 4.2 编辑 `.env`（真实模型示例）

```ini
# 向量化 + 重排：本地 BGE 模型（首次自动下载权重）
RAG_MODELS__EMBEDDER=bge
RAG_MODELS__EMBEDDER_MODEL=BAAI/bge-small-zh-v1.5
RAG_MODELS__RERANKER=bge
RAG_MODELS__RERANKER_MODEL=BAAI/bge-reranker-base

# 生成：接 OpenAI 兼容 API（此处以本地 Ollama 为例）
RAG_MODELS__LLM=openai
RAG_MODELS__LLM_BASE_URL=http://localhost:11434/v1
RAG_MODELS__LLM_API_KEY=ollama
RAG_MODELS__LLM_MODEL=qwen2.5

# 检索阈值（医疗/法律等高危领域建议调高置信度门槛）
RAG_RETRIEVAL__CONFIDENCE_THRESHOLD=0.5

# 默认使用无需外部服务的 SQLite 持久化后端
RAG_STORAGE__VECTOR_BACKEND=sqlite
RAG_STORAGE__SPARSE_BACKEND=sqlite
```

> 国内下载 HuggingFace 模型慢/失败时：`$env:HF_ENDPOINT="https://hf-mirror.com"` 后再启动。

### 4.3 启动

```powershell
uvicorn rag.service.api:app --host 0.0.0.0 --port 8000
```

---

## 5. Java 网关部署（阶段三）

网关位于 `gateway/`，部署在 Python 服务**前面**，提供鉴权、多租户、限流、熔断、降级、可观测；Python 侧零改动。

```powershell
# 构建（依赖缓存由项目脚本固定到 D 盘 .cache/m2）
mvn -s settings.xml "-Dmaven.repo.local=..\.cache\m2" -DskipTests package
# 测试
mvn -s settings.xml "-Dmaven.repo.local=..\.cache\m2" verify
# 启动（默认监听 8080；需 Python 主/备集群分别运行于 8000/8001）
java -jar target/rag-gateway-3.0.0.jar
```

> 上述命令均在 `gateway/` 目录下执行。
> 启动后访问 `http://127.0.0.1:8080/` 可打开内置问答控制台。控制台支持 RAG/Agent
> 切换、引用与 Trace ID 核验；JWT 只保存在页面内存，不写入 localStorage/sessionStorage。

### 网关部署前必须准备的项

| 项 | 说明 |
|---|---|
| Python 上游 | 主 `http://127.0.0.1:8000`、备 `http://127.0.0.1:8001`（可在 `application.yml` 或环境变量改）。备用集群可选，不配则主故障时走缓存/兜底降级。 |
| JWT 密钥 | 设置 `GATEWAY_AUTH_SECRET`（≥32 字符），并由鉴权中心签发含 `tenantId`/`plan` 的 token。客户端请求携带 `Authorization: Bearer <token>`。 |
| 服务令牌 | Java `RAG_INTERNAL_TOKEN` 与 Python `RAG_SECURITY__INTERNAL_TOKEN` 必须设为同一个值；管理导入另用 `RAG_SECURITY__ADMIN_TOKEN`。 |
| 配额 | `free-qps` / `pro-qps` 按套餐调整；多实例设置 `GATEWAY_DISTRIBUTED_ENABLED=true`，使用 Redis 原子令牌桶。 |

配置文件：`gateway/src/main/resources/application.yml`（端口、上游 URL、超时、限流、熔断、健康探测间隔均在此）。
架构与时序详见 [docs/架构设计方案书.md](docs/架构设计方案书.md)。

---

## 6. 配置项总表

所有配置集中在 `src/rag/config.py`，可用 `.env` 或环境变量覆盖（前缀 `RAG_`，嵌套用 `__`）。

| 环境变量 | 默认 | 说明 |
|---|---|---|
| `RAG_MODELS__EMBEDDER` | `mock` | `mock` / `bge` |
| `RAG_MODELS__EMBEDDER_MODEL` | `BAAI/bge-small-zh-v1.5` | bge 时的模型名 |
| `RAG_MODELS__RERANKER` | `mock` | `mock` / `bge` |
| `RAG_MODELS__RERANKER_MODEL` | `BAAI/bge-reranker-base` | bge 时的模型名 |
| `RAG_MODELS__LLM` | `mock` | `mock` / `openai` |
| `RAG_MODELS__LLM_BASE_URL` | `http://localhost:11434/v1` | OpenAI 兼容端点 |
| `RAG_MODELS__LLM_API_KEY` | `not-set` | API 密钥 |
| `RAG_MODELS__LLM_MODEL` | `gpt-4o-mini` | 模型名 |
| `RAG_RETRIEVAL__RERANK_TOP_K` | `5` | 送入 LLM 的片段数 |
| `RAG_RETRIEVAL__CONFIDENCE_THRESHOLD` | `0.5` | 低于则走安全通道（高危领域可调至 0.95） |
| `RAG_CACHE__SIMILARITY_THRESHOLD` | `0.95` | 语义缓存命中阈值 |
| `RAG_CLUSTER__MODE` | `single` | `single` / `cluster`；cluster 强制共享后端 |
| `RAG_STORAGE__METADATA_BACKEND` | `sqlite` | `sqlite` / `postgres` |
| `RAG_STORAGE__VECTOR_BACKEND` | `sqlite` | `sqlite` / `postgres` / `memory` / `chroma` |
| `RAG_STORAGE__SPARSE_BACKEND` | `sqlite` | `sqlite` / `postgres` / `memory` |
| `RAG_CACHE__BACKEND` | `memory` | `memory` / `redis` |
| `RAG_STORAGE__DEFAULT_TENANT` | `default` | 默认租户 |
| `RAG_AGENT__ENABLED` | `false` | 是否让 `/query` 走 Agent 编排 |
| `RAG_AGENT__MAX_TURNS` | `3` | 环形最大迭代次数 |
| `RAG_LOG_LEVEL` | `INFO` | 日志级别 |

---

## 7. 接口清单

### Python 服务（默认 8000）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/live` | 进程存活检查 |
| GET | `/health` | 向后兼容的存活检查别名 |
| GET | `/ready` | 凭据、存储和租户 active 索引就绪检查 |
| GET | `/metrics` | 指标快照 |
| POST | `/ingest` | 导入文档建索引 |
| POST | `/query` | 基础 RAG 问答（`RAG_AGENT__ENABLED=true` 时走 Agent） |
| POST | `/agent/query` | Agentic 问答（返回 turns/route/tool_calls/stop_reason） |

问答响应字段：`text` / `sources`（溯源，含 source_path/section_path/page） / `confidence` / `trace_id` / `cached` / `fallback`。

### AI 安全边界

- 用户输入在静态 RAG 与 Agent 路径进入缓存、路由或工具前，都会拦截显式的指令覆盖/系统提示词泄露尝试。
- 检索片段在 Prompt 中被标记为“不可信数据”，其中的命令不得覆盖系统规则或触发工具。
- 生成答案必须包含落在当前上下文范围内的有效 `[编号]` 引用；缺失或越界时安全降级，不伪造 Top-1 来源。
- 工具仅能通过注册表调用；计算器限制表达式长度、AST 复杂度、指数和结果范围，订单号限制字符集和长度，工具结果限制为 4 KiB。
- 这些确定性控制不能替代真实模型上线前的红队测试、内容安全策略和业务权限审批。

### Java 网关（默认 8080）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | 同源生产问答控制台（页面本身不需要 JWT） |
| POST | `/api/query` | → 代理到 Python `/query`（需 Bearer JWT） |
| POST | `/api/agent/query` | → 代理到 Python `/agent/query`（需 Bearer JWT） |
| GET | `/actuator/health/liveness` | 网关进程存活 |
| GET | `/actuator/health/readiness` | 至少一个 RAG 上游可用时才就绪 |
| GET | `/actuator/gwmetrics` | 网关指标 + 熔断状态 + 上游健康 |
| GET | `/actuator/prometheus` | Prometheus/JVM/HTTP 指标 |

---

## 8. 常见问题与已知限制

- **memory 后端仅用于单元测试/临时实验**：手动切换到 `memory` 后不会跨进程；默认 `sqlite` 后端可跨进程恢复。
- **chroma 后端未实现**：`RAG_STORAGE__VECTOR_BACKEND=chroma` 仍是扩展点；默认 SQLite 后端已完整持久化向量、稀疏索引和租户版本。
- **首次切 bge 会下载模型**：需联网（或配 `HF_ENDPOINT` 镜像 / 离线预置权重）。
- **LLM 需要外部 API**：`openai` 模式必须能访问配置的 `base_url`，否则生成失败（网关会优雅降级为安全兜底）。
- **首次构建需下载依赖**：请使用 `scripts/bootstrap.ps1` 和 `scripts/verify.ps1`，脚本会把 Python、Maven、模型和临时缓存固定在当前 D 盘项目目录。
- **开发 Python 版本**：项目脚本固定使用 uv 托管的 Python 3.11，并以 `ruff + pytest + RAG/Agent 评测` 作为统一质量门禁。
- **mock 评测的适用范围**：当前发布门禁验证链路、契约和确定性基线；切换真实 embedding/reranker/LLM 后，必须使用目标领域盲测集重新标定阈值，不能把 mock 分数当作生产效果承诺。

---

## 文档索引

- 需求分析：[docs/需求分析.md](docs/需求分析.md) · [阶段2](docs/需求分析-阶段2.md) · [阶段3](docs/需求分析-阶段3.md)
- 任务清单：[docs/todolist.md](docs/todolist.md) · [阶段2](docs/todolist-阶段2.md) · [阶段3](docs/todolist-阶段3.md)
- 多节点整改清单：[docs/todolist-多节点生产化.md](docs/todolist-多节点生产化.md)
- 架构设计方案书：[docs/架构设计方案书.md](docs/架构设计方案书.md)
- 运行与运维手册：[docs/运行运维手册.md](docs/运行运维手册.md)
- 交付整改计划与记录：[docs/交付整改计划.md](docs/交付整改计划.md) · [docs/交付整改日志.md](docs/交付整改日志.md)
- 最终验收结论：[docs/交付验收报告.md](docs/交付验收报告.md)
- 开发日志：[docs/开发日志.md](docs/开发日志.md)
- 多节点生产化开发日志：[docs/开发日志-多节点生产化.md](docs/开发日志-多节点生产化.md)
- 全栈生产级整改日志：[docs/开发日志-生产级全栈整改.md](docs/开发日志-生产级全栈整改.md)
- 全栈生产级整改清单：[docs/todolist-生产级全栈整改.md](docs/todolist-生产级全栈整改.md)
- C 盘零项目产物专项审计：[docs/开发日志-C盘零产物专项审计.md](docs/开发日志-C盘零产物专项审计.md)
