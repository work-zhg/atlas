.PHONY: images up down sync hooks config config-check lint types api-types api-types-check coverage secrets arch conventions errors itest-cases itest-check i18n c4 migrations-check alerts-check test migrate serve check smoke regress skill-migrate skill-serve \
        memory-migrate memory-serve mcpgw-migrate mcpgw-serve modelgw-migrate modelgw-serve modelgw-gateway memory-scopes \
        ops-migrate ops-serve ops-web-dev ops-ui-dev \
        uc-migrate uc-serve uc-bootstrap uc-web-install uc-web-dev uc-dev \
        tf-migrate tf-serve tf-web-install tf-web-dev tf-dev \
        web-install web-dev web-build web-check dev

# ---------- 后端 ----------
up:      ; docker compose up -d
down:    ; docker compose down
sync:    ; uv sync --all-packages
lint:    ; uv run ruff check . && uv run ruff format --check .
# 提交前自动查格式和密钥（几秒）。只改这个仓库的 git 设置，要的人自己跑一次
hooks:   ; git config core.hooksPath scripts/hooks
types:   ; uv run mypy
# 前端用的接口类型（packages/api-types）由后端生成，要先 make web-install。改了接口跑 api-types，和代码一起提交；
# api-types-check 查生成的过期没有、有没有接口没写明返回什么
api-types:       ; uv run python scripts/api_types.py write
api-types-check: ; uv run python scripts/api_types.py check
# 测试覆盖率：不许比 scripts/ratchet.json 里记的低（要先 make test COV=--cov，它自己也会比一遍）
coverage: ; uv run python scripts/ratchet.py check
# 密钥扫描，查全部历史（brew install gitleaks）；误报的处理见 .gitleaksignore 开头
secrets: ; gitleaks git --redact --no-banner --verbose .
arch:    ; uv run lint-imports
# 项目约定：循环里不逐个调接口 / 操作库，前端列表用共享组件（规则见脚本开头）
conventions: ; uv run python scripts/check_conventions.py
# 错误码：抛的、各服务 CATALOG 里登记的、前端判断的，三边一致
errors:  ; uv run python scripts/check_errors.py
# 界面文字：代码里的 key 和中英文词条对得上，变量、标签、用词一致（要先 make web-install）。看改了中文没改英文的：make i18n SINCE=origin/main
i18n:    ; uv run python scripts/i18n.py $(if $(SINCE),--since $(SINCE))
itest-cases: ; uv run python scripts/itest_cases.py write
itest-check: ; uv run python scripts/itest_cases.py check
# C4 图里画的表和代码里的模型一致
c4: ; uv run python scripts/check_c4.py
# 每个服务从空库迁移到最新，建出来的表和模型比（要先 make up；建临时库，跑完删掉）
migrations-check: ; ADMIN_DATABASE_URL=postgresql+asyncpg://atlas:atlas@localhost:5433/postgres uv run python scripts/check_migrations.py
# 基础告警该响的响、监控看板的 PromQL 算得对、消息模板渲染得出来（要 Docker）
alerts-check: ; scripts/check_alerts.sh
# 配置文件：config 按代码重新生成模板；config-check 查模板有没有过期、部署用的配置写对没有
config:      ; uv run python scripts/config_files.py write
config-check: ; uv run python scripts/config_files.py check
# 一个目录一个进程、几个同时跑（各服务的 conftest / 同名测试文件在一个进程里会互相顶掉）。都是单元测试，不用起数据库、Redis。
# 只跑受改动影响的：make test SINCE=origin/main
test:    ; uv run python scripts/run_tests.py $(COV) $(if $(SINCE),--since $(SINCE))
# 应用配置库（atlas_appconfig）的表跟在 Atlas 自己的迁移后面，版本表单独一张
migrate: ; uv run python -m atlas_agent migrate
serve:   ; uv run watchfiles "python -m atlas_agent serve" agent-platform/services/agent/src agent-platform/libs infra-platform/libs
# 技能应用（技能包的上传、审查、发布）。库是同一 PG 上的 atlas_skill（make up 会建）。
#   用户中心里是独立应用「技能」：操作码、角色由运营人员在运营中心录入应用目录（见各服务 README「用户中心登记」）
skill-migrate: ; uv run python -m atlas_skill migrate
# 本机单人开发：允许审自己传的技能（系统参数 review.allow_self，只写还没设过的）
skill-serve:   ; echo '{"review.allow_self": true}' | uv run python -m atlas_skill params seed - && uv run python -m atlas_skill serve
# 记忆服务（doc/memory-design.html §3）。库是同一 PG 上的 atlas_memory（make up 会建）。
#   首次：make memory-migrate && make memory-scopes；atlas-server 的系统参数 memory.base_url 设成 http://127.0.0.1:8060
#   ★ 「用户」作用域打开了数据权限开关：数据编码 MemoryUser 由运营人员在运营中心录入应用目录（见各服务 README「用户中心登记」）
memory-migrate: ; uv run python -m atlas_memory migrate
memory-serve:   ; uv run python -m atlas_memory serve
memory-scopes:  ; uv run python -m atlas_memory scope add user --key uid --description 用户 --check-permission --if-missing
# MCP 网关（doc/mcp-design.html 第二版）。库是同一 PG 上的 atlas_mcpgateway（make up 会建）。
#   首次：make mcpgw-migrate；应用目录由运营人员在运营中心录入应用目录（见各服务 README「用户中心登记」）
#   atlas-server 的系统参数 mcp.gateway_url 设成 http://127.0.0.1:8070（Atlas 只经网关调 MCP）
mcpgw-migrate: ; uv run python -m atlas_mcpgateway migrate
mcpgw-serve:   ; uv run python -m atlas_mcpgateway serve
# 模型平台（agent-platform/doc/design/model-gateway-design.html）。库是同一 PG 上的 atlas_modelgateway
#   （make up 会建）。管理平台（:8090）登记账号、模型与线路、Key；模型网关（:8091）按 Key 选线路直连供应商。
#   首次：make modelgw-migrate；应用目录由运营人员在运营中心录入应用目录（见各服务 README「用户中心登记」）；
#   在模型管理端登记账号、模型与线路，给客户端 Key 分配模型。
#   atlas-server 的 MODEL_PLATFORM_URL、MODEL_GATEWAY_URL 默认就指向这两个端口
modelgw-migrate: ; uv run python -m atlas_modelgateway migrate
modelgw-serve:   ; uv run python -m atlas_modelgateway serve
modelgw-gateway: ; uv run python -m atlas_modelgateway gateway
# 运营中心（c4-model/opscenter/）。库是同一 PG 上的 atlas_opscenter（make up 会建）。
#   首次：make ops-migrate；运营人员在用户中心建（python -m atlas_usercenter bootstrap-system）；前端 make ops-web-dev（:3300）
ops-migrate:   ; uv run python -m atlas_opscenter migrate
ops-serve:     ; uv run python -m atlas_opscenter serve
ops-web-dev:   ; pnpm --filter atlas-opscenter-web dev
# 某个系统自己的运营页面：make ops-ui-dev SYS=skill（端口见它的 package.json，接口也走 :8100）
ops-ui-dev:    ; pnpm --filter atlas-$(SYS)-ops-web dev
# 用户中心（设计见 c4-model/usercenter/）。库是同一 PG 上的 atlas_usercenter（make up 会建）。
#   首次：make uc-migrate && make uc-bootstrap ACCOUNT=admin NAME=管理员 EMAIL=admin@example.com COMPANY=星海科技
uc-migrate:   ; uv run python -m atlas_usercenter migrate
uc-serve:     ; uv run watchfiles "python -m atlas_usercenter serve" usercenter/services/usercenter/src
uc-bootstrap: ; uv run python -m atlas_usercenter bootstrap --company "$(COMPANY)" --account "$(ACCOUNT)" --name "$(NAME)" --email "$(EMAIL)"
uc-web-install: ; pnpm install
uc-web-dev:     ; cd usercenter/web && pnpm dev
uc-dev:
	@echo "用户中心后端 → http://127.0.0.1:8030   前端 → http://127.0.0.1:3100"
	@$(MAKE) -j2 uc-serve uc-web-dev
# AI TeamFlow（设计见 c4-model/teamflow/）。库是同一 PG 上的 atlas_teamflow（make up 会建）。
#   首次：make tf-migrate；应用目录由运营人员在运营中心录入应用目录（见各服务 README「用户中心登记」）
tf-migrate:     ; uv run python -m atlas_teamflow migrate
tf-serve:       ; uv run watchfiles "python -m atlas_teamflow serve" teamflow/services/teamflow/src
tf-web-install: ; pnpm install   # 前端 workspace（根 pnpm-workspace.yaml），与 Atlas 前端共用依赖
tf-web-dev:     ; cd teamflow/web && pnpm dev
tf-dev:
	@echo "TeamFlow 后端 → http://127.0.0.1:8040   前端 → http://127.0.0.1:3200"
	@$(MAKE) -j2 tf-serve tf-web-dev
# 发布：在本机把 main 上最新的提交全部查一遍，过了才让 GitHub 构建镜像（只查不构建：scripts/release_images.py --check）
images: ; uv run python scripts/release_images.py
check: lint arch conventions errors i18n itest-check c4 config-check types api-types-check test
# 部署并滚动重启后的冒烟（Agent 评测 L0，只看硬门槛；会真实调用模型）
smoke: ; deploy/local/smoke.sh
# L1 回归：跑一轮 agent-baseline 并与基线（var/bench/baselines/agent-l1）配对比较
regress: ; deploy/local/regress.sh

# ---------- 前端 ----------
web-install: ; pnpm install   # 前端 workspace（根 pnpm-workspace.yaml）
web-dev:     ; cd agent-platform/web && pnpm dev
web-build:   ; cd agent-platform/web && pnpm build
web-check:   ; cd agent-platform/web && pnpm typecheck

# 对真实后端验证 SSE 帧解析、事件归约与断线续传（需要 make serve 在跑，会真实计费）。
# tsc 只能保证字段名拼对，保证不了"后端真的这么发"—— 改 events/sse/run-reducer 后必跑。
web-verify:  ; cd agent-platform/web && pnpm verify:stream

# 前后端一起起。后端 :8000，前端 :3000（浏览器直连后端，靠 CORS，不走代理）
dev:
	@echo "后端 → http://127.0.0.1:8000   前端 → http://127.0.0.1:3000"
	@$(MAKE) -j2 serve web-dev

# 会话 Pod 的镜像（bridge + ACP adapter）。
#
# ★ 用 buildctl 而不是 docker build：这套环境里没有 docker 守护进程，
#   而 BuildKit 的独立二进制自带 runc，装了就能用。导出 OCI 归档之后
#   直接进 k3s 的 containerd —— 镜像是本地构建的，registry 上没有，
#   所以 Pod 那边必须靠 import 而不是 pull。
BRIDGE_IMAGE ?= atlas-cli-bridge:0.4.0
bridge-image:
	./scripts/build_bridge_image.sh $(BRIDGE_IMAGE)
