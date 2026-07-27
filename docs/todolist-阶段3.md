# 阶段三 TODO List（Java 高可用网关层）

> 原则：Python 零侵入，网关在其"前面"接入；离线可 `mvn -o package`；每模块自测通过再进入下一个；不破坏阶段一/二（Python 59 测试全绿）。
> 状态图例：`[x]` 未开始 `[~]` 进行中 `[x]` 已完成
> 前置：阶段一、二完成。需求见 [需求分析-阶段3.md](需求分析-阶段3.md)。
> 环境：JDK 17 + Maven 3.9.9；Spring Boot 2.7.18 / Cloud 2021.0.9 / Gateway 3.1.x / jjwt（.m2 已缓存）。

---

## J0 · 网关工程脚手架
- [x] J0.1 新建 `gateway/` Maven 工程（pom pin 版本，仅引已缓存依赖）
- [x] J0.2 主类 + `application.yml`（端口/路由/下游 URL/超时/限流配置）
- [x] J0.3 离线构建验证 `mvn -o -q package`
- [x] 验收：编译打包成功，可 `java -jar` 启动

## J3 · 跨语言调用 + TraceId 透传
- [x] J3.1 Gateway 路由 `/api/query`→Python `/query`、`/api/agent/query`→`/agent/query`
- [x] J3.2 TraceId 全局过滤器（生成/透传 `X-Trace-Id`，响应回填）
- [x] J3.3 WebFlux 非阻塞代理（不阻塞事件循环）
- [x] 验收：请求带/不带 traceId 均正确透传，Python 日志继承

## J1 · 鉴权与配额
- [x] J1.1 JWT 工具（HS256 签发/校验，提取 tenantId/plan/userId）
- [x] J1.2 鉴权全局过滤器（缺失/非法/过期 → 401）
- [x] J1.3 多租户注入（`X-Tenant-Id` 强制注入下游）
- [x] J1.4 配额限流过滤器（按 plan 令牌桶，超限 429 + 友好提示）
- [x] 验收：非法 401 / 超限 429 / 合法注入 tenant

## J2 · 熔断/超时/降级隔离
- [x] J2.1 下游超时踢出（Reactor timeout）
- [x] J2.2 熔断器（Resilience4j 或 Gateway CircuitBreaker，失败率/慢调用阈值）
- [x] J2.3 Bulkhead（核心查询信号量隔离）+ FailFast（非核心）取舍
- [x] J2.4 fallback 路由（熔断/异常返回结构化兜底，保 traceId）
- [x] 验收：下游故障触发熔断/降级，网关不崩溃

## J4 · 多级降级 + 安全回滚 + 健康探测
- [x] J4.1 多级降级链（主 Python → 备 Python → 缓存 → 兜底话术）
- [x] J4.2 兜底不透传半成品，保留溯源位 + fallback=true
- [x] J4.3 健康探测（定时探 Python `/health`，不健康切降级）
- [x] 验收：主故障秒级切降级，返回兜底

## J5 · 可观测性 SLA
- [x] J5.1 Actuator health/metrics 暴露
- [x] J5.2 自定义指标（请求数/限流拒绝/降级次数/下游延迟）
- [x] J5.3 熔断器状态可见
- [x] 验收：`/actuator/health` `/actuator/metrics` 可访问

## J6 · 集成测试 + 文档收尾
- [x] J6.1 单元测试（JWT/限流/降级过滤器 + WebTestClient）
- [x] J6.2 `mvn -o test` 通过
- [x] J6.3 架构设计方案书 `docs/架构设计方案书.md`（架构图/时序图/契约/部署容量/关键决策）
- [x] J6.4 更新 README / 开发日志 / 本 todolist
- [x] J6.5 回归 Python `py -m pytest -q` 仍 59 passed
- [x] 验收：全部通过，方案书交付

---

## 执行顺序建议
`J0 → J3 → J1 → J2 → J4 → J5 → J6`
（先能构建能代理透传，再叠加鉴权配额，然后熔断降级与健康切换，最后可观测与测试文档。）

