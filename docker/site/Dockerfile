# 一个前端站点的镜像。七个站点共用这一份，不同的地方由 scripts/images.py 按 deploy/images.yaml 传进来。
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
    && mkdir -p "/out/${SITE}/.next" \
    && cp -a "${SITE}/.next/standalone/." /out/ \
    && cp -a "${SITE}/.next/static" "/out/${SITE}/.next/static"

FROM node:22-alpine@sha256:83d923b3c7447fd998cbada9d918d67f64efc7375a104f4ce681f0e8cd496400
# 运行时不装包：去掉 npm、yarn，它们自带的依赖也就不用跟着修漏洞
RUN rm -rf /usr/local/lib/node_modules /opt/yarn-* /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack \
      /usr/local/bin/yarn /usr/local/bin/yarnpkg
# 上游镜像还没跟上的安全更新写在这里；换了上游的摘要、里面已经有了，就删掉（CVE-2026-124747）
RUN apk add --no-cache "busybox>=1.38.0-r12" "ssl_client>=1.38.0-r12"
ENV NODE_ENV=production HOSTNAME=0.0.0.0 NEXT_TELEMETRY_DISABLED=1
COPY --from=build --chown=node:node /out /app
ARG SITE
WORKDIR /app/${SITE}
USER 1000:1000
# 端口由部署模板的 PORT 给
CMD ["node", "server.js"]
