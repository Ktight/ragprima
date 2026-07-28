# 生产级全栈整改清单

> 日期：2026-07-28  
> 目标：让项目从“后端 API 工程基线”提升为可操作、可观测、失败语义明确的全栈生产工程基线。

## P0：用户入口与前端安全

- [x] 网关根路径提供同源问答控制台，不再返回 404。
- [x] 支持 RAG/Agent 模式、会话 ID、示例问题、加载/超时/错误状态。
- [x] 展示答案、置信度、来源、Trace ID、路由、停止原因和原始响应。
- [x] JWT 只保存在页面内存，不写入 Web Storage，不把生产签发能力放入前端。
- [x] 禁止使用 `innerHTML` 渲染响应，避免知识库内容形成 DOM XSS。
- [x] CSP、X-Frame-Options、nosniff、Referrer-Policy、Permissions-Policy。
- [x] 响应式布局、键盘提交、焦点状态、reduced-motion 和语义标签。
- [~] 浏览器自动截图/交互门禁：当前浏览器控制运行时需要写 C 盘临时资产，与“禁止 C 盘写入”约束冲突；
  已完成 HTTP、DOM 静态、CSP 和真实 API 测试，保留目标 CI 的 Playwright 视觉门禁。

## P0：公开 API 契约

- [x] `Map<String,Object>` 改为强类型 `QueryRequest`。
- [x] 问题非空、最大 4096 字符；会话最大 128 字符；过滤器最多 20 项。
- [x] 拒绝未知字段及调用方传入的 `tenant_id`，租户只取已验证 JWT。
- [x] 401/429/503/400 使用稳定 `code/error/status/trace_id/fallback` 错误包。
- [x] 不安全 Trace ID 被替换，避免日志污染和响应头异常。
- [x] Python 可纠正的 4xx 保持原状态，不计为熔断失败、不转为 200 fallback。

## P0：后端故障边界

- [x] Python 实际读取请求体并执行上限校验，不能用缺失/伪造 Content-Length 绕过。
- [x] 入库参数错误为 400、同租户入库冲突为 409、依赖不可用为 503、未知异常为 500。
- [x] Python 内部 API 增加 no-store、nosniff、拒绝嵌入和 no-referrer。
- [x] 网关启动配置校验内部令牌、QPS、超时、窗口和并发参数。
- [x] 网关初始上游状态改为 DOWN，探测成功前不得错误切流。

## P1：可观测性与入口保护

- [x] Readiness 包含主/备 RAG 上游状态；Liveness 与业务就绪分离。
- [x] 暴露 `/actuator/prometheus`，保留 `/actuator/gwmetrics`。
- [x] Nginx API 每 IP 20 r/s、burst 40；JWT 后仍执行租户套餐限流。
- [x] Edge 生成并透传请求 ID，网关校验后贯穿 Python。
- [x] Nginx worker connections 从 1024 调整为 4096。

## 自动化门禁

- [x] JavaScript `node --check`。
- [x] 前端无内联脚本/样式，CSP 可使用 `script-src/style-src 'self'`。
- [x] Python ruff 通过；真实 Redis 下 84 passed、1 PostgreSQL live 条件跳过。
- [x] Java 真实 Redis 下 28/28；Maven `verify` 与可执行 JAR 成功。
- [x] Compose 生产配置静态解析通过。
- [x] 实际进程：页面、Readiness、Prometheus、401、200 有源答案、409 无索引租户均通过。
- [x] 新增 D 盘写入边界门禁，并接入初始化与总验证的首个步骤。
- [x] C 盘项目标识只读审计零命中；用户截图、系统临时文件和 Codex 受管目录均未误动。
- [x] D 盘正向门禁与 C 盘负向门禁均通过。

## 目标环境仍需完成

- [ ] CI 增加 Chromium/Playwright 桌面与移动端截图、键盘和无障碍扫描。
- [ ] 在 Docker 发布机执行 Nginx `nginx -t`、镜像实构建、SBOM、签名、漏洞扫描。
- [ ] 正式身份系统迁移为 OIDC/JWKS；短期令牌、刷新、撤销和密钥轮换演练。
- [ ] Prometheus 抓取、Grafana 看板、SLO 告警和告警路由实测。
- [ ] PostgreSQL/Redis HA、故障切换、PITR、峰值/长稳和 RPO/RTO 验收。
- [ ] 真实模型与目标领域盲测集重新标定准确率、安全和延迟阈值。
