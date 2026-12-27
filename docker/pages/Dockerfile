# 全部页面：一个 Nginx，加上每个站点构建好的文件（docker/site/Dockerfile）。
FROM nginx:1.30.9-alpine-slim@sha256:2192246648c6f5e77d39051cc572201eca0eb006a4bad0347eeab4768415b682
# 上游镜像还没跟上的安全更新写在这里；换了上游的摘要、里面已经有了，就删掉（CVE-2026-124747、140044、38754）
RUN apk add --no-cache "busybox>=1.37.0-r35" "busybox-binsh>=1.37.0-r35" "ssl_client>=1.37.0-r35"
RUN rm -rf /docker-entrypoint.d /docker-entrypoint.sh /etc/nginx/conf.d /usr/share/nginx/html
COPY nginx.conf /etc/nginx/nginx.conf
# 官网，在根地址 /
COPY website/ /srv/
# 下面这一行由 scripts/images.py 换成每个站点一行：COPY --link --from=ghcr.io/…/atlas-report-web:<标签> / /
# ★ --link：一个站点一层，互不相干。改了一个站点，服务器只下载它那一层
#SITES
# 每个站点都带着自己的路由，合在一起 Nginx 认不认
RUN --mount=type=tmpfs,target=/tmp nginx -t
USER 1000:1000
ENTRYPOINT []
CMD ["nginx"]
