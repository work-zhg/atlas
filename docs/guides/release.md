# 提交、合并、部署

提交、推送、合并、部署都等人明确说了才做。说「提交」不等于可以部署。

## 提交

- **只提交这次改的文件**，逐个 `git add <文件>`。工作区里常有别人没提交的改动，不用 `git add -A`，也不用 `stash`、`restore`、`reset` 去清理。
- 要在干净的代码上做事，另开一个 worktree：`git worktree add -b <分支> <目录> origin/main`。
- 提交说明用 `类型(范围): 做了什么`，中文写，类型是 `feat`、`fix`、`refactor`、`test`、`docs`。正文写为什么改、在哪里验证过。
- 每个克隆跑一次 `make hooks`：提交前自动查格式和密钥。
- 不提交 `.env`、`config/*.yaml`（只提交 `*.example.yaml`）、任何真的口令和服务器地址。

## 合并前

`make check`；改了表、类再跑 `make c4` 和 `make migrations-check`；改了 `deploy/local/observability/` 跑 `make alerts-check`；前端另跑 `pnpm -r typecheck` 和 `pnpm -r --if-present test`。覆盖率、对全部历史的密钥扫描在发布时查（下面第 2 步）。提交、推送、提 PR 都不触发任何检查，所以上面这些推送之前要自己跑过。

想在干净的 Linux 上再查一遍，手动跑 CI（[ci.yml](../../.github/workflows/ci.yml)）：GitHub 的 Actions 页面选 CI → Run workflow，或者推一个 `run-ci/` 开头的标签（[run-ci.yml](../../.github/workflows/run-ci.yml)）。它只查，不构建镜像，发布不用等它。

覆盖率由 [scripts/ratchet.py](../../scripts/ratchet.py) 管，比记下的低就不过。

## 从合并到上线

1. **合并到 `main`** 并推送。部署只认 `main`，不在特性分支上部署。
2. **在本机检查，过了就构建镜像**：`make images`（[release_images.py](../../scripts/release_images.py)），约 4 分钟，要开着 Docker 和本机的数据库。它把 `main` 上最新的提交取到单独的目录里查，和你工作区里没提交的改动无关；单元测试只跑受影响的，和这台机器上一次通过的提交比。都过了才让 GitHub 构建镜像：只构建内容变了的服务和页面，扫漏洞、签名、放进镜像仓库（[images.yml](../../.github/workflows/images.yml)，清单 [deploy/images.yaml](../../deploy/images.yaml)），约 4 分钟。
3. **看要更新什么**：`deploy/server/deploy.sh plan`。
4. **部署**：`deploy/server/deploy.sh app`。只更新变了的，迁移也在里面；没起来的自动退回上一版。
5. **验证**：先 `make smoke`（会真实调用模型）和各产品的冒烟用例，过了再跑这次改到的产品的全部页面用例和接口用例。怎么跑见 [infra-platform/itest/README.md](../../infra-platform/itest/README.md)，哪些算冒烟见 [integration-test.md](integration-test.md) 的「冒烟用例」。
6. 部署中发现问题，修好先进 `main`，再部署一次。

全部页面由一个 Nginx 发（`pages`，一个 Pod、一个容器）：改了哪个页面都是 `deploy.sh app pages`，退回也是一起退。站点仍然各自构建，没变的不重新构建；服务器只下载变了的那几份文件。

依赖服务（Redis、向量库等）的写法变了，先跑 `deploy/server/deploy.sh infra`，再跑 `app`。

退回上一版：`uv run --script scripts/release.py rollback <服务>`。数据库不往回退，所以迁移必须先加后删（[backend.md](backend.md) 的「表」）。

## 装到使用者那边的

后端和页面只有一个线上版本，版本号是「日期 + 提交号」，自动生成。手机 App 和本机连接器装在使用者那边，新旧同时在用，所以用「大.中.小」版本号，每一版写变更记录，怎么改写在文件开头：[手机 App](../../agent-platform/mobile/CHANGELOG.md)、[连接器](../../agent-platform/device/connector/CHANGELOG.md)。〔查：[test_changelogs.py](../../scripts/tests/test_changelogs.py)〕

## 部署的规矩

- 服务一律跑在 Pod 里，不在宿主机上起常驻进程，本机也一样。唯一的例外是 API 网关。
- 宿主机上临时起的调试进程，用完就停。
- 部署配置改 [deploy/local/config/](../../deploy/local/config/README.md)，不在集群里手改；运营中心改过的系统参数，再部署也不会被覆盖。
- 动数据的操作（补数据、清理、换密钥）先备份，再说清楚影响范围。

## 构建镜像

- 用官方源，不换国内镜像源：实测更慢，而且会缺包。网络不通时给构建传代理。
- 提速靠两招：依赖下载用缓存挂载；耗时的下载放在复制源码之前。
- 沙箱、CLI 这几个镜像不在 CI 上构建，由 [images.sh](../../deploy/server/images.sh) 在服务器上构建。
