# check=skip=InvalidDefaultArgInFrom
# 一个后端服务的镜像。16 个服务和账号任务共用这一份，不同的地方由 scripts/images.py 按 deploy/images.yaml 传进来。
#
# ★ 构建目录由 scripts/images.py 备好，不是仓库根：scripts/images.py build report
#     requirements.txt   基础层里没有的第三方依赖（带校验值）
#     packages/          这个服务的包、它依赖的公共库
# ★ 第三方依赖、代码各一层：只改代码时，服务器只用拉代码那一层。
ARG BASE
# 要不要比别的服务多一点东西：下面 with-<名字> 的那几段
ARG NEEDS=nothing

FROM ghcr.io/astral-sh/uv:0.12.4@sha256:d0a6eca6c669dc7e9c51218707b8438a3d30402733d739dcc00adb3e213e8f5c AS uv

FROM ${BASE} AS build
USER root
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON=/usr/local/bin/python UV_NO_CACHE=1 UV_COMPILE_BYTECODE=1
WORKDIR /build
COPY requirements.txt ./
RUN mkdir -p /deps && if [ -s requirements.txt ]; then \
      uv pip install --prefix /deps --no-deps --require-hashes -r requirements.txt; fi
COPY build-constraints.txt ./
COPY packages/ packages/
RUN uv pip install --prefix /code --no-deps --build-constraints build-constraints.txt packages/*

FROM ${BASE} AS with-nothing

FROM ${BASE} AS with-ssh
USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends openssh-client \
    && rm -rf /var/lib/apt/lists/*

# 知识库默认的向量模型。
# ★ 和知识库的 embedding_model 默认值必须一致，改一处就要改两处。
# ★ 放在单独的只读目录，不放 /tmp：Pod 的 /tmp 是另挂的空卷，会把镜像里的盖住。
#   FASTEMBED_CACHE_PATH 是 fastembed 自己认的变量，知识库先在这里找。
# ★ HF_HUB_DISABLE_XET：huggingface_hub 默认用 xet 协议传大文件，经代理时会卡在最后一个文件不动
FROM ${BASE} AS with-embedding
USER root
ENV FASTEMBED_CACHE_PATH=/opt/atlas/models
RUN --mount=type=bind,from=build,source=/deps,target=/deps \
    HF_HUB_DISABLE_XET=1 PYTHONPATH=/deps/lib/python3.13/site-packages \
    python -c "from fastembed import TextEmbedding; TextEmbedding(model_name='BAAI/bge-small-zh-v1.5')" \
    && chmod -R a+rX "$FASTEMBED_CACHE_PATH"

# 监控告警平台发布规则之前用 promtool 检查。
# ★ 版本要和部署的 Prometheus 一致：新版本才有的函数，旧的 Prometheus 不认识，那样检查过了也加载不了
# ★ 自己编译，不拿官方镜像里的：3.13.7 是用旧的 Go 编的，带着已经修好的高危漏洞（CVE-2026-85280、97044、97048、
#   97049、97053），发布会被扫描拦下。官方出了用新版 Go 编的，就换回 COPY --from=prom/prometheus
FROM --platform=$BUILDPLATFORM golang:1.26.12-alpine@sha256:4d2cf55d41880773be5cf6ad35fbdd53d3555d44e476a7892594482eac973bbe AS promtool
ARG PROMETHEUS=3.13.7
ARG TARGETARCH
WORKDIR /src
# 作为 Go 模块时 3.13.7 的版本号是 v0.313.7。后面两个是修好漏洞的版本；下载的内容由 Go 自己按公开的校验库核对
RUN go mod init atlas/promtool \
    && go get "github.com/prometheus/prometheus/cmd/promtool@v0.3${PROMETHEUS#3.}" \
        golang.org/x/net@v0.64.0 github.com/go-openapi/swag/yamlutils@v0.27.1 \
    && CGO_ENABLED=0 GOARCH=$TARGETARCH go build -trimpath \
        -ldflags "-s -w -X github.com/prometheus/common/version.Version=${PROMETHEUS}" \
        -o /promtool github.com/prometheus/prometheus/cmd/promtool

FROM ${BASE} AS with-promtool
COPY --from=promtool /promtool /usr/local/bin/promtool

FROM with-${NEEDS}
USER root
COPY --from=build /deps /usr/local
COPY --from=build /code /usr/local
# 依赖装齐了没有、起不起得来，在这里就失败，不等到 Pod 里。
# 只看有没有漏装；版本由 uv.lock 定，有几个是有意放开的（根目录 pyproject.toml 的 override-dependencies）
ARG MODULE
RUN --mount=type=bind,from=uv,source=/uv,target=/usr/local/bin/uv \
    ! uv pip check --python /usr/local/bin/python 2>&1 | grep "not installed" \
    && python -c "import importlib; importlib.import_module('${MODULE}.__main__')"
# 日志、指标里的版本就是它。放在最后：换版本号不让前面的层重建
ARG BUILD_VERSION=dev
RUN printf '%s\n' "$BUILD_VERSION" > /etc/atlas-release
USER 10001:10001
