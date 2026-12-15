# BM-HS 学习画布

面向软件实验教学的学习平台，包含实验方向澄清、学习树规划、课程发布、Git commit 验收和教师评价。学生在本地 IDE 编码，将代码推送到实验对应的 Gitea 仓库后，由平台检查指定 commit。

## 技术组成与目录

| 组成 | 技术与位置 | 职责 |
| --- | --- | --- |
| 浏览器前端 | HTML、CSS、JavaScript；根目录 `index.html`、`styles.css`、`app.js`、`api-config.js` 和 `assets/` | 登录、实验库、画布、学生与教师工作台 |
| 主后端 | Java 17、Spring Boot 4.1.1；`backend/` | 认证、课程、实验、权限、数据库读写和 Git 验收编排 |
| 需求 Harness | Python、MCP；`harnesses/requirements/` | 澄清并确认实验方向 |
| 规划 Harness | Python、MCP；`harnesses/planner/` | 根据已确认方向、周期和难度生成学习树 |
| 业务数据库 | MySQL；`database/` | 保存用户、课程、实验、进度及验收记录 |
| 代码托管 | Gitea；`compose.yaml` | 保存学生已 push 的源码与 Git 历史 |
| 可选桌面端 | Electron；`desktop/` | Windows 学生端，不是浏览器前端的启动依赖 |
| 历史兼容组件 | `dsh-plugin/`、`workspace/` | 旧 DSH 和服务器工作区流程，按需回归验证 |

Java API 和两个 Python Harness 是独立服务，通过 MCP 通信。它们可以直接在本机运行，也可以分别在容器中运行。Gitea 容器使用 SQLite 保存自身元数据，与平台业务使用的 MySQL 是两个独立的数据存储。

## 仅预览前端

如果只想打开当前静态页面，在项目根目录执行：

```powershell
python -m http.server 8000 --bind 127.0.0.1
```

访问 <http://127.0.0.1:8000/?preview=1> 即可进入纯前端预览，在终端按 `Ctrl+C` 停止。前端无需 npm 安装或构建，也不需要启动 Java、MySQL、Harness 或 Docker；这里的静态服务器可以使用本机已有的 Python 3，后文的 Python 版本要求针对 Harness。

预览模式使用浏览器内的示例数据，底部导航可切换实验库、学生工作台、教师工作台、画布、知识案例、个人中心和登录页；创建向导可演示方向、周期、难度和示例方案。所有业务 API 请求均在本地处理，保存、正式创建实验、提交代码和获取 Git 凭据等操作会提示需要后端，不会修改真实数据。预览会话的浏览器存储与正式页面分开。

此入口仅在本机 `localhost`、`127.0.0.1`、`[::1]` 的 HTTP 页面或本地 `file:` 页面上启用，不适用于 Electron 桌面端或远程部署。教师页可直接访问 <http://127.0.0.1:8000/?preview=1&role=teacher#/teacher>。不带 `preview=1` 的正式入口仍通过后端认证，不会因连接失败自动切换到示例数据；本地登录页也提供“仅预览前端”链接。

## 运行方式选择

| 目标 | 所需环境 | 启动入口 |
| --- | --- | --- |
| 静态页面预览 | 可用的静态 HTTP 服务器 | 上述前端命令 |
| 本地直接运行核心业务 | Java 17、Maven 3.9+、Python 3.11+、可连接的 MySQL | 下文“本地运行 Harness 与后端” |
| 容器运行核心业务 | 可运行 Linux 容器的 Docker Engine / Docker Desktop、Compose、可连接的 MySQL | 下文 Docker Compose 命令 |
| 联调 Git 仓库与提交验收 | 核心业务服务、Gitea、相应密钥及地址配置 | 下文 Git 集成配置 |

Docker 镜像包含运行环境、依赖和程序：Python 镜像包含 `.py` 源码；Java 镜像先用 Maven 编译源码，最终仅包含 Java 运行环境和 `.jar`。选择容器方式时，主机无需另装项目所需的 Java、Maven 和 Harness Python 环境。数据库数据通过独立存储持久化，密码和令牌通过运行配置注入。

仓库不提供预编译的后端 JAR；应从当前源码构建。后端产物名为 `bm-hs-api-0.1.0.jar`，文件名中的版本号不能用于判断它是否包含最新代码。修改源码后需重新构建本地 JAR 或容器镜像。

### Docker Compose

当前 Compose 包含 Java API、两个 Harness 和 Gitea，**不包含前端静态服务器、MySQL、Embedding 或 Chroma 服务**。启动前应完成下文的数据库初始化或迁移，并准备业务数据库账号。Windows Docker Desktop 需要启用可用的 Linux 容器引擎；仅有 `docker` 命令并不代表引擎已运行。

在项目根目录的 PowerShell 中配置数据库连接。以下地址对应容器访问主机 MySQL；实际地址、账号和访问权限应与自己的数据库环境一致：

```powershell
$env:DB_URL = 'jdbc:mysql://host.docker.internal:3306/BM-sql?useUnicode=true&characterEncoding=utf8&serverTimezone=Asia/Shanghai'
$env:DB_USER = 'bm_app'
$dbSecret = Read-Host 'MySQL password' -AsSecureString
$env:DB_PASSWORD = [System.Net.NetworkCredential]::new('', $dbSecret).Password

docker info
docker compose config --quiet
docker compose up -d --build requirements-harness planner-harness bm-api
docker compose ps
```

API 默认绑定主机 `127.0.0.1:8080`；两个 Harness 只在 Compose 内部网络提供 `8101`、`8102` 端口。前端仍单独使用上文的静态服务器。排查和停止当前项目服务：

```powershell
docker compose logs --tail 100 bm-api requirements-harness planner-harness
docker compose stop
```

需要联调 Git 仓库时，在已配置数据库环境变量的同一终端中启动 Gitea：

```powershell
docker compose up -d gitea
```

Gitea 默认地址为 <http://127.0.0.1:3001/>，数据保存在 `gitea-data` 命名卷中。启动容器不会自动配置管理员令牌、Webhook 或 Git 凭据加密密钥；仍须完成后文的 Git 集成配置。`.env.example` 可作为本地配置参考，Compose 会读取项目根目录的 `.env`；不要覆盖已有配置或提交实际密钥。直接通过 Python、Maven 启动时，项目不会自动将 `.env` 导入进程环境。

### 默认端口与检查

| 服务 | 本地直接运行 | Compose 对主机暴露 |
| --- | --- | --- |
| 前端静态服务器 | `127.0.0.1:8000` | 未配置，需单独启动 |
| Java API | `127.0.0.1:8080` | `127.0.0.1:8080`，可用 `API_PORT` 调整 |
| 需求 Harness | `127.0.0.1:8101` | 不暴露 |
| 规划 Harness | `127.0.0.1:8102` | 不暴露 |
| MySQL | 按实际连接配置，通常为 `3306` | 未配置，使用已有实例 |
| Gitea | 按实际部署配置 | `127.0.0.1:3001`，可用 `GITEA_LOCAL_PORT` 调整 |

启动前确认端口归属，避免前端误连同一端口上的其他项目。Windows 可使用：

```powershell
Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue |
  Where-Object LocalPort -in 8000,8080,8101,8102,3306,3001 |
  Select-Object LocalAddress,LocalPort,OwningProcess
```

容器与本机运行环境相互独立；本机的 `python`、`java`、`mvn` 命令只有在选择直接运行方式时才决定相应服务使用的版本。具体前后端 API 地址规则见后文部署说明。

## 当前教学与编码基线

平台另提供引导式在线项目实验。教师可发布 Python 成绩分析七节点模板，学生在浏览器编辑指定文件、运行样例并提交快照，由独立 Worker 在 Docker 中验收。现有 Git 流程继续保留。在线实验部署、接口和验证边界见 [Online Lab 文档](docs/online-lab/05-部署与启动说明.md)及[功能验收报告](docs/online-lab/06-功能验收报告.md)。

学生在本地 VS Code 等 IDE 中从事编码，自行创建 Git commit 并手动 push 到 BM-HS 为该实验运行实例配置的私有 Gitea 仓库。push 后，学生在 BM-HS 选择一个或多个节点并登记 commit SHA，系统只分析该仓库中已提交的固定版本；AI 按节点标准给出“符合、部分符合、不符合、无法判断”的验收建议、代码证据和修改建议。学生可以并行或跳过节点，AI 结果不自动评分，也不阻止继续学习。教师查看已提交 commit、代码差异和每个节点的验收记录，并保留最终评价权。

Bug 经验按实验隔离：AI 只能起草案例；学生确认后提交，授权教师审核通过后才进入该实验的检索池。学生的本地未提交代码、DSH 对话和终端输出不会被自动收集。旧 DSH、在线编辑器、服务器工作区、终端和快照记录仅作为历史兼容数据，不作为新实验的编码入口。

此基线正在实施中。Gitea 服务、后端 API、迁移脚本和前端提交页面尚需完成整合验收；在迁移及隔离 Gitea 端到端验证完成前，不要把新流程视为已部署或可用于线上课程。生产数据库迁移与线上服务修改需要单独的部署流程。

项目保留实验方向澄清、动态规划树状学习节点、课程发布、学生进度和教师评价。创建前先讨论实验方向，再填写周期与难度，最后预览并确认实验树；确认前不会写入正式实验，确认后由后端一次性创建阶段、节点、任务与连线。

- 点阵画布与可拖动节点
- 节点显示序号、绿色状态点和学习介绍
- 点击节点后从右侧打开用时、完成度、文件位置和名称
- 节点是非阻塞的学习提示，可在任意顺序查看；进入节点后可开始或恢复 Git 提交验收
- 学生在本地 IDE 编码；BM-HS 提供仓库地址、节点多选、commit 登记及验收历史
- 首屏按当前登录用户从服务端加载个人实验；点击实验进入对应画布，画布可返回实验库
- 最近打开区域只记录本次页面访问中的个人实验，不伪称跨登录持久化
- 文件库右侧「＋」打开三段式 Agent 创建向导：方向对话、整数周期、五档节点难度
- 只有第一段围绕学习方向进行对话，后两段只提供周期输入和难度选择
- 需求 Harness 只读取本会话的方向对话，只做事实提取、追问和需求确认
- 规划 Harness 只接收带版本和哈希的 `ConfirmedIntent`、周期及难度，只生成实验树
- 两个 Harness 是独立 Python MCP Streamable HTTP 服务，使用不同进程、端口、提示词和唯一工具
- 确认后由 Spring Boot 校验并布局实验树，再通过 MySQL 事务创建阶段、节点、任务与连线
- 个人实验列表提供真实加载、空状态、错误重试；未实现持久化的分组与删除入口不展示
- 新 Git 验收流程只读取已 push 的 commit；旧编辑器和服务器工作区不属于新实验入口

## 前端角色与课程流程

当前浏览器页面已包含真实认证、课程和实验发布入口：

- 正式业务账号由教师或平台负责人员提供，并通过 BCrypt 密码哈希认证；本地前端预览的示例身份不是真实账号，不能用于访问后端
- 服务端通过 HttpOnly 会话 Cookie 识别当前用户，前端不保存密码、Token 或角色选择
- 教师可创建课程并获得邀请码；学生可使用邀请码加入课程
- 教师选择自己的实验草稿发布到课程后，课程成员才能访问该实验
- 学生创建的个人实验不自动进入教师课程
- `GET /api/experiments/mine` 只返回当前登录用户创建且未归档的实验；学生可运行自己的私有草稿，教师在课程管理中发布自己的实验
- 当前课程、成员和发布数据来自 MySQL；后端不可用时页面必须显示明确错误，不回退到假数据

页面验收路径包括“登录 → 个人实验库 → 创建/刷新恢复 → 学生运行个人草稿”，以及“教师创建课程并发布 → 学生加入课程并运行课程实验”；每一步都必须经过后端权限校验。

## 创建链路

```text
浏览器 → Spring Boot API → 需求 Harness（澄清/确认）
                       └→ 规划 Harness（只读 ConfirmedIntent，生成树）
                                      ↓
                           Java 校验、布局、MySQL 事务落库
```

### 实验目标树 0.2

[harnesses/planner/skills/node-planning.md](harnesses/planner/skills/node-planning.md) 负责把已确认的需求拆成可验收成果。根节点代表交付物，分支按功能组织，知识点落实到文件和具体修改入口。小练习允许单节点，项目允许独立分支与跨分支依赖。每个节点至少一项任务，按成果确定数量。开发者可用 [两个对照场景](harnesses/planner/skills/evals/evals.json) 做回归检查。

- `parent_key` 决定画布层级，`prerequisite_keys` 记录验收前置成果。节点可自由进入。规划服务依照依赖顺序与阶段计算推荐步骤，在第一项任务的 `validation_config` 写入 `order`、`workspace=shared` 与 `guide`（模板、相对路径、修改入口、知识点、阶段）。模板是共享项目的编辑指引，不执行命令或写入学生文件。
- 预览按建议顺序说明开发路线，画布保持树形布局。Java 先保存全部节点，再写入前置成果指向验收节点的连线。使用现有 `generation_config.treeVersion` 和 `node_dependencies`，无需新增表。旧版 0.1 保持原依赖语义。上线时先更新后端再更新规划服务，已生成的草稿保留原版本。
- Git 静态验收会检查同一次实验运行中最近已完成且符合当前准则的前置结果。同批提交可同时验收多个节点，本批结果优先。前置不满足时，上级节点不能判为符合。在线项目使用独立的模板、快照和判题队列。
- `HARNESS_PROVIDER=deterministic` 使用本地规则和已确认的标准。模型模式会加载 Skill；校验失败后先修复一次，再回退到本地规则。无明确拆分边界时会提示补充标准，不能保证复现模型的细粒度分解。

## MySQL 数据库

`database/schema.sql` 提供面向服务器部署的数据模型，数据库名称固定为 `BM-sql`。新 Git 流程只在数据库保存仓库映射、commit 元数据、节点关联和不可变验收报告；已 push 的源码由私有 Gitea 保存。旧服务器工作区、终端和快照表仍为历史兼容结构，不代表新流程会启动服务器工作区。

运行环境必须是 MySQL 8.0.16 或更高版本，因为更早的 MySQL 8.0 版本不会强制执行 `CHECK` 约束。请使用有权创建数据库和表的账号；命令中的 `--password` 会让 MySQL 客户端安全地交互式询问密码，不要把密码写进命令、脚本或仓库文件。

在项目根目录下使用 PowerShell 执行：

```powershell
mysql --user=root --password --execute="SOURCE database/schema.sql"
```

新数据库脚本使用 `CREATE DATABASE IF NOT EXISTS` 和 `CREATE TABLE IF NOT EXISTS`，可以对兼容结构安全重跑，不会主动删除数据库、表或现有数据。如果数据库已有旧结构，先执行增量迁移：

```powershell
mysql --user=root --password --execute="SOURCE database/migrations/20260911_add_experiment_creation.sql"
```

当前版本在已有创建流程结构上还需要按顺序执行以下增量迁移；每条命令都应在目标数据库管理员确认后执行，不能把密码写入命令行：

```text
database/migrations/20260918_add_auth.sql
database/migrations/20260918_add_courses.sql
database/migrations/20260918_add_bug_cases.sql
database/migrations/20260918_add_code_patches.sql
database/migrations/20260918_add_teacher_reviews.sql
database/migrations/20260918_add_diagnosis_tasks.sql
database/migrations/20261001_add_node_linked_workspace_snapshots.sql
database/migrations/20261001_backfill_task_progress.sql
database/migrations/20261001_fix_rejected_patch_timestamp_constraint.sql
database/migrations/20261001_add_workspace_starting_state.sql
database/migrations/20261003_add_terminal_command_idempotency.sql
database/migrations/20261005_add_terminal_session_idempotency.sql
database/migrations/20261019_add_desktop_local_workspace_binding.sql
database/migrations/20261021_add_dsh_plugin_baseline.sql
database/migrations/20261022_add_git_commit_acceptance.sql
database/migrations/20261022_add_git_global_settings.sql
database/migrations/20261023_teacher_role_personal_center_course_git.sql
database/migrations/20261027_node_acceptance_criteria.sql
database/migrations/20261027_rag_index_retry.sql
database/migrations/20261215_online_project_lab.sql
database/migrations/20261216_online_node_recheck.sql
```

迁移完成后先执行 `database/verify.sql`，确认认证、课程、Bug、补丁、诊断任务、教师评价和 Git 验收结构均为 `OK`，并确认 `task_progress_status` 为 `OK`、`inconsistent_task_progress_rows` 为 `0`，课程关键 CHECK 定义和 `ENFORCED` 状态匹配，再启动后端和前端。验证脚本会显式限定 `BM-sql`，缺少必要进度表时报告 `SKIPPED_MISSING_SCHEMA_OR_TABLE`；没有完成迁移时，不得进行正向页面验收。当前新增迁移只在隔离/本地测试库验证后使用；未经审批不得对生产库执行。

创建完成后执行只读验证：

```powershell
mysql --user=root --password --execute="SOURCE database/verify.sql"
```

验证结果中，数据库字符集、认证与创建流程所需表、关键字段和外键应显示 `OK`；`non_utf8mb4_table` 与 `unexpected_source_content_column` 两个结果集应为空。

如果 MySQL 运行在服务器 Docker 容器中，应把脚本通过标准输入传给容器内客户端，并从容器现有的安全配置中取得管理员凭据。不要为了运行脚本把管理员密码写进命令行，也不要重复安装一个会与现有 `3306` 端口冲突的 MySQL。部署完成后应重新执行验证，并用新的、不含密码的结果替换旧版部署记录。

节点依赖是否形成多节点环、用户是否有权启动某个实验，以及实验和运行状态能否跳转，必须由后端服务在事务中验证；仅靠静态外键和 `CHECK` 约束无法完整表达这些规则。

## 本地运行 Harness 与后端

在线实验前端与判题验证可使用下列命令。真实 Docker 和浏览器联调需要单独准备环境，详见[验收报告](docs/online-lab/06-功能验收报告.md)。

~~~powershell
npm --prefix online-web ci
npm --prefix online-web run build
npm --prefix online-web run test
npm --prefix online-web run test:e2e
.\.venv\Scripts\python.exe -m pytest judge/tests
~~~

以下为直接运行方式，不需要启动 Docker；Git 功能可连接另行部署的 Gitea。要求 Java 17、Maven 3.9+ 和 Python 3.11+，建议选择 Python 3.12 与 Harness 镜像保持一致。先检查命令实际指向的环境：

```powershell
java -version
mvn -version
py -0p
```

安装对应版本后创建项目虚拟环境。以下示例使用已安装并可由 `py` 找到的 Python 3.12；不要用默认 Python 3.10 代替 Harness 环境：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r harnesses\requirements\requirements.txt -r harnesses\planner\requirements.txt
```

如果镜像源找不到项目指定的依赖版本，可检查镜像同步情况，并使用官方源重新安装：

```powershell
.\.venv\Scripts\python.exe -m pip install --index-url https://pypi.org/simple -r harnesses\requirements\requirements.txt -r harnesses\planner\requirements.txt
```

完成数据库初始化及验证后，在三个终端分别从项目根目录启动服务。终端一启动需求 Harness：

```powershell
.\.venv\Scripts\python.exe -m harnesses.requirements.service
```

终端二启动规划 Harness：

```powershell
.\.venv\Scripts\python.exe -m harnesses.planner.service
```

终端三启动 Java API。本机直接运行默认连接 `127.0.0.1` 上的 MySQL，区别于容器使用的 `host.docker.internal`：

```powershell
$env:DB_URL = 'jdbc:mysql://127.0.0.1:3306/BM-sql?useUnicode=true&characterEncoding=utf8&serverTimezone=Asia/Shanghai'
$env:DB_USER = 'bm_app'
$dbSecret = Read-Host 'MySQL password' -AsSecureString
$env:DB_PASSWORD = [System.Net.NetworkCredential]::new('', $dbSecret).Password
mvn -f backend/pom.xml spring-boot:run
```

也可以构建并运行当前源码的 JAR，在已配置数据库环境变量且两个 Harness 正常运行的终端中执行：

```powershell
mvn -f backend/pom.xml -DskipTests package
java -jar backend/target/bm-hs-api-0.1.0.jar
```

`-DskipTests` 仅用于构建产物，不表示测试已经通过。两个 Harness 的健康检查地址分别为 `http://127.0.0.1:8101/health` 和 `http://127.0.0.1:8102/health`，Java API 为 `http://127.0.0.1:8080/actuator/health`。数据库连接成功也不会自动创建可登录账号，需由平台负责人员另行提供账号。

后端启动前必须通过环境变量提供数据库密码，不能把密码写入命令、日志或仓库。旧工作区 API 如需回归测试才配置 `WORKSPACE_ROOT`、`WORKSPACE_RUNTIME_IMAGE` 等参数；它们不是新 Git 提交流程的依赖。

Git 验收还需配置 Gitea 管理员令牌、对外 Gitea 地址、Webhook 接收地址、至少 32 字节随机 Webhook 密钥，以及 Base64 编码的 32 字节 `GIT_CREDENTIAL_ENCRYPTION_KEY`。密钥通过受保护的服务器环境配置注入，不能提交到仓库。`GITEA_API_BASE_URL` 是 BM-HS 后端访问 Gitea API 的地址（不带 `/api/v1` 后缀）；服务器上的反向代理将 `/gitea/` 转发到只监听本机的 Gitea 端口，并将 `GITEA_PUBLIC_URL` 与 `GITEA_PUBLIC_BASE_URL` 配置为 `http://<服务器地址>/gitea/`。Webhook 地址配置为 `http://<服务器地址>/bm-agent/api/integrations/gitea/webhook`。本项目个人演示阶段允许使用 HTTP，但 HTTP 不加密网络传输，学生 Git 凭据可能被同一网络上的观察者截获；只用于受控演示，不要用于真实课程或开放网络。未配置完整时，创建仓库会返回明确的不可用错误，不会伪造克隆地址。

学生 Git 接口：`POST /api/student/experiments/{experimentId}/runs` 创建或复用 Git 运行实例；`GET /api/student/runs/{runId}/repository` 读取仓库；`POST /api/student/runs/{runId}/repository-credentials` 在认证后获取个人 Git 凭据；学生本地 push 后，调用 `POST /api/student/runs/{runId}/submissions` 提交完整 commit SHA 和 `nodeIds`；`GET /api/student/runs/{runId}/submissions` 查看异步检查历史，`GET /api/student/submissions/{submissionId}` 查看报告。Gitea 的签名 push webhook 接收入口为 `POST /api/integrations/gitea/webhook`。教师读取列表及差异分别使用 `GET /api/teacher/runs/{runId}/submissions` 和 `GET /api/teacher/submissions/{submissionId}`。提交只检查学生已 push 的 SHA；webhook 本身不接受学生身份或自行创建验收任务。

Git 静态验收由独立的 `GitCodeAcceptanceHarness` 组件负责提示、结构校验和代码证据校验；它只接收固定 commit 的脱敏文件、节点标准和当前实验已审核 Bug 记忆。首次登记时该 SHA 关联的节点集合固定；相同 SHA、相同节点集合的重复登记幂等返回，不能用同一 SHA 补选或替换节点；需要检查其他节点时应创建新的 Git commit 后登记。应用重启会恢复超时未完成任务；暂时失败的提交可用原 SHA/节点选择重新发起。教师差异对小型文件计算准确行级变更；大文件或超出展示上限时明确标注快照/截断，避免显示虚假的变更统计。

随后启动前端并访问 `http://127.0.0.1:8000/`：

```powershell
python -m http.server 8000 --bind 127.0.0.1
```

默认 `HARNESS_PROVIDER=deterministic`，无需模型密钥，适合联调。Harness 使用 `AI_BASE_URL`、`AI_API_KEY` 和两个 Harness 模型名；普通代码指导使用 `DEEPSEEK_BASE_URL`、`DEEPSEEK_API_KEY`、`DEEPSEEK_MODEL`。这些变量只通过环境变量提供，且不要提交 `.env`。

Compose 只把 Java API 绑定到 `127.0.0.1`，两个 Harness 只在内部网络暴露。MySQL 使用既有实例。前端在本地 `127.0.0.1:8000` 或 `localhost:8000` 联调时连接本机 `:8080/api`；远程根路径部署默认访问同源 `/api`，挂载在 `/bm-agent/` 子路径下时使用同源 `/bm-agent/api`。可通过页面加载 `app.js` 之前设置 `window.BM_API_BASE_URL` 覆盖 API 基址，HTTPS 页面不允许覆盖到明文 HTTP 地址。

远程浏览器不能访问服务器的 `127.0.0.1:8080`。生产页面使用同源 `/api`，因此必须在**现有 HTTPS Nginx 虚拟主机中增量加入**代理规则；不要用下例替换当前站点配置，也不要将 8080 暴露到公网：

```nginx
location ^~ /api/ {
    proxy_pass http://127.0.0.1:8080;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_read_timeout 150s;
}
```

`proxy_pass` 不带 URI 后缀，确保 `/api/...` 路径原样送到 Spring API。使用 HTTPS 时，后端环境需设置 `AUTH_SECURE_COOKIE=true`、`AUTH_COOKIE_SAME_SITE=Lax`，并将 `ALLOWED_ORIGIN` 配置为精确的站点 origin（例如 `https://教学系统域名`）。跨源 API 覆盖还要求后端允许精确前端 origin；`SameSite=Lax` Cookie 不应被设计为跨站认证方案。Nginx 规则、TLS 和生产环境变量都必须先检查现有服务器配置、取得维护授权后再应用。

若站点部署在 `/bm-agent/` 子路径，页面默认请求 `/bm-agent/api/...`，Nginx 需要将外部挂载前缀映射到后端原有 `/api/...`，并单独提供静态入口。下面仅为路由示例，不能替换现有站点配置；发布包必须在静态别名目录内包含 `index.html`、`app.js`、`api-config.js`、`frontend-preview.js`、`styles.css` 和 `assets/` 目录，保持相对路径以正确显示学习助手图像：

```nginx
location = /bm-agent {
    return 301 /bm-agent/;
}
location ^~ /bm-agent/api/ {
    proxy_pass http://127.0.0.1:8080/api/;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
}
location ^~ /bm-agent/ {
    alias /opt/bm-agent/current/public/;
    index index.html;
}
```

`/bm-agent/api/` 的 `proxy_pass` URI 后缀会将该外部前缀替换成后端 `/api/`；该映射与根路径部署示例不同，二者应按站点挂载方式择一配置。

上述配置为部署示例，公网部署状态仍待真实环境验收。生产验收需通过真实 HTTPS 页面登录，确认登录响应的会话 Cookie 同时具有 `Secure`、`HttpOnly`、`SameSite=Lax`，随后 `/api/me` 成功恢复会话；浏览器网络请求目标应为当前站点的 `/api/...`，不得请求访问者设备的 loopback 地址。项目中实现了 Cookie 会话认证，但若尚未配置并验收 TLS 与反向代理，不应宣称公网部署已完成。

## API 与验证

创建流程依次调用 `/api/experiment-creation` 下的 `POST /sessions`、方向消息、方向确认、配置、计划生成和最终物化接口。最终物化请求必须提供 `Idempotency-Key`。这些业务接口要求先调用 `/api/auth/login` 建立 HttpOnly `BM_SESSION` Cookie；服务端从会话解析用户身份，不再接受 `X-User-Id` 或固定演示用户。退出调用 `/api/auth/logout`，当前用户可通过 `/api/me` 查询；`/api/auth/me` 保留为兼容接口。

个人实验库通过 `GET /api/experiments/mine` 按 `creator_id` 返回当前用户未归档实验，按更新时间倒序；它不把仅通过课程发布获得访问权的实验复制进个人列表。学生创建 Git 运行实例时，其他学生仍需满足已发布课程及有效成员权限。个人实验分组、归档和删除暂未提供服务端持久化能力，因此界面不显示会造成已保存错觉的管理入口。

当前 Git 运行实例使用 `POST /api/student/runs/{runId}/bugs` 保存学生确认的 Bug 案例；旧 `POST /api/runs/{runId}/bugs` 写入入口已禁用。教师使用 `GET /api/bugs?courseId={id}` 和 `POST /api/bugs/{id}/approve` 审核。审核通过后，后端通过 Embedding 服务将案例写入 Chroma；案例按实验隔离，并结合当前节点、技术栈和审核状态筛选，再由 MySQL 校验权限及归属。Embedding 或 Chroma 不可用时，相关功能会明确报告 RAG 不可用，不把示例案例作为真实检索结果。

以下仍描述原服务器工作区的 guidance、补丁、深度诊断以及历史教师过程接口，保留用于旧运行记录兼容和回归，不属于新实验的编码/验收链路。新实验由本地 IDE、Gitea push 和固定 commit 的 AI 节点验收组成。

学生工作区就绪后可调用 `POST /api/runs/{runId}/guidance` 请求普通代码指导。后端按运行实例权限读取实验、当前节点、索引文件和最近对话，再调用 DeepSeek OpenAI-compatible `/chat/completions`；上下文采用结构化 JSON，数据内容按不可信输入处理，并受 `GUIDANCE_MAX_CONTEXT_CHARS` 总字符预算限制（不等同于模型 Token 数），超限时优先保留学生问题并缩减代码/历史/RAG 内容。未配置模型时返回明确错误，不生成演示答案。RAG 是否可用由 Embedding 和 Chroma 的运行状态决定，未配置时返回 `ragAvailable=false`。

学生先通过 `GET /api/runs/{runId}/patches/{patchId}` 读取自己运行实例中的补丁详情，前端同时读取当前文件并展示“当前内容/建议内容”差异及哈希状态；只有点击确认后才调用 `POST /api/runs/{runId}/patches/{patchId}/apply`。服务端再次校验学生身份、补丁状态、文件路径和每个文件的当前哈希，再创建应用前快照；哈希不一致时拒绝应用，学生不能通过前端绕过确认直接修改补丁。

深度诊断使用 `POST /api/runs/{runId}/deep-diagnosis` 创建异步任务，使用 `GET /api/diagnoses/{diagnosisId}` 轮询 `queued/running/completed/failed/cancelled` 状态。任务只扫描受支持的源码、配置和测试文件，排除常见敏感文件名并对常见凭据格式脱敏；上下文采用 JSON 数据边界，限制总字符数、单文件大小、文件数、并发线程和排队数量。被截断或脱敏的文件可用于问题定位，但不能作为补丁目标。模型必须返回结构化 JSON，服务端校验引用路径、完整文件资格、当前 SHA-256 和补丁大小后才保存补丁；前端只展示补丁差异入口，学生确认后才调用补丁应用接口。通用凭据模式扫描不保证识别自定义密钥，学生仍应避免把真实凭据放入工作区。

教师可以通过 `/api/teacher/courses/{id}/dashboard` 查看课程成员和实验运行进度，通过 `/api/teacher/runs/{id}/timeline`、`/summary` 查看过程记录和统计，并通过 `/reviews` 保存最终评价。统计摘要只返回真实数据库聚合结果，AI 摘要未生成时标记 `aiSummaryAvailable=false`，不伪造结论。

教师工作台已经接入上述看板接口：课程选择会恢复最近查看的课程，学生表支持空数据和未开始状态，已开始的运行实例可展开时间线、节点/命令/对话/Bug 统计，并提交 0–100 分及文字评价。教师查看运行摘要时，后端仅将统计和事件元数据交给 DeepSeek 生成辅助摘要；模型不可用时返回 `aiSummaryAvailable=false`，页面明确显示真实统计，不把 AI 摘要当作教师评价。

教师工作台的“Bug 案例审核”区域按当前课程加载学生提交的案例；教师可以填写审核意见并选择“通过并入库”或“拒绝”。通过后案例只进入所属实验的记忆池，不会被其他实验检索。后端建立 Chroma 向量索引，按实验、节点和技术栈筛选，并由 MySQL 再校验审核状态和实验归属；超过 `RAG_MAX_DISTANCE` 的弱相关候选不会提供给验收 Harness。索引失败会按退避间隔自动重试，最多六次；老师可手动重新审核失败案例触发重试。已被拒绝的案例会从 Chroma 删除；删除失败时后台有限重试，MySQL 仍立即阻止其进入检索结果，教师也可手动重试清理。页面展示审核状态和 RAG 索引状态。课程切换时会阻止旧请求覆盖当前课程，后端仍负责最终的课程权限校验。

`RAG_MAX_DISTANCE` 默认值为 `1.0`，适用于当前 Chroma 默认平方 L2 距离；若现有集合使用其他距离度量，应先用代表性 Bug 案例校准阈值，再调整服务器环境变量。`RAG_INDEX_RETRY_INTERVAL` 控制后台扫描间隔，默认五分钟。

学生端会在当前浏览会话保存最近打开的实验编号；刷新后先通过 `/api/me` 恢复身份，再从后端重新读取该实验，避免恢复到过期的静态演示数据。退出登录会清除该会话状态。

```powershell
mvn -f backend/pom.xml test
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m harnesses.mcp_smoke
node --test tests/api-config.test.js
node --test tests/acceptance-criteria-ui.test.js tests/teacher-evidence-ui.test.js tests/tree-node-numbering.test.js
node --test tests/frontend-preview.test.js
node --check app.js
docker compose config --quiet
```

`docker compose config --quiet` 需要先提供 `DB_PASSWORD`，但不会启动容器；`harnesses.mcp_smoke` 需要两个 Harness 已运行。执行前按自己的运行方式准备依赖，不能将未执行的检查记为通过。

### 当前验证状态（2026-12-09）

本次前端预览功能的 `app.js` 和 `frontend-preview.js` 语法检查通过；预览专项、API 配置、验收准则和树状编号四个测试文件共 27 项，全部通过。浏览器中已检查实验库、学生页、教师页、画布、知识案例和创建向导，并确认正式创建操作会显示只读提示。

此前四个原有 Node 测试文件的回归记录为 40 项中 34 项通过、6 项失败。失败集中在 `teacher-evidence-ui.test.js` 的教师运行摘要、时间线及重试相关用例；本次未重新运行或修复该文件，不能声明教师工作台已完成回归验收。

完整 Java 构建、Python 依赖安装和本地后端启动尚未完成验证，数据库与 Gitea 端到端链路也未完成验收。静态页面能够访问只说明静态服务器正常，不表示登录、实验创建、Git 验收或 RAG 已可用。

## 前端课程发布验收

启动静态服务器和后端后访问 `http://127.0.0.1:8000/`。使用教师账号创建课程、设置课程 Git 仓库地址并发布实验，再使用学生账号通过邀请码加入课程。学生和教师均可在个人中心维护显示名称及 Git 提交署名；全站 Gitea 服务密钥不向浏览器开放。刷新页面后，课程、成员和发布结果应仍来自服务端；未登录用户、其他课程教师和非成员学生不得访问受保护数据。
