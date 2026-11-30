# 安全审查检查清单（`security`）

本清单供 `security` 角色在产出 `security.md` 时使用，覆盖 OWASP Top 10 与工程高频漏洞面。

> **硬规则**：
> 1. `security` 只读只打回，不修改业务代码；不看 `dev` 的对话推理过程。
> 2. 每条安全发现必须在 `security.md` 头部 `[[findings]]` 中记录为 `S-n`，并填写 `cwe`（如 `CWE-639`）、`severity`、`location`、`summary`、`expected`。
> 3. 任何未修复的 `blocker`（严重/高危）发现必须阻断合并，除非经 `human` 在 `## 风险接受` 中显式签字接受并写明补偿措施与到期日。

---

## 一、鉴权与访问控制（OWASP A01 / A07）

- **SEC-01（服务端强制鉴权）**：所有非公开接口、管理端接口、Webhook 与文件下载端点均在服务端校验身份，不依赖前端隐藏按钮或客户端传入的 `userId`/`role` 字段（`CWE-306` / `CWE-862`）。
- **SEC-02（防水平/垂直越权 IDOR & BOLA）**：按对象 ID 查询、修改、删除或导出资源时，强制校验当前登录主体对该资源的所有权或租户归属（`CWE-639` / `CWE-863`）。
- **SEC-03（会话、Token 与密码策略）**：密码使用强哈希（Argon2 / bcrypt / scrypt）存储；JWT 严格校验签名算法（拒绝 `alg: none`）、签发者与过期时间；登录/找回密码/验证码接口具备防暴力破解限流或锁定策略（`CWE-287` / `CWE-307` / `CWE-916`）。

## 二、注入与输入校验（OWASP A03 / A10）

- **SEC-04（SQL / NoSQL / ORM 注入）**：所有数据库查询使用参数化查询或安全 ORM 绑定，严禁字符串拼接用户输入（含排序字段 `ORDER BY` 与动态列名白名单校验）（`CWE-89`）。
- **SEC-05（命令注入与模板注入）**：调用子进程/Shell 时使用参数数组而非 `shell=True` 字符串拼接；禁止将用户输入直接送入 `eval` / `Function` / 服务端模板渲染（`CWE-78` / `CWE-94`）。
- **SEC-06（XSS 与 HTML/富文本注入）**：前端不直接将不可信内容写入 `innerHTML` / `dangerouslySetInnerHTML` / `v-html`；如确需富文本，必须经严格白名单消毒；重定向 URL 校验同源或白名单（防开放重定向）（`CWE-79` / `CWE-601`）。
- **SEC-07（SSRF 与路径穿越）**：服务端发起外部 HTTP 请求时，校验目标 URL 协议并阻断内网/回环/云元数据 IP（如 `169.254.169.254`）；文件读写与上传路径校验规范化后严格限定在允许目录内（`CWE-918` / `CWE-22`）。

## 三、加密、密钥与敏感数据保护（OWASP A02 / A09）

- **SEC-08（零硬编码密钥与扫描通过）**：源码、测试夹具与配置文件中无真实 API Key、私钥、数据库密码或生产 Token；`agentteam secrets` 执行退出码为 `0`（或命中项已在 `.agent-team/baseline/secrets-allow.txt` 合法豁免）（`CWE-798`）。
- **SEC-09（日志与报错防泄露）**：日志、监控指标与对外 API 报错响应中不打印密码、Token、Session ID、完整身份证/银行卡号、内部堆栈或 SQL 语句（`CWE-532` / `CWE-209`）。
- **SEC-10（传输与存储加密）**：敏感数据采用标准现代算法（TLS 1.2+、AES-GCM 等），不使用弱哈希（MD5/SHA1 用于安全场景）或固定/可预测随机数（`CWE-327` / `CWE-330`）。

## 四、Web 防护、业务逻辑与反序列化（OWASP A04 / A05 / A08）

- **SEC-11（CSRF 与 CORS 配置）**：基于 Cookie 的状态变更接口具备 CSRF 防护与 `SameSite` / `HttpOnly` / `Secure` 属性；CORS 不将 `Access-Control-Allow-Origin: *` 与 `Credentials: true` 同时开启，不盲目反射任意 `Origin`（`CWE-352` / `CWE-942`）。
- **SEC-12（批量赋值与业务防刷）**：接口入参采用显式白名单 DTO，防止请求体注入 `isAdmin` / `balance` / `status` 等受保护字段（Mass Assignment）；支付、领券、积分等关键链路防并发重放与负数金额绕过（`CWE-915` / `CWE-840`）。
- **SEC-13（文件上传与反序列化安全）**：上传文件校验真实类型（MIME/魔数）、后缀白名单、大小上限并重命名存储；不反序列化不可信二进制/YAML 载荷（`CWE-434` / `CWE-502`）。

## 五、供应链、依赖与自动化扫描（OWASP A06）

- **SEC-14（依赖漏洞扫描）**：已执行 `team.toml` `[commands].deps_audit`（如非空），无新增高危/严重已知 CVE，或已评估不可利用/升级路径并记录。
- **SEC-15（SAST 静态扫描）**：已执行 `team.toml` `[commands].sast`（如非空），所有新增告警已逐条研判并附日志于 `evidence/security/`。
- **SEC-16（敏感路径专项复核）**：对照 `team.toml` `[paths].sensitive`，凡命中鉴权、迁移、支付、CI/CD（`.github/workflows/**` 防命令注入与权限过大）、基础设施的改动均已做专项威胁建模与复核。
