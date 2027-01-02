# Atlas

Atlas is a self-hosted agent platform for companies. You configure an agent in the console (model, prompt, tools, skills, knowledge bases, sub-agents) and then work with it in a chat. Everything the agent does in a turn, including what the model says, which tools it calls, which sub-agents it starts and which files it writes, reaches the browser as one ordered event stream. Refresh the page or lose the connection, and the stream picks up where it left off.

Agents run in one of two ways:

- **Native agents** run inside the Agent service on our own agent loop (`atlas_engine`). Their shell commands execute in an isolated sandbox.
- **CLI agents** are external coding CLIs such as Claude Code. Each chat gets its own Pod, where a bridge process connects the CLI to the platform.

The repository also contains the products that surround the agent platform: sign-in and permissions, team workflows, a Git-backed wiki, code repositories, messaging, reports, a data platform, key management, monitoring and an operations center. Data is isolated by organization (tenant) in every product, and the web interface is available in English and Chinese.

![Atlas demo: questions, approvals, memory, knowledge base, MCP, delegation, local agent, browser takeover](.github/assets/atlas-demo.gif)

The clip shows eight scenes in 29 seconds: the agent asking a question, a manual approval, memory, knowledge base Q&A, an MCP call, delegation to Claude Code, an agent on a local computer, and a person taking over the browser to sign in. The full video is six minutes long:

https://github.com/user-attachments/assets/5eb70f21-fed7-4550-ae41-092f46537028

## Contents

- [Features](#features)
- [Architecture](#architecture)
- [Components](#components)
- [How it works](#how-it-works)
- [Repository layout](#repository-layout)
- [Tech stack](#tech-stack)
- [Local development](#local-development)
- [Deployment](#deployment)
- [Documentation](#documentation)
- [License](#license)

## Features

- **Visible, replayable runs.** To-do lists, tool inputs and results, sub-agent boundaries, file output and token usage stream in order and survive a reconnect.
- **Agent versions.** The editor saves drafts automatically and lets you test them before you publish. Existing chats stay on the version they started with. An agent can act with the permissions of the person using it, or as a digital employee with its own identity.
- **Sub-agents.** An agent can hand a whole subtask to another agent, which works in its own context and returns only the result. Delegating to it again continues from its earlier context.
- **Approvals and questions.** High-risk tools wait for a person to confirm. A rejection doesn't end the turn, so the agent can try another way. Agents can also stop to ask the user a question.
- **Agents on your own computer.** Install the connector, and an agent can read files, run commands and use the browser on your machine.
- **Browser in the sandbox.** Agents can operate a browser, and a person can take over at any time, for example to sign in to a site.
- **Skills, knowledge bases, memory and MCP.** Skills are versioned packages that go through review. Knowledge base search covers only the libraries the user is allowed to read. Memory carries over between chats. MCP tools follow the same approval rules as built-in tools.
- **Context management.** Long chats are compacted before they reach the model's context limit, and the user is told when it happens. The original messages are always kept.
- **Wiki editing from chat.** Company files live in Git repositories. People browse and edit them on the web, and agents change them from a chat.
- **Evaluation.** Built-in benchmarks cover retrieval (including C-MTEB datasets) and agents (including Terminal-Bench 2). See [agent-platform/bench](agent-platform/bench/README.md).

## Architecture

```mermaid
flowchart LR
  user["People<br/>browser · mobile app"]
  pc["Connector on<br/>a user's computer"]
  gw["API gateway (OpenResty)<br/>verifies the JWT, sets identity headers"]
  uc["User Center"]
  ops["Operations Center"]
  kms["Key Management"]

  subgraph ap["Agent platform"]
    web["Console"]
    agent["Agent service"]
    dgw["Device Gateway"]
    skill["Skills"]
    kb["Knowledge base"]
    mem["Memory"]
    mcp["MCP Gateway"]
    mp["Model Platform<br/>+ model gateway"]
  end

  osb["OpenSandbox"]
  sbx["Shell sandbox<br/>(native agents)"]
  pod["Session Pod<br/>bridge + CLI"]
  pg[("PostgreSQL")]
  redis[("Redis")]
  oss[("Object storage<br/>workspaces · skills · documents")]
  up["Upstream MCP / REST / gRPC"]
  llm["Model providers"]

  user --> gw
  pc -->|"long-lived connection"| gw
  gw --> ops & web & agent & dgw & uc
  agent <-->|"local sessions"| dgw
  agent -->|"model calls"| mp
  agent --> mcp & kb & mem & skill
  agent -->|"create"| osb
  osb --> sbx & pod
  agent -->|"run commands"| sbx
  agent -->|"WebSocket"| pod
  pod --> mp & mcp
  agent & mp & mcp --> kms
  ops --> ap
  agent --> pg & redis
  sbx & pod --> oss
  mcp --> up
  mp --> llm
```

The diagram leaves out a few things. Every service has its own database on the shared PostgreSQL instance and checks permissions with the User Center. The console's management pages call the skill, knowledge base, model and MCP services directly through the API gateway. The other products have their own diagrams.

Full C4 diagrams for every system are in [c4-model/](c4-model/): system context, containers, components, code by domain, key sequences and deployment. Each one is a single HTML file that opens in a browser.

## Components

The ports below are for local development. In the cluster every backend listens on 8080, at `http://atlas-<process>.atlas-system.svc.cluster.local:8080`.

### Agent platform

Everything here is under [agent-platform/](agent-platform/).

| Component | Directory · package | Port | What it does |
|---|---|---|---|
| Agent service | `services/agent` · `atlas_agent` | 8000 | Agents, chats and runs, with the native and CLI runtimes. Streams run events from Redis Streams to the browser over SSE |
| Console | `web` | 3000 | Chat workspace and agent editor, plus management pages for skills, knowledge bases, models and MCP |
| Skills | `services/skill` · `atlas_skill` | 8020 | Upload, check, review, publish and retire skill packages |
| Knowledge base | `services/knowledge` · `atlas_knowledge` | 8050 | Document ingestion (Celery workers) and hybrid search. Permissions apply to a whole library: public ones are open to the organization, private ones need a grant |
| Memory | `services/memory` · `atlas_memory` | 8060 | Memory across chats, stored by scope with revision history |
| MCP Gateway | `services/mcpgateway` · `atlas_mcpgateway` | 8070 | The only entry point for MCP calls. Proxies MCP servers, turns REST and gRPC APIs into tools, and authorizes by API key |
| Model Platform | `services/modelgateway` · `atlas_modelgateway` | 8090, 8091 | The management service (8090) handles provider accounts, models, routes and API keys. The gateway (8091) picks a route for each key and calls the provider |
| Device Gateway | `services/devicegw` · `atlas_devicegw` | 8095 | The only door between users' computers and the platform. Relays sessions, files and browser video, and keeps credentials on behalf of devices |
| Bridge | `pod/bridge` · `atlas_bridge` | – | Main process of a session Pod. Speaks WebSocket to the Agent service and ACP over stdio to the CLI |
| Browser daemon | `pod/browserd` · `atlas_browserd` | – | Runs Chromium in the sandbox or on a user's computer, and gives agents a `browser` command |
| Connector | `device/connector` · `atlas_connect` | – | Runs on a user's computer. Only makes outbound connections and opens no ports |
| Mobile app | `mobile` | – | Read chats, send messages and approve actions from a phone (Expo) |
| Benchmarks | `bench` · `atlas_bench` | – | Retrieval and agent evaluation through the services' public APIs |

### Other products

| Product | Directory · package | Backend | Frontend | What it does |
|---|---|---|---|---|
| [User Center](usercenter/README.md) | `usercenter/` · `atlas_usercenter` | 8030 | 3100 | Single sign-on, and the single source of truth for users, departments, organizations and permissions |
| [AI TeamFlow](teamflow/README.md) | `teamflow/` · `atlas_teamflow` | 8040 | 3200 | Workflows in which agents take part as members of the team. Flows can also be built, published and started from an agent chat |
| [Operations Center](opscenter/services/opscenter/README.md) | `opscenter/` · `atlas_opscenter` | 8100 | 3300 | For the platform operator: open and close organizations, self-service sign-up, system parameters, jobs and audit logs. Also hosts the operator pages of the other systems |
| [Key Management](kms/services/kms/README.md) | `kms/` · `atlas_kms` | 8110 | 3324 | Encrypts and decrypts secrets that applications need to read back, such as provider keys and agent credentials |
| [Code Repository](coderepo/services/coderepo/README.md) | `coderepo/` · `atlas_coderepo` | 8120 | 3500 | Accounts, SSH keys and project roles across Git hosting instances |
| [Reports](report/services/report/README.md) | `report/` · `atlas_report` | 8130 | 3600 | Datasets, charts and dashboards on PostgreSQL, Doris, StarRocks and Prometheus |
| [Data Platform](dataplatform/services/dataplatform/README.md) | `dataplatform/` · `atlas_dataplatform` | 8140 | 3320 | Loads business data into the analytics database every day, builds subject tables and registers them with Reports, separately for each organization |
| [Monitoring](monitoring/services/monitoring/README.md) | `monitoring/` · `atlas_monitoring` | 8150 | 3322 | Alert rules, notification channels and policies on top of Prometheus |
| [Log Search](logquery/services/logquery/README.md) | `logquery/` · `atlas_logquery` | 8160 | 3323 | Finds one request's logs across all services by request ID |
| [Messaging](message/services/message/README.md) | `message/` · `atlas_message` | 8170 | 3700 | Bots are created here once, and other systems use them to send and receive messages |
| [Wiki](wiki/services/wiki/README.md) | `wiki/` · `atlas_wiki` | 8180 | 3800 | A company file library stored in Git repositories. Browse, search, upload and undo on the web, edit from an agent chat, or clone it |

Pages for the platform operator live in each product's `ops-web/` directory and appear in the Operations Center menu.

### Shared libraries

| Library | Directory | What it does |
|---|---|---|
| `atlas_engine` | `agent-platform/libs/engine` | Runtime for native agents, layered as contracts ← kernel ← runtime. Knows nothing about web frameworks or databases |
| `atlas_host`, `atlas_acp`, `atlas_jsonrpc` | `agent-platform/libs/` | Protocols between the Agent service, the bridge and the CLI |
| `atlas_devicelink` | `agent-platform/libs/devicelink` | Carries many sessions and file channels over one connection between the connector and the Device Gateway |
| `atlas_servicekit` | `infra-platform/libs/servicekit` | Foundation of every backend service: configuration, logging, metrics, error responses, database access, startup and the command line |
| `atlas_base` | `infra-platform/libs/base` | The lowest layer: IDs, time, request context and base errors |
| `atlas_tenancy` | `infra-platform/libs/tenancy` | Filters every query by the current tenant, and fails when there is none |
| `atlas_dataviews` | `infra-platform/libs/dataviews` | Runs SQL written by people against the Data Platform's views and limits it to the current tenant. Used by monitoring and reports |
| `atlas_ucclient`, `atlas_kmsclient`, `atlas_opsapi` | `infra-platform/libs/` | Clients for the User Center and Key Management, and the interface to the Operations Center |
| `atlas_appconfig`, `atlas_jobs` | `infra-platform/libs/` | System parameters and scheduled jobs, embedded in each service with their management APIs |
| `atlas_redis`, `atlas_redislock`, `atlas_notices` | `infra-platform/libs/` | Redis client, distributed locks and notifications between replicas |
| `atlas_doctext`, `atlas_gitdoc` | `infra-platform/libs/` | Text extraction from Word, Excel, PowerPoint, PDF and web pages; rules for using a Git repository as a document library |
| `atlas_objectstore`, `atlas_kube`, `atlas_netguard`, `atlas_lifecycle`, `atlas_dataexport` | `infra-platform/libs/` | Object storage, Kubernetes API, outbound address checks (SSRF), migrations and graceful shutdown, export views for the Data Platform |
| `@atlas/web-core`, `@atlas/api-types` | `packages/` | Requests and sign-in for all frontends and the mobile app; API types generated from the backends |
| `@atlas/ui`, `@atlas/shell-ui`, `@atlas/ops-ui`, `@atlas/site` | `packages/` | Page layout and tables; application shell; operator pages; shared Next.js configuration |
| `@atlas/chat-ui` | `packages/` | Chat components |
| `@atlas/views-ui` | `packages/` | SQL editor, field list and result table for data views, shared by monitoring and reports |
| `@atlas/appconfig-ui`, `@atlas/jobs-ui`, `@atlas/mcp-forms-ui`, `@atlas/model-params-ui` | `packages/` | Management pages and forms embedded in several applications |

## How it works

- **Runs.** `POST /threads/{id}/runs` returns `202` with a `run_id` right away, and the run continues in the background. Events are written to a Redis Stream and then sent over SSE. The cursor is the event sequence number, so a client that reconnects receives what it missed. Runs, approvals and questions have no deadline: a waiting run is suspended and continues when someone answers.
- **Identity.** The User Center signs people in and issues a short-lived JWT. The API gateway verifies it locally, discards any identity headers sent from outside, and sets `X-Uid` and `X-Tenant-Id`. Between services, `X-Uid` says who is acting, `X-Auth-Uid` whose permissions apply, and `X-Caller-App` which application is calling.
- **Permissions.** They are all managed in the User Center. Action codes decide what kind of thing a person may do, and data permissions decide which data they may do it to.
- **Tenants.** Each organization is a tenant. Queries are filtered by `atlas_tenancy`. Only the User Center knows whether an organization is active.
- **Configuration.** Runtime parameters are declared in code with a type and a default, and operators change them in the Operations Center without a restart. Startup configuration holds only what a service must know before it can reach its database. Secrets that must be read back are encrypted by Key Management.
- **External capabilities.** The Agent service reaches models, MCP tools, skills, knowledge bases and memory over HTTP only. Provider keys stay in the model gateway, and upstream MCP credentials stay in the MCP Gateway.
- **Isolated execution.** [OpenSandbox](https://github.com/opensandbox-group/OpenSandbox) creates the sandboxes and session Pods. Workspaces are kept in object storage, separated by person or digital employee, and mounted at `/data`. Tokens and passwords are injected at the network exit, where code in the sandbox can't see them. SSH keys and file credentials are written to the home directory and disappear with the Pod.
- **Dependency rules.** `make arch` enforces them with import-linter. Nothing may use LangChain or LangGraph, the Agent service only sees the contracts and runtime of `atlas_engine`, and products call each other over HTTP and never import each other.
- **Observability.** Services send OTLP to an OpenTelemetry Collector, which forwards traces to Jaeger and, if you enable it, model calls to Langfuse.

## Repository layout

```
agent-platform/          The agent platform
├── services/            Backend services: agent, skill, knowledge, memory, mcpgateway, modelgateway, devicegw
├── libs/                Libraries: engine, host, acp, jsonrpc, devicelink
├── pod/                 Programs that run in sandboxes and session Pods: bridge, browserd
├── device/connector/    The connector for users' computers
├── web/                 Console
├── ops-web/             Operator pages: atlas, skill, modelgateway, memory
├── mobile/              Mobile app (Expo; dependencies are installed separately)
├── bench/               Benchmarks
├── itest/               Integration test cases
└── doc/                 Design documents, prototypes and background notes
usercenter/  teamflow/  opscenter/  kms/  coderepo/  report/
message/  wiki/  dataplatform/  monitoring/  logquery/
                         The other products: services/<name>, itest/, and web/ or ops-web/ for the pages;
                         teamflow and wiki also have skill/, the skill that lets agents use them
infra-platform/
├── gateway/             API gateway: route table, Lua, configuration generator
├── accounts/            Creates databases, accounts and passwords during deployment
├── libs/                Shared Python libraries
├── testing/             In-memory stand-ins for databases and Redis in unit tests
└── itest/               Integration test framework
packages/                Shared frontend packages
website/                 Public website, a single HTML file with no build step
deploy/
├── images.yaml          Every image and site that gets built
├── services/            What is different about each service's deployment
├── charts/              Helm charts shared by all services
├── local/               Local Kubernetes (Docker Desktop)
├── server/              Single-node server
└── demo/                Demo organization
docker/                  Dockerfiles
c4-model/                C4 diagrams
docs/guides/             Development guides
skills/                  Claude Code skills: c4-model, code-design-review
scripts/                 Build, check and release scripts
```

Python code is one uv workspace, and frontend code is one pnpm workspace. A service directory and its package share a name (`services/agent` is `atlas_agent`), and every service has the same command line: `python -m atlas_<name> serve`, `migrate` and so on.

## Tech stack

| Area | Technology |
|---|---|
| Backend | Python 3.13, FastAPI, SQLAlchemy (async), Alembic, Celery |
| Frontend | Next.js 15, React 19, Ant Design 5, Expo |
| Data | PostgreSQL 16, Redis 7, Qdrant, MinIO or any S3-compatible storage, StarRocks and SeaTunnel |
| Agents | Model Context Protocol, Agent Client Protocol, OpenSandbox |
| Platform | Kubernetes, Helm, OpenResty, OpenTelemetry, Prometheus, VictoriaLogs |

## Local development

You need Python 3.13 with [uv](https://docs.astral.sh/uv/), Node.js 22 with pnpm, and Docker Desktop. To run the services in containers you also need Docker Desktop's Kubernetes, kubectl and Helm.

### 1. Install dependencies

```bash
cp .env.example .env    # variables for local development and the deployment scripts
make up                 # PostgreSQL :5433, Redis :6380, MinIO :9000 (console :9001), Qdrant :6333,
                        # OpenTelemetry Collector :4318, Jaeger :16686
make sync               # Python packages
make web-install        # frontend packages
```

`make up` also creates the databases and buckets. The PostgreSQL and Redis ports are deliberately not the standard ones, so they don't clash with copies you already run.

Each service can also read `config/<service>.yaml`. Copy the matching `.example.yaml` file to start one.

Langfuse is optional. This starts it on port 3001 and points the Collector at it:

```bash
OTEL_COLLECTOR_CONFIG=collector-langfuse.yaml docker compose --profile langfuse up -d
```

### 2. Run a service on your machine

```bash
make migrate && make dev         # Agent service :8000 and console :3000
make uc-migrate && make uc-dev   # User Center :8030 and its pages :3100
make tf-migrate && make tf-dev   # AI TeamFlow :8040 and its pages :3200
```

The [Makefile](Makefile) has targets for the other services. When you call a service directly, no API gateway has set the identity headers, so send `X-Uid` and `X-Tenant-Id` yourself.

> [!WARNING]
> If the Agent service is already running in your local cluster, set `server_role: api` in `config/agent.yaml` before you start a second one on the same database. Otherwise it takes over running work and helps clean up Pods.

### 3. Run everything on local Kubernetes

The services run in Pods and use the dependencies that `make up` started on the host.

```bash
# One image per service, and one for all pages. Unchanged images are not rebuilt.
uv run --script scripts/images.py build

# Images for sandboxes and session Pods
docker build -t atlas-sandbox:dev docker/sandbox
docker build -f docker/bridge/Dockerfile -t atlas-cli-bridge:0.4.0 .
docker build -t atlas-csi-s3:0.43.7 docker/csi-s3
deploy/local/egress-rules.sh && docker build --target baseline -t atlas-egress:release-1.1.1 docker/egress
docker build --target proxy -t atlas-egress-cli:release-1.1.1 docker/egress

# OpenSandbox, from a checkout of its release-1.1.1 source
OPENSANDBOX_SRC=/path/to/OpenSandbox deploy/local/opensandbox.sh

# All services and pages, including database migrations
deploy/local/apply.sh           # "apply.sh plan" shows what would change; "apply.sh report kms" updates only those
```

`apply.sh` updates only what changed and rolls back a service that fails to start. The Data Platform and the monitoring stack are off by default. Set `ATLAS_DATAPLATFORM=on` or `ATLAS_ALERTING=on` in `.env` to install them.

Create the first administrator. The temporary password is printed only once:

```bash
kubectl -n atlas-system exec deploy/atlas-usercenter -- python -m atlas_usercenter bootstrap \
  --company "Example Inc." --account admin --name Administrator --email admin@example.com
```

The API gateway runs on a Linux host and is not part of the local setup. You can open pages and call services with `kubectl -n atlas-system port-forward`, but signing in and using the products end to end needs a [server deployment](#deployment).

### 4. Check and test

```bash
make check                      # all static checks and unit tests; run it before merging
make lint                       # formatting and lint (ruff)
make arch                       # dependency rules
make types                      # type checks (mypy)
make test                       # all unit tests, or only the affected ones: make test SINCE=origin/main
make api-types                  # regenerate the frontend's API types after changing an API
make migrations-check           # migrate every database from empty and compare it with the models (needs make up)
make hooks                      # run format and secret checks before each commit (once per clone)
```

Unit tests need no database, Redis, Docker or network access. The stand-ins are in [infra-platform/testing/](infra-platform/testing/), and connections to the outside are refused. Run one test directory at a time, because the `conftest.py` files share a name:

```bash
uv run pytest agent-platform/services/agent/tests
uv run pytest usercenter/services/usercenter/tests
```

The stand-in database evaluates queries without running SQL, so it can't catch mistakes in locking, collation, views or migrations. `make migrations-check` covers the migrations on a real PostgreSQL.

## Deployment

The deployment scripts target a single-node Kubernetes server. Its address goes in `.env` as `ATLAS_SERVER_IP`.

| Namespace | Contents |
|---|---|
| `atlas-infra` | PostgreSQL, Redis, MinIO, Qdrant and other dependencies |
| `atlas-system` | Platform services and pages |
| `atlas-sbx`, `atlas-cli` | Sandboxes and session Pods |
| `atlas-observability` | Prometheus, Alertmanager and VictoriaLogs (optional) |
| `atlas-warehouse` | StarRocks, for the Data Platform (optional) |

The public entry point is the API gateway, which runs on the host itself.

First installation, run from the repository on a Debian or Ubuntu server:

```bash
PUBLIC_IP=<address> deploy/server/cluster-setup.sh    # install Kubernetes, Calico, Helm and Traefik
deploy/server/images.sh         # build the sandbox and CLI images on the server
deploy/server/images.sh third   # pull the third-party images
deploy/server/deploy.sh         # dependencies, OpenSandbox, services and pages, API gateway, first administrator
```

Then sign in at `/uc-ui/login`. Each application's catalog (action codes, menus, data permissions and built-in roles) is entered in the Operations Center. The service READMEs list what to enter, and until it is there, calls from that service to the User Center are refused.

Releasing a change that is on `main`:

```bash
make images                     # on your machine: check the latest commit on main, then have GitHub Actions
                                # build, scan, sign and publish the images that changed
deploy/server/deploy.sh plan    # on the server: show what would be updated, and why
deploy/server/deploy.sh app     # update only what changed, and roll back whatever fails to start
```

Local and server deployments share the same charts and differ only in configuration. See the [release guide](docs/guides/release.md) for the full process, including rollback.

## Documentation

The guides, design documents and diagrams are written in Chinese.

| Topic | Where |
|---|---|
| Which guide to read for a task | [CLAUDE.md](CLAUDE.md) |
| Development guides: new services, backend, frontend, tests, review, release, troubleshooting | [docs/guides/](docs/guides/) |
| Architecture diagrams, and the [rules for drawing them](skills/c4-model/SKILL.md) | [c4-model/](c4-model/) |
| Design documents (where they differ from the diagrams, the diagrams are right) | [agent-platform/doc/design/](agent-platform/doc/design/) |
| Page prototypes | [agent-platform/doc/prototype/](agent-platform/doc/prototype/) |
| How LangGraph and OpenSandbox work | [agent-platform/doc/principles/](agent-platform/doc/principles/) |
| Running and operating one service | The `README.md` in its directory |

## License

[MIT](LICENSE)
