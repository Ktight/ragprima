# 项目 TODO List（模块化执行计划）

> 原则：分模块逐个执行；每个模块完成后自测通过再进入下一个。阶段一聚焦纯 Python RAG，架构预留 Agent / Java 网关扩展点。
> 状态图例：`[ ]` 未开始 `[~]` 进行中 `[x]` 已完成
>
> **阶段一进度：M0–M9 全部完成，`pytest` 30 passed，评测 Recall 100% / Accuracy 85%（mock 模型）。**
> 详细记录见 [开发日志.md](开发日志.md)。

---

## M0 · 项目脚手架与基础设施
- [x] M0.1 初始化项目结构（`src/rag/`, `tests/`, `data/`, `docs/`）
- [x] M0.2 `pyproject.toml`：依赖分组（core / parse / retrieval / serve / dev），声明 Python 版本兼容范围
- [x] M0.3 集中配置 `config.py`（pydantic-settings + `.env.example`）：分块大小、Top-N/K、阈值、模型地址
- [x] M0.4 日志与 TraceId 工具（结构化日志、每请求 trace_id 贯穿）
- [x] M0.5 抽象接口定义：`Embedder` / `Reranker` / `LLMClient` / `VectorStore` / `SparseIndex`（依赖注入）
- [x] M0.6 README 骨架（安装 / 入库 / 启动 / 调用）
- [x] 验收：`pip install -e .` 成功；配置可加载；pytest 通过

## M1 · 离线知识工程（Indexing Pipeline）
- [x] M1.1 文档解析器（按格式路由）：PDF/Word/网页/Markdown/TXT
- [x] M1.2 层次结构提取：TOC → 篇/章/节/段 父子树（node_id/parent_id/level）
- [x] M1.3 智能分块：滑动窗口（512token/15% overlap）
- [x] M1.4 双重向量化：密集向量（Embedder）+ 稀疏 BM25 倒排
- [x] M1.5 元数据挂载（source/section_path/hash/tenant_id 占位）
- [x] M1.6 预索引校验：内容哈希去重、空块/超长块检测
- [x] M1.7 索引版本管理：index_version 生成、active/staged 状态、切换与一键回滚
- [x] M1.8 入库 CLI：`ingest <path>` 批量建索引
- [x] 验收：导入示例文档成功建混合索引，版本号+层次树+双向量落地，回滚可用

## M2 · 数据模型与存储
- [x] M2.1 数据模型落地（Document/Node/Chunk/IndexVersion/Provenance）
- [x] M2.2 向量存储 InMemoryVectorStore（VectorStore 接口，预留 Chroma）
- [x] M2.3 稀疏索引实现（纯 Python BM25）
- [x] M2.4 元数据/版本存储（SQLite）
- [x] 验收：可写入/读取/按 tenant_id+index_version 过滤查询

## M3 · 在线检索（Retrieval Pipeline）
- [x] M3.1 预检索：查询改写、元数据条件抽取、意图路由（父块/子块）
- [x] M3.2 混合召回：向量 + BM25 并行（ThreadPoolExecutor），各取 Top-N
- [x] M3.3 RRF 融合成统一候选列表 Top-K
- [x] M3.4 重排：Cross-Encoder（Reranker 接口）精筛 Top-K
- [x] M3.5 置信度评估与阈值门控
- [x] M3.6 后检索：递归补父级（max_depth=1/衰减0.5）
- [x] M3.7 后检索：MMR 去重 + 超长上下文压缩
- [x] 验收：给定 query 返回带分数的 Top-K 干净上下文，召回率可测

## M4 · 生成与强制溯源（Generation & Provenance）
- [x] M4.1 Prompt 构建（干净上下文 + 原问题 + 系统指令常量前缀）
- [x] M4.2 LLM 调用（LLMClient 接口，超时+重试）
- [x] M4.3 溯源绑定：答案句 → chunk_id 的 1:N Provenance 映射
- [x] M4.4 安全通道：置信度过低/无上下文 → 强制"无法回答"
- [x] 验收：返回 answer + sources + confidence；低置信度走安全通道

## M5 · 缓存与性能
- [x] M5.1 语义缓存（相似度≥阈值直接返回，附 cached 标记）
- [x] M5.2 缓存更新/失效策略（随 index_version 变更失效）
- [x] M5.3 线程池隔离（混合召回并行）
- [x] 验收：相同/相似问题命中缓存直接返回

## M6 · 服务接口层（FastAPI）
- [x] M6.1 `POST /query`（question/filters → answer/sources/confidence/trace_id）
- [x] M6.2 `GET /health`
- [x] M6.3 Pipeline 编排：顺序基线 + 条件节点（缓存短路/置信度门控）
- [x] M6.4 统一异常处理与降级兜底
- [x] 验收：本地起服务，调用返回结构化结果

## M7 · 可观测性（基础版）
- [x] M7.1 TraceId 贯穿全链路日志
- [x] M7.2 指标采集：召回数/置信度/端到端延迟/缓存命中率
- [x] M7.3 指标输出（`/metrics` 简版）
- [x] 验收：一次请求可按 trace_id 串起全链路，指标有数值

## M8 · 测试与评测
- [x] M8.1 关键模块单元测试（解析/分块/RRF/重排/溯源/安全通道/缓存）
- [x] M8.2 小规模评测集（20 条）
- [x] M8.3 评测脚本：召回率 / 准确率输出
- [~] M8.4 lint（ruff 在 Py3.14 安装受阻，暂以 pytest 门禁；见开发日志）
- [x] 验收：pytest 30 passed；评测脚本跑出指标

## M9 · 文档收尾
- [x] M9.1 完善 README（架构、快速开始、配置说明、API 示例、已知限制）
- [x] M9.2 更新本 todolist 状态 + 已知限制
- [x] 验收：新人按 README 可从零跑通

---

## 阶段二预留（Agentic 层 —— 后续优化为 Agent 项目）
- [ ] A1 三层漏斗路由：L1 规则（正则/词典）→ L2 语义意图 → L3 LLM 推理（各层置信度阈值 + 回滚）
- [ ] A2 LangGraph State Schema 定义 + Plan→Act→Observe→Re-plan 循环（recursion_limit / max_turns≤3）
- [ ] A3 环形模式：CRAG 评估器（绿/黄/红灯）+ Self-RAG 反思令牌 + 熔断（新一轮置信度低于上一轮即退出）
- [ ] A4 迭代检索（FLARE：低置信度 Token → 新 Query）
- [ ] A5 跨 Agent 记忆：短期工作记忆（Redis）+ 长期结构化记忆（用户画像持久化）
- [ ] A6 工具调用安全：超时/重试/异常降级
- [ ] A7 冲突仲裁：检索置信度 vs LLM 自信度冲突时的裁决逻辑

## 阶段三预留（Java 高可用网关层）
- [ ] J1 Spring Cloud Gateway 鉴权（JWT + TenantId）与配额限流
- [ ] J2 Resilience4j 熔断/超时/降级（Fail Fast vs Bulkhead）
- [ ] J3 gRPC/HTTP2 跨语言调用 + TraceId 透传至 Python
- [ ] J4 多级降级链路（备选模型 → 缓存答案 → 兜底话术，保溯源不丢）
- [ ] J5 索引一键回滚联动 + 智能告警规则
- [ ] J6 多租户强隔离（向量库/ES 强制租户过滤）
- [ ] J7 Python OOM 快速感知与流量秒级切换

---

## 执行顺序建议（已按此执行）
`M0 → M2 → M1 → M3 → M4 → M6 → M5 → M7 → M8 → M9`
（先地基与存储，再离线索引，后在线链路，接着生成溯源与接口打通，最后缓存/观测/测试/文档。阶段二三在阶段一验收后启动。）
