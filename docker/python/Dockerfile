# 后端共用的基础层：Python + 14 个服务都用到的第三方依赖（哪些是「都用到」由 scripts/images.py 从 uv.lock 算）。
#
# ★ 构建目录由 scripts/images.py 备好，不是仓库根：scripts/images.py build python
# ★ 上游镜像按摘要固定：标签是内容的指纹，同一个标签永远是同一份内容。要拿系统包的安全更新，就换这里的摘要。
FROM ghcr.io/astral-sh/uv:0.12.4@sha256:d0a6eca6c669dc7e9c51218707b8438a3d30402733d739dcc00adb3e213e8f5c AS uv

FROM python:3.13-slim@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534 AS build
COPY --from=uv /uv /usr/local/bin/uv
COPY requirements.txt /tmp/requirements.txt
# 预先编译成字节码：Pod 的根目录只读，不预编译的话每次启动都要重新编译一遍
RUN uv pip install --python /usr/local/bin/python --prefix /install --no-cache --no-deps --require-hashes \
      --compile-bytecode -r /tmp/requirements.txt

FROM python:3.13-slim@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/tmp
COPY --from=build /install /usr/local
# 运行时不装包：去掉 pip，它自带的那些旧依赖也就不用跟着修漏洞。
# ★ 普通用户，写成数字：K8s 的 runAsNonRoot 只认得出数字。能写的只有 /tmp，所以 HOME 也在那里
RUN rm -rf /usr/local/lib/python3.13/site-packages/pip /usr/local/lib/python3.13/site-packages/pip-*.dist-info \
      /usr/local/lib/python3.13/ensurepip /usr/local/bin/pip* \
    && useradd --uid 10001 --home-dir /tmp --no-create-home --shell /usr/sbin/nologin atlas \
    && mkdir /app
WORKDIR /app
USER 10001:10001
# 指标只在集群内看得到；各服务自己的端口在部署模板里写
EXPOSE 9464
