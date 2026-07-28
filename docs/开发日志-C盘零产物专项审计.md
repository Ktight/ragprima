# C 盘零项目产物专项审计

> 日期：2026-07-28  
> 分支：`codex/delivery-remediation`  
> 范围：本项目及本任务可明确归属的依赖、缓存、构建、测试、日志和临时产物

## 1. 目标与边界

本次专项工作的目标是确保项目生成的可写内容只落在
`D:\llm\ag_project_demo`。审计不会移动或删除无法证明由本项目生成的用户文件、系统运行时、
Codex 安装内容或 Codex 受管会话目录；这些内容不属于项目交付物，擅自处理会造成数据丢失或破坏当前任务。

## 2. 修改前

- `bootstrap.ps1` 已将 uv、pip、HuggingFace、Torch、Python 环境和 TEMP/TMP 指向 D 盘。
- `verify.ps1` 已将 pytest、Maven 本地仓库、Java 临时目录和每次测试运行目录指向 D 盘。
- 备份与恢复脚本已强制源和目标位于 D 盘。
- 缺少一个在写入前统一验证仓库位置和上述路由标记的自动化门禁。
- 项目服务在本轮审计开始时已经停止，8080/8000 均无监听，不能继续作为可测试交付状态。

## 3. C 盘只读审计

### 检查位置

1. `C:\Users\20130\AppData\Local\Temp`
2. `C:\Users\20130\.cache`
3. 当前任务可见的 Codex 可视化会话目录

使用项目名和本轮运行标识
`ag_project_demo`、`ragprima`、`production-improvement`、`python-live-20260728`、
`java-live-20260728`、`frontend-contract` 进行只读匹配，结果均为零。

### 没有迁移的内容及原因

- `codex-clipboard-*.png` 是用户提供的截图，不是本项目生成物。
- 可视化会话目录中的 `.git`、`.codex`、`.agents` 是 Codex 受管骨架，不是项目产物；
  移动后会破坏当前任务。
- 系统 Temp 中其他近期文件无法归属本项目，因此不误删、不误移。

结论：没有发现可明确归属本项目且需要从 C 盘迁移的文件。本轮迁移数量为 0；这是“没有目标”，
不是迁移失败。

## 4. 模块改进

新增 `scripts/assert-disk-boundary.ps1`，并在 `bootstrap.ps1` 与 `verify.ps1` 的任何项目写入前调用：

1. 仓库解析后的根盘必须为 `D:\`。
2. `.cache`、`.runtime`、`data\index`、`gateway\target` 必须解析到 D 盘。
3. 已存在的写入根不能是目录联接或符号链接，防止根路径逃逸到其他盘。
4. 初始化与验证脚本必须保留 TEMP/TMP、uv、pip、模型、pytest、Maven 和 Java 临时目录的路由标记。
5. 不满足任一条件时失败关闭，不开始依赖安装、构建或测试。

### 前后对比

| 项目 | 修改前 | 修改后 |
|---|---|---|
| D 盘约束 | 依赖各脚本自行设置 | 写入前统一门禁 |
| 仓库误放 C 盘 | 脚本可能继续执行 | 立即非零退出 |
| 写入根链接逃逸 | 没有显式检查 | 拒绝根目录联接/符号链接 |
| 配置退化 | 依赖人工评审 | 缺失关键路由标记即失败 |
| 审计证据 | 分散在历史日志 | 独立专项日志和可重复命令 |

## 5. 遇到的问题、处理与原因

### 问题一：Windows PowerShell 执行策略阻止脚本

- 现象：直接调用 `.ps1` 返回 `PSSecurityException`。
- 原因：本机执行策略禁止直接加载脚本，不是门禁语法或业务逻辑失败。
- 处理：仅对验证子进程使用 `powershell.exe -NoProfile -ExecutionPolicy Bypass -File ...`，
  不修改机器级执行策略。
- 结果：成功；D 盘项目返回 0，模拟 `C:\Users\20130` 返回非零并明确报告拒绝原因。

### 问题二：旧 pytest 缓存 ACL 阻止递归扫描

- 现象：初版门禁递归枚举 `.runtime\pytest-cache` 时返回 Access Denied。
- 原因：该历史目录由不同权限上下文创建，ACL 与当前进程不一致。
- 失败方案：递归检查每个历史缓存子项。它会让合法的 D 盘项目因旧 ACL 无法验证。
- 成功方案：检查所有脚本实际使用的固定写入根、盘符、根链接和路由标记；每次测试继续使用
  `.runtime\runs\<时间戳-进程号>` 独立目录，不删除、不复用旧缓存。
- 结果：门禁成功，且没有采取接管 ACL 或删除历史目录等破坏性操作。

### 问题三：进程命令行查询权限不足

- 现象：`Get-CimInstance Win32_Process` 返回拒绝访问。
- 处理：改用非特权的 `Get-Process`、监听端口和 HTTP 健康端点三项交叉验证。
- 结果：确认旧 PID 已停止，而不是把权限错误误报为运行中。

## 6. 验证记录

- PowerShell 三个相关脚本语法解析：通过。
- D 盘正向门禁：通过。
- C 盘负向门禁：按预期非零退出。
- `verify.ps1 -SkipJava -SkipEval`：
  - ruff：通过；
  - pytest：83 passed、2 skipped；
  - 1 个第三方 Starlette/httpx 弃用告警，不是业务失败。
- 项目可写数据当前均位于 D 盘：
  - `.runtime`：约 196.53 MB；
  - `.cache`：约 324.58 MB；
  - `gateway\target`：约 46.59 MB；
  - `data\index`：约 0.97 MB。

## 7. 结论

在可控制、可归属的项目范围内，未发现 C 盘项目产物，且新增自动门禁防止后续初始化、测试和构建
从非 D 盘仓库开始。操作系统、Codex 应用和既有第三方运行时本身是否占用 C 盘不属于该仓库可控制范围，
不能通过移动项目文件安全消除；项目交付物与本任务生成物的“只写 D 盘”要求已自动化。

## 8. 推送后的启动与复测

### 启动编排问题

1. `Start-Process` 在当前宿主环境合并同时存在的 `PATH` 与 `Path` 时抛出重复键异常。
2. 尝试改用 `ProcessStartInfo` 构造去重环境，但当前 Windows PowerShell/.NET 返回空的
   `Environment`/`EnvironmentVariables` 字典，方案失败。
3. 使用原生长运行会话直接启动服务成功。执行 Python/Java 前已设置 D 盘 TEMP/TMP；
   Java 额外使用 D 盘 `java.io.tmpdir`，项目日志和运行目录位于
   `.runtime\live-20260728`。
4. Python 首次被误判为未启动，是因为检查了不存在的 `/health/ready`，服务实际端点为
   `/live` 与 `/ready`。改用真实端点后两者均返回 200。

这些失败均发生在启动编排层：没有改动业务代码、没有写 C 盘项目文件，也没有把失败包装成成功。

### 最终在线证据

- Python `/live`：200，`{"status":"alive"}`。
- Python `/ready`：200，`{"status":"ready"}`。
- Gateway `/`：200，CSP 为仅同源脚本与样式。
- Gateway `/actuator/health/readiness`：200，状态 `UP`。
- 无 JWT 查询：401。
- 有效 JWT 查询：200，`fallback=false`、`confidence=0.7857`、1 条来源和 Trace ID。
- 远端 `ragprima/codex/delivery-remediation` 指向专项提交；
  `ragprima/main` 保持 `22a178eabb8a196d1522caf49a30afafe30e7c1c`，未写入。
