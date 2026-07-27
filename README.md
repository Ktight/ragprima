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
# 1. 安装（含解析 + 服务 + 开发依赖，不含重型模型库）
pip install -e ".[parse,serve,dev]"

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
# 导入（注意：memory 后端不跨进程，需与 query 同一进程；见第 8 节）
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/ingest -ContentType application/json -Body '{"path":"data/raw/sample.md"}'

# 问答
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/query -ContentType application/json -Body '{"question":"安装设备前需要确认什么电压"}'
```

运行测试确认环境就绪：

```powershell
pytest                    # 期望 59 passed
python -m rag.eval        # RAG 评测（mock: Recall 100% / Accuracy 85%）
python -m rag.agent.eval  # Agent 评测（mock: 100%/100%/100%）
```

---

## 3. 需要你自行准备的外部依赖（必读）

下表列出所有「需要接 API」或「需要下载/部署中间件」的位置。**默认全部为 mock，可全部跳过。** 只有切换到真实实现时才需要。

| 能力 | 默认 | 真实选项 | 你需要做什么 | 联网/下载 |
|---|---|---|---|---|
| **Embedding 模型**（向量化） | `mock` | `bge` | 安装 `sentence-transformers`；首次运行**自动从 HuggingFace 下载**模型 `BAAI/bge-small-zh-v1.5`（约 100MB） | 需联网下载模型权重（可离线预置） |
| **Reranker 模型**（重排） | `mock` | `bge` | 同上，下载 `BAAI/bge-reranker-base`（约 1.1GB） | 需联网下载模型权重 |
| **LLM**（答案生成） | `mock` | `openai` | **接一个 OpenAI 兼容的 API**（OpenAI 官方 / Ollama / vLLM / 通义 / DeepSeek 等），提供 `base_url` + `api_key` + `model` | 需可访问该 API 端点 |
| **向量数据库**（持久化） | `memory`（进程内） | `chroma` | 下载并接入 Chroma（见下方说明） | 需安装 chromadb |
| **网关鉴权密钥** | 内置示例密钥 | 自定义 | 生产必须替换 `gateway.auth.secret`（HS256 密钥，≥32 字节），并由鉴权中心签发 JWT | 无 |
| **网关分布式限流**（可选） | 内存令牌桶 | Redis | 多网关实例共享配额时需部署 Redis（当前代码为内存实现，生产化替换） | 需部署 Redis |

### 3.1 需要「接 API」的地方 → 只有 **LLM**

LLM 是唯一需要外部 API 的组件。它走 **OpenAI 兼容协议**，因此可对接：

- **OpenAI 官方**：`base_url=https://api.openai.com/v1`，`api_key=sk-...`
- **本地 Ollama**（推荐本地免费方案）：`base_url=http://localhost:11434/v1`，`api_key=ollama`，`model=qwen2.5`
- **vLLM / 通义千问 / DeepSeek / Moonshot 等**任何兼容 `/chat/completions` 的服务

> Embedding / Reranker 的 `bge` 走**本地模型推理**（非 API），不需要 key，只需首次下载模型权重。若你想用 API 化的 embedding，需要自行扩展 `build_embedder`（当前工厂仅支持 `mock`/`bge`）。

### 3.2 需要「下载中间件/模型」的地方

- **BGE 模型权重**：切 `bge` 时由 `sentence-transformers` 自动从 HuggingFace 拉取；国内网络建议设置镜像 `HF_ENDPOINT=https://hf-mirror.com` 或提前离线放置到本地缓存目录。
- **Chroma 向量库**：`pip install chromadb`。⚠️ 注意：当前仓库 `chroma` 后端为**预留接口**（`rag/storage/chroma_store.py` 尚未实现），直接切换会报导入错误；如需持久化生产落地需先补齐该实现。
- **Ollama**（若选本地 LLM）：从 https://ollama.com 下载安装，`ollama pull qwen2.5` 后运行。
- **Redis**（若网关做分布式限流）：部署 Redis 并将令牌桶替换为 Redis 实现（当前为内存实现）。

---

## 4. 生产部署（接真实模型 + 中间件）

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

# 向量后端（chroma 需先补齐实现，见第 3.2/8 节）
RAG_STORAGE__VECTOR_BACKEND=memory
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
# 构建（离线；offline-settings.xml 用本地 .m2 镜像，绕过 _remote.repositories 校验）
mvn -s offline-settings.xml -DskipTests package   # 产出 target/rag-gateway-3.0.0.jar
# 测试
mvn -s offline-settings.xml test                  # 期望 15 passed
# 启动（默认监听 8080；需 Python 主/备集群分别运行于 8000/8001）
java -jar target/rag-gateway-3.0.0.jar
```

> 上述命令均在 `gateway/` 目录下执行。

### 网关部署前必须准备的项

| 项 | 说明 |
|---|---|
| Python 上游 | 主 `http://127.0.0.1:8000`、备 `http://127.0.0.1:8001`（可在 `application.yml` 或环境变量改）。备用集群可选，不配则主故障时走缓存/兜底降级。 |
| JWT 密钥 | **生产必改** `gateway.auth.secret`（≥32 字节 HS256 密钥），并由鉴权中心签发含 `tenantId`/`plan` 的 token。客户端请求携带 `Authorization: Bearer <token>`。 |
| 配额 | `free-qps` / `pro-qps` 按套餐调整（内存令牌桶；多实例需换 Redis）。 |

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
| `RAG_STORAGE__VECTOR_BACKEND` | `memory` | `memory` / `chroma`（chroma 待补齐实现） |
| `RAG_STORAGE__DEFAULT_TENANT` | `default` | 默认租户 |
| `RAG_AGENT__ENABLED` | `false` | 是否让 `/query` 走 Agent 编排 |
| `RAG_AGENT__MAX_TURNS` | `3` | 环形最大迭代次数 |
| `RAG_LOG_LEVEL` | `INFO` | 日志级别 |

---

## 7. 接口清单

### Python 服务（默认 8000）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 健康检查 + 当前索引版本 |
| GET | `/metrics` | 指标快照 |
| POST | `/ingest` | 导入文档建索引 |
| POST | `/query` | 基础 RAG 问答（`RAG_AGENT__ENABLED=true` 时走 Agent） |
| POST | `/agent/query` | Agentic 问答（返回 turns/route/tool_calls/stop_reason） |

问答响应字段：`text` / `sources`（溯源，含 source_path/section_path/page） / `confidence` / `trace_id` / `cached` / `fallback`。

### Java 网关（默认 8080）

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/query` | → 代理到 Python `/query`（需 Bearer JWT） |
| POST | `/api/agent/query` | → 代理到 Python `/agent/query`（需 Bearer JWT） |
| GET | `/actuator/health` | 存活/就绪 |
| GET | `/actuator/gwmetrics` | 网关指标 + 熔断状态 + 上游健康 |

---

## 8. 常见问题与已知限制

- **memory 向量后端不跨进程**：`/ingest` 与 `/query` 必须在同一进程；`--reload` 多 worker 会导致导入后查不到。生产请用持久化后端（chroma 待补齐）或单进程运行。
- **chroma 后端未实现**：`RAG_STORAGE__VECTOR_BACKEND=chroma` 目前会因缺 `rag/storage/chroma_store.py` 报错，需要先实现该类。元数据/版本已用 SQLite 持久化。
- **首次切 bge 会下载模型**：需联网（或配 `HF_ENDPOINT` 镜像 / 离线预置权重）。
- **LLM 需要外部 API**：`openai` 模式必须能访问配置的 `base_url`，否则生成失败（网关会优雅降级为安全兜底）。
- **网关离线构建**：必须带 `-s offline-settings.xml`，否则本地缓存件的 `_remote.repositories` 校验会阻断。
- **`ruff`** 在 Python 3.14 下安装受阻，当前以 `pytest` 作为质量门禁。

---

## 文档索引

- 需求分析：[docs/需求分析.md](docs/需求分析.md) · [阶段2](docs/需求分析-阶段2.md) · [阶段3](docs/需求分析-阶段3.md)
- 任务清单：[docs/todolist.md](docs/todolist.md) · [阶段2](docs/todolist-阶段2.md) · [阶段3](docs/todolist-阶段3.md)
- 架构设计方案书：[docs/架构设计方案书.md](docs/架构设计方案书.md)
- 开发日志：[docs/开发日志.md](docs/开发日志.md)
</content>
