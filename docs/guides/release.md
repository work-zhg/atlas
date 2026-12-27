# 提交、合并、部署

提交、推送、合并、部署都等人明确说了才做。说「提交」不等于可以部署。

## 提交

- **只提交这次改的文件**，逐个 `git add <文件>`。工作区里常有别人没提交的改动，不用 `git add -A`，也不用 `stash`、`restore`、`reset` 去清理。
- 要在干净的代码上做事，另开一个 worktree：`git worktree add -b <分支> <目录> origin/main`。
- 提交说明用 `类型(范围): 做了什么`，中文写，类型是 `feat`、`fix`、`refactor`、`test`、`docs`。正文写为什么改、在哪里验证过。
- 每个克隆跑一次 `make hooks`：提交前自动查格式和密钥。
- 不提交 `.env`、`config/*.yaml`（只提交 `*.example.yaml`）、任何真的口令和服务器地址。

## 合并前

`make check`；改了表、类再跑 `make c4` 和 `make migrations-check`；改了 `deploy/local/observability/` 跑 `make alerts-check`；前端另跑 `pnpm -r typecheck` 和 `pnpm -r --if-present test`。CI（[ci.yml](../../.github/workflows/ci.yml)）查同样的内容，外加覆盖率和对全部历史的密钥扫描；单元测试只跑受改动影响的，和 `main` 上最近一次通过的 CI 比（[run_tests.py](../../scripts/run_tests.py)），要全部跑一遍就在 Run workflow 里勾上 `all_tests`。**CI 不会自动跑**，提交、推送、提 PR 都不触发，所以上面这些推送之前要自己跑过。

覆盖率由 [scripts/ratchet.py](../../scripts/ratchet.py) 管，比记下的低就不过。

## 从合并到上线

1. **合并到 `main`** 并推送。部署只认 `main`，不在特性分支上部署。
2. **手动跑一次 CI**：GitHub 的 Actions 页面选 CI → Run workflow，分支选 `main`；或者推一个标签 `git push origin origin/main:refs/tags/run-ci/<日期>`（[run-ci.yml](../../.github/workflows/run-ci.yml)），跑起来以后删掉标签。检查都过了才构建镜像：只构建内容变了的服务和页面，扫漏洞、签名、放进镜像仓库（清单 [deploy/images.yaml](../../deploy/images.yaml)）。
3. **看要更新什么**：`deploy/server/deploy.sh plan`。
4. **部署**：`deploy/server/deploy.sh app`。只更新变了的，迁移也在里面；没起来的自动退回上一版。
5. **验证**：`make smoke`（会真实调用模型），再把这次改的功能实际走一遍。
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
