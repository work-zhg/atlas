# 一个前端站点构建好的文件：页面、脚本、样式，加上它的几条路由。里面没有程序，不单独运行，
# 由 docker/pages/ 收进同一个 Web 服务器。所有站点共用这一份，不同的地方由 scripts/images.py 按
# deploy/images.yaml 传进来。
#
# ★ 构建目录由 scripts/images.py 备好，不是仓库根：scripts/images.py build report-web
#     manifests/   workspace 的定义、锁文件、这个站点和它用到的共享包的 package.json
#     src/         它们的源码
#     site.env     构建时写死进页面的地址
FROM node:22-alpine@sha256:83d923b3c7447fd998cbada9d918d67f64efc7375a104f4ce681f0e8cd496400 AS build
RUN npm install -g pnpm@11.7.0
ENV NEXT_TELEMETRY_DISABLED=1
WORKDIR /src
COPY manifests/ ./
RUN pnpm install --frozen-lockfile
COPY src/ ./
COPY site.env /tmp/site.env
ARG SITE
RUN set -a && . /tmp/site.env && set +a && pnpm --filter "./${SITE}" build \
    && node packages/site/layout.mjs "${SITE}/out" "$NEXT_PUBLIC_BASE_PATH" /site

FROM scratch
COPY --from=build /site /
