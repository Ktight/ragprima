# 阶段二 TODO List（Agentic 层）

> 原则：复用阶段一组件，Agent 层旁挂 + 配置开关切换；每模块自测通过再进入下一个；不破坏阶段一 30 个测试。
> 状态图例：`[ ]` 未开始 `[~]` 进行中 `[x]` 已完成
> 前置：阶段一完成。需求见 [需求分析-阶段2.md](需求分析-阶段2.md)。

---

## A0 · Agent 基础设施
- [x] A0.1 新增 `src/rag/agent/` 包
- [x] A0.2 配置扩展 `AgentSettings`（enabled/max_turns/L2 阈值/L3 超时/工具超时等）
- [x] A0.3 Agent 数据模型（RouteDecision/AgentState/Evaluation/ToolCall/AgentAnswer）
- [x] A0.4 轻量状态机 `graph.py`（节点/边/条件跳转/recursion_limit，预留 LangGraph 适配）
- [x] 验收：包可导入；状态机能跑通简单节点链；阶段一测试不受影响

## A1 · 三层漏斗路由
- [x] A1.1 L1 规则层（正则/关键词词典 → 意图）
- [x] A1.2 L2 语义层（embedding 相似度匹配预置意图）
- [x] A1.3 L3 LLM 推理层（独立短超时 + 回退默认意图）
- [x] A1.4 Router 编排（L1→L2→L3 漏斗，输出 RouteDecision）
- [x] 验收：L1/L2 命中不调 LLM；L3 超时可回退

## A5 · 跨 Agent 记忆
- [x] A5.1 `ShortTermMemory` 接口 + 内存实现（session 级最近 N 轮）
- [x] A5.2 `LongTermMemory` 接口 + SQLite 实现（用户画像/事实）
- [x] A5.3 记忆注入（路由前加载）与异步写入（执行后落库）
- [x] 验收：同 session 连续提问上下文连贯；长期记忆持久化

## A2 · Agent 环形循环
- [x] A2.1 AgentState 初始化与流转
- [x] A2.2 节点：Plan（决定查什么）/ Act（检索+工具）/ Observe（评估）/ Re-plan（是否再来）
- [x] A2.3 护栏：max_turns≤3 / recursion_limit / 熔断（本轮 conf<上轮）/ 原地踏步(相似度>0.95)
- [x] A2.4 终止 → 复用阶段一 Generator 生成带溯源答案
- [x] 验收：多跳问题多轮补检索，turns≤max，熔断可触发

## A3 · CRAG 评估器 + Self-RAG 反思
- [x] A3.1 CRAG 评估器（绿/黄/红灯 + 规则回退，mock 确定性）
- [x] A3.2 Self-RAG 反思（证据是否充分/矛盾）
- [x] A3.3 接入 Observe 节点驱动 Re-plan
- [x] 验收：低质量检索被打红/黄灯并触发补救

## A4 · FLARE 迭代检索
- [x] A4.1 草稿生成 → 低置信度片段识别
- [x] A4.2 以片段为新 Query 补检索（附原文引用防跑偏）
- [x] A4.3 熔断：新旧相似度>0.95 终止
- [x] 验收：低置信度片段触发新 Query 补检索

## A6 · 工具调用安全
- [x] A6.1 Tool 接口 + 注册表
- [x] A6.2 超时/重试/异常降级包装
- [x] A6.3 示例工具（calculator / mock_order_api）
- [x] 验收：工具超时/异常优雅降级不崩溃

## A7 · 冲突仲裁
- [x] A7.1 采集检索置信度 r 与 LLM 自信度 g
- [x] A7.2 仲裁规则（r 高采信；r 低 g 高补检索验证→无据硬降级；皆低安全通道）
- [x] 验收：低 r 高 g 场景最终走安全通道，无无源内容

## A8 · 服务接入 + 测试评测 + 文档
- [x] A8.1 AgentPipeline 编排（路由 → 静态/Agentic → 记忆落库）
- [x] A8.2 `POST /agent/query` + 配置开关切换 `/query`
- [x] A8.3 单元测试（路由/记忆/环形/评估/FLARE/工具/仲裁）
- [x] A8.4 Agent 端到端评测（多跳/证据不足用例）
- [x] A8.5 更新 README / 开发日志 / 本 todolist
- [x] 验收：pytest 全绿（含阶段一回归）；评测跑出指标

---

## 执行顺序建议
`A0 → A1 → A5 → A2 → A3 → A4 → A6 → A7 → A8`
（先地基与路由，再记忆，然后环形循环及其评估/迭代能力，接着工具与仲裁，最后服务接入与测试文档。）

---

## 阶段二完成状态（2026-07-19）
- **A0–A8 全部完成**。`pytest` 59 passed（阶段一 30 回归 + 阶段二 29）。
- Agent 端到端评测：路由准确率 100% / 护栏合规率 100% / 断言通过率 100%（mock 模型）。
- 交付：三层漏斗路由、跨 Agent 记忆、环形循环（CRAG/Self-RAG + 三重护栏）、FLARE、工具安全、冲突仲裁、`/agent/query` + 配置开关。
- 命令：测试 `py -m pytest -q`；Agent 评测 `py -m rag.agent.eval`；服务 `uvicorn rag.service.api:app`（`RAG_AGENT__ENABLED=true` 令 `/query` 走 Agent）。

