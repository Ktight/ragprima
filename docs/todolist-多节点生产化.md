# 多节点生产化整改清单

> 目标：在不破坏单节点开发模式的前提下，形成可水平扩展、共享状态一致、可验证、可回滚的多节点生产工程基线。
> 状态定义：`[x]` 已实现并通过对应门禁；`[~]` 已实现但受当前环境限制，需 CI/目标环境完成；`[ ]` 未完成。

## P0 共享数据平面

- [x] 配置增加 `single/cluster` 模式，cluster 拒绝 SQLite、内存缓存和内存会话降级。
- [x] 元数据迁移到 PostgreSQL，租户 active 版本使用唯一索引和事务级 advisory lock。
- [x] 密集向量迁移到 pgvector，维度显式校验，按租户/版本过滤，建立 HNSW 索引。
- [x] 稀疏检索迁移到 PostgreSQL tsvector + GIN。
- [x] 提供幂等初始化 SQL，表名、索引名与运行时代码一致。
- [~] 双 PostgreSQL 客户端跨实例读写测试已加入 CI；本机无 PostgreSQL/Docker daemon，未执行本地 live gate。

## P1 共享协调、缓存和记忆

- [x] RAG 答案缓存迁移到 Redis，键包含租户、索引版本和问题摘要，设置 TTL。
- [x] Agent 短期记忆和长期画像迁移到 Redis。
- [x] 索引导入、回滚和删除增加租户级可续租分布式锁，释放时校验所有权 token。
- [x] 非默认租户会话键强制命名空间；默认租户保留旧键兼容已有调用。
- [x] 使用两个独立客户端完成真实 Redis 共享缓存、共享会话和互斥锁验证。
- [x] 显式使用 RESP2，兼容旧 Redis 与 Redis 7。

## P2 多网关一致性

- [x] 抽象租户限流接口；开发模式保留内存令牌桶。
- [x] 集群模式使用 Redis Lua 原子令牌桶和 Redis 服务端时间。
- [x] Redis 限流异常失败关闭并返回 503，不允许绕过套餐配额。
- [x] 网关降级缓存抽象为共享后端；集群模式使用 Redis TTL 缓存。
- [x] 缓存键包含租户并做 SHA-256，禁止跨租户命中和无界键。
- [x] Redis 健康检查仅在分布式模式开启，避免单机开发被本地 Redis 误判为不健康。
- [x] Java Redis 双实例用例通过；配额后端异常 503 失败关闭用例通过。

## P3 生产部署拓扑

- [x] 增加 `compose.production.yaml`：2×RAG、2×Gateway、Nginx、PostgreSQL/pgvector、Redis。
- [x] 仅 Edge 暴露公网端口；RAG 管理口仅绑定 `127.0.0.1:8001`。
- [x] 容器采用非 root、只读根文件系统、`no-new-privileges`、能力裁剪、资源上限和停止宽限期。
- [x] PostgreSQL/Redis 使用持久卷，RAG 原始资料只读挂载。
- [x] 增加 liveness/readiness，依赖按健康状态启动。
- [x] 增加无真实密钥的 `.env.production.example`，所有秘密必须由部署环境注入。
- [x] Compose 静态配置解析通过。
- [~] 当前机器 Docker daemon 未运行，镜像实构建和容器故障切换需在发布机执行。

## P4 发布门禁

- [x] Python 锁文件包含 PostgreSQL、pgvector 和 Redis 依赖。
- [x] Python 全量测试加入真实 Redis 双客户端门禁。
- [x] CI Python job 增加 pgvector/Redis 服务，执行跨实例共享数据测试。
- [x] CI Gateway job 增加 Redis 服务，执行共享限流/缓存测试。
- [x] 静态检查和 `git diff --check`。
- [x] 最终 Python 全量回归、RAG/Agent 评测。
- [x] 最终 Maven `verify` 和可执行 JAR。
- [x] 生产 Compose 静态解析复验。

## P5 运维与交付

- [x] 更新启动、探针、首次入库、扩缩容和故障定位说明。
- [x] 记录所有修改前后、失败尝试、原因和成功/失败结论。
- [x] 补齐 PostgreSQL/Redis 备份恢复要求、恢复顺序及发布回滚检查表。
- [x] 本模块门禁全部满足后按共享 RAG、分布式网关、生产部署拆分本地提交。
- [x] 只推送 `ragprima` 的 `codex/delivery-remediation`，推送后核对远端提交和 `main` 未变化。

## 上线前环境验收（不能由本机 mock 替代）

- [ ] 使用真实 embedding/reranker/LLM 和目标领域盲测集重新标定门禁。
- [ ] 在目标规格执行峰值、长稳、故障注入和连接池容量测试。
- [ ] 验证 PostgreSQL 高可用、Redis 高可用、备份加密、异地恢复及 RPO/RTO。
- [ ] 接入秘密管理、JWKS、集中日志、告警、镜像扫描、SBOM 和签名。
- [ ] 完成业务安全红队与上线审批。
