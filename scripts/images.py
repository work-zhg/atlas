# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml==6.0.3"]
# ///
"""平台的镜像：每个该用什么标签、构建要用哪些文件。清单在 deploy/images.yaml。

    uv run --script scripts/images.py list                  全部镜像和标签
    uv run --script scripts/images.py inputs report         标签是由哪些东西算出来的（查为什么变了）
    uv run --script scripts/images.py missing               镜像仓库里还没有的，JSON（流水线用）
    uv run --script scripts/images.py context report /tmp/x 把构建要用的文件备到目录里
    uv run --script scripts/images.py build [report kms]    在本机构建，不写 = 全部；已经有的跳过
        下载慢时让它走代理：BUILD_PROXY=http://host.docker.internal:<端口>
    uv run --script scripts/images.py publish report        构建、扫描、签名、发布（只在流水线里跑）

★ 标签是内容的指纹：镜像里的每一个文件、第三方依赖的版本、Dockerfile，合起来算一个摘要。
  指纹一样，内容就一样，不用重新构建，也不用重启。
★ 算进指纹的文件，就是送去构建的文件（context 只备这些），两边不会对不上。
★ 只用标准库和 PyYAML：服务器上没有仓库的虚拟环境，`uv run --script` 按文件头自己备好。
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import urllib.error
import urllib.request
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
#: 服务器是什么机器
PLATFORM = "linux/amd64"
#: 写进镜像，GitHub 按它把镜像挂到这个仓库下面
SOURCE = "https://github.com/work-zhg/atlas"
#: 基础层的名字；仓库里叫 atlas-python
BASE = "python"
#: 全部页面的 Web 服务器，每个站点构建好的文件都收在里面
PAGES = "pages"
#: docker/pages/Dockerfile 里的这一行换成每个站点一行 COPY
SITES_GO_HERE = "#SITES"
#: 站点目录里不影响产物的文件
_NOT_IN_SITE = re.compile(r"(^|/)(README\.md|\.env\.local\.example|scripts/.*|.*\.test\.tsx?)$")


@dataclass(frozen=True)
class Image:
    """一个镜像：用什么算标签，构建时要哪些文件。"""

    name: str
    dockerfile: str
    #: 构建目录里的位置 → 仓库里的文件
    files: dict[str, Path]
    #: 第三方依赖，「名字==版本」
    packages: frozenset[str]
    args: dict[str, str] = field(default_factory=dict)
    #: 直接生成的小文件：构建目录里的位置 → 内容
    texts: dict[str, str] = field(default_factory=dict)
    #: 建在哪些镜像上面：服务是基础层，页面的服务器是每个站点。它们先发布
    made_from: tuple[Image, ...] = ()

    @property
    def repository(self) -> str:
        return f"atlas-{self.name}"

    @property
    def kind(self) -> str:
        """哪一类，也是 docker/ 下的目录：python（基础层）、service、site、pages。"""
        return Path(self.dockerfile).parent.name

    @cached_property
    def inputs(self) -> list[str]:
        """标签由这些行算出来，一行一样东西。"""
        lines = [f"file {at} {_digest(path)}" for at, path in self.files.items()]
        lines += [f"text {at} {_sha(text.encode())}" for at, text in self.texts.items()]
        lines += [f"package {p}" for p in self.packages]
        lines += [f"arg {k}={v}" for k, v in self.args.items()]
        lines.append(f"dockerfile {_digest(ROOT / self.dockerfile)}")
        lines += [f"base {i.repository}:{i.tag}" for i in self.made_from]
        return sorted(lines)

    @cached_property
    def tag(self) -> str:
        return _sha("\n".join(self.inputs).encode())[:16]


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _digest(path: Path) -> str:
    """文件内容加上能不能执行：同一段内容，有没有执行权限是两种行为。"""
    if path.is_symlink():
        return f"link:{os.readlink(path)}"
    mode = "x" if path.stat().st_mode & 0o100 else "-"
    return f"{mode}{_sha(path.read_bytes())}"


# ── 从锁文件推出依赖了谁 ──


class PythonLock:
    """uv.lock：一个包（连同它依赖的）用到哪些第三方包、哪些本仓的包。

    ★ 不看平台条件（只在 Windows 上装的也算进来）：多算不会漏掉变化，而且在哪台机器上算都一样。
    """

    def __init__(self, text: str) -> None:
        self._packages: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for package in tomllib.loads(text)["package"]:
            self._packages[package["name"]].append(package)

    def directory(self, name: str) -> Path:
        return Path(self._packages[name][0]["source"]["editable"])

    def closure(self, name: str) -> tuple[frozenset[str], frozenset[str]]:
        """（第三方包「名字==版本」，本仓的包名）。"""
        third_party: set[str] = set()
        ours: set[str] = set()
        seen: set[tuple[str, str | None, tuple[str, ...]]] = set()
        todo: list[tuple[str, str | None, tuple[str, ...]]] = [(name, None, ())]
        while todo:
            item = todo.pop()
            if item in seen:
                continue
            seen.add(item)
            wanted, version, extras = item
            for package in self._packages[wanted]:
                if version is not None and package.get("version") != version:
                    continue
                if "editable" in package["source"]:
                    ours.add(wanted)
                else:
                    third_party.add(f"{wanted}=={package['version']}")
                needs = list(package.get("dependencies", []))
                for extra in extras:
                    needs += package.get("optional-dependencies", {}).get(extra, [])
                todo += [(d["name"], d.get("version"), tuple(d.get("extra", ()))) for d in needs]
        return frozenset(third_party), frozenset(ours)


class NodeLock:
    """pnpm-lock.yaml：一个站点（连同它用到的共享包）用到哪些 npm 包、哪些共享包。"""

    _KINDS = ("dependencies", "devDependencies", "optionalDependencies")

    def __init__(self, text: str) -> None:
        lock = yaml.load(text, getattr(yaml, "CSafeLoader", yaml.SafeLoader))
        self._importers: dict[str, dict[str, Any]] = lock["importers"]
        self._snapshots: dict[str, dict[str, Any]] = lock["snapshots"]
        #: 改了会影响每个站点的全局设置
        self.settings = json.dumps(
            {k: v for k, v in lock.items() if k not in ("importers", "packages", "snapshots")},
            sort_keys=True,
        )

    def closure(self, site: str) -> tuple[frozenset[str], frozenset[str]]:
        """（npm 包「名字@版本」，用到的 workspace 目录，含站点自己）。"""
        third_party: set[str] = set()
        directories: set[str] = set()
        todo = [site]
        while todo:
            directory = todo.pop()
            if directory in directories:
                continue
            directories.add(directory)
            for kind in self._KINDS:
                for name, found in self._importers[directory].get(kind, {}).items():
                    version = found["version"]
                    if version.startswith("link:"):
                        target = version.removeprefix("link:")
                        todo.append(os.path.normpath(os.path.join(directory, target)))
                    else:
                        self._follow(name, version, third_party)
        return frozenset(third_party), frozenset(directories)

    def _follow(self, name: str, version: str, found: set[str]) -> None:
        todo = [(name, version)]
        while todo:
            name, version = todo.pop()
            # 起了别名的，版本里写的就是「真名@版本」
            key = version if version in self._snapshots else f"{name}@{version}"
            if key in found:
                continue
            snapshot = self._snapshots[key]
            found.add(key)
            for kind in ("dependencies", "optionalDependencies"):
                todo += list(snapshot.get(kind, {}).items())


# ── 清单 → 每个镜像 ──


class Images:
    def __init__(self, root: Path = ROOT) -> None:
        self.root = root
        self.spec = yaml.safe_load((root / "deploy/images.yaml").read_text(encoding="utf-8"))
        self.registry: str = self.spec["registry"]
        self._python = PythonLock((root / "uv.lock").read_text(encoding="utf-8"))

    @cached_property
    def _node(self) -> NodeLock:
        return NodeLock((self.root / "pnpm-lock.yaml").read_text(encoding="utf-8"))

    @cached_property
    def _tracked(self) -> list[str]:
        """仓库里的文件；没提交的新文件也算，被忽略的不算。"""
        out = subprocess.run(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=self.root,
            capture_output=True,
            check=True,
        )
        return sorted(p for p in out.stdout.decode().split("\0") if p)

    def _under(self, directory: Path | str) -> Iterable[tuple[str, Path]]:
        """目录里的文件：（相对这个目录的位置，文件）。"""
        prefix = f"{directory}/"
        for name in self._tracked:
            path = self.root / name
            if name.startswith(prefix) and (path.is_symlink() or path.is_file()):
                yield name.removeprefix(prefix), path

    @cached_property
    def all(self) -> dict[str, Image]:
        found = {BASE: self._base()}
        found |= {n: self._service(n, s or {}, found[BASE]) for n, s in self._services.items()}
        sites = {n: self._site(n, s) for n, s in self.spec["sites"].items()}
        return found | sites | {PAGES: self._pages(tuple(sites.values()))}

    @property
    def _services(self) -> dict[str, dict[str, Any]]:
        services: dict[str, dict[str, Any]] = self.spec["services"]
        return services

    @cached_property
    def _common(self) -> frozenset[str]:
        """每个服务都用到的第三方依赖。账号任务不是服务：它只是搭着用同一个基础层。"""
        names = [n for n in self._services if n != "accounts"]
        closures = [self._python.closure(f"atlas-{n}")[0] for n in names]
        return frozenset.intersection(*closures)

    def _base(self) -> Image:
        return Image(BASE, "docker/python/Dockerfile", {}, self._common)

    def _service(self, name: str, spec: dict[str, Any], base: Image) -> Image:
        package = f"atlas-{name}"
        third_party, ours = self._python.closure(package)
        files = {"build-constraints.txt": self.root / "docker/service/build-constraints.txt"}
        for ours_name in sorted(ours):
            directory = self._python.directory(ours_name)
            for at, path in self._under(directory):
                if at == "pyproject.toml" or at.startswith("src/"):
                    files[f"packages/{ours_name}/{at}"] = path
        args = {"NEEDS": spec.get("needs", "nothing"), "MODULE": f"atlas_{name}"}
        packages = third_party - self._common
        return Image(name, "docker/service/Dockerfile", files, packages, args, made_from=(base,))

    def _site(self, name: str, spec: dict[str, Any]) -> Image:
        third_party, directories = self._node.closure(spec["path"])
        files = {f"manifests/{f}": self.root / f for f in ("package.json", "pnpm-workspace.yaml")}
        for directory in sorted(directories):
            for at, path in self._under(directory):
                if at == "package.json":
                    files[f"manifests/{directory}/{at}"] = path
                if not _NOT_IN_SITE.search(at):
                    files[f"src/{directory}/{at}"] = path
        env = "".join(f"{k}={v}\n" for k, v in spec["env"].items())
        packages = third_party | {f"settings {self._node.settings}"}
        args = {"SITE": spec["path"]}
        return Image(name, "docker/site/Dockerfile", files, packages, args, {"site.env": env})

    def _pages(self, sites: tuple[Image, ...]) -> Image:
        files = {"nginx.conf": self.root / "docker/pages/nginx.conf"}
        return Image(PAGES, "docker/pages/Dockerfile", files, frozenset(), made_from=sites)

    def pick(self, names: list[str]) -> list[Image]:
        unknown = [n for n in names if n not in self.all]
        if unknown:
            raise SystemExit(f"清单里没有 {'、'.join(unknown)}；有：{' '.join(self.all)}")
        return [self.all[n] for n in names]

    def reference(self, image: Image) -> str:
        return f"{self.registry}/{image.repository}:{image.tag}"

    # ------------------------------------------------------------------ 构建

    def prepare(self, image: Image, target: Path) -> None:
        """把构建要用的文件备到 target。指纹里没有的一个都不放。
        锁文件除外：指纹里是它解析出来的依赖。"""
        target.mkdir(parents=True, exist_ok=True)
        if any(target.iterdir()):
            raise SystemExit(f"{target} 不是空的")
        shutil.copy(self.root / image.dockerfile, target / "Dockerfile")
        for at, path in image.files.items():
            (target / at).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target / at, follow_symlinks=False)
        for at, text in image.texts.items():
            (target / at).write_text(text, encoding="utf-8")
        if image.kind == "site":
            shutil.copy(self.root / "pnpm-lock.yaml", target / "manifests/pnpm-lock.yaml")
            return
        if image.kind == "pages":
            copies = [f"COPY --link --from={self.reference(s)} / /" for s in image.made_from]
            text = (target / "Dockerfile").read_text(encoding="utf-8")
            if text.count(SITES_GO_HERE) != 1:
                raise SystemExit(f"{image.dockerfile} 里要有一行 {SITES_GO_HERE}")
            text = text.replace(SITES_GO_HERE, "\n".join(copies))
            (target / "Dockerfile").write_text(text, encoding="utf-8")
            return
        (target / "requirements.txt").write_text(self._requirements(image), encoding="utf-8")

    def _requirements(self, image: Image) -> str:
        """第三方依赖的安装清单，带校验值。uv 导出的比指纹里的少（去掉了用不到的平台），不会多。"""
        owner = image.name if image.name != BASE else next(iter(self._services))
        command = ["uv", "export", "--frozen", "--quiet", "--no-dev", "--no-emit-workspace"]
        command += ["--no-header", "--no-annotate", "--package", f"atlas-{owner}"]
        text = subprocess.run(
            command, cwd=self.root, capture_output=True, text=True, check=True
        ).stdout
        wanted = {p.split("==")[0]: p for p in image.packages}
        kept = []
        for block in re.split(r"\n(?=\S)", text.strip()):
            match = re.match(r"([A-Za-z0-9._-]+)==([^\s;\\]+)", block)
            if match is None:
                raise SystemExit(f"看不懂 uv 导出的这一项：{block[:80]}")
            pin = f"{match[1]}=={match[2]}"
            if wanted.get(match[1]) == pin:
                kept.append(block)
            elif image.name != BASE and pin not in self._common:
                raise SystemExit(f"{image.name}：{pin} 不在指纹里")
        return "\n".join(kept) + "\n" if kept else ""

    def version(self) -> str:
        """写进镜像的版本号：日期加提交号。日志、指标里看到的就是它。"""
        out = subprocess.run(
            ["git", "show", "-s", "--format=%cd-%h", "--date=format:%Y%m%d"],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=True,
        )
        return out.stdout.strip()

    def build_args(self, image: Image) -> dict[str, str]:
        args = dict(image.args)
        if image.kind == "service":
            [base] = image.made_from
            args |= {"BASE": self.reference(base), "BUILD_VERSION": self.version()}
        return args

    def build_local(self, image: Image) -> None:
        reference = self.reference(image)
        found = subprocess.run(["docker", "image", "inspect", reference], capture_output=True)
        if found.returncode == 0:
            print(f"{reference} 已经有了")
        else:
            self._build(image, ["--tag", reference, "--load"])

    def publish(self, image: Image) -> None:
        """构建、推送、扫描、签名，最后才打标签：仓库里有这个标签，就说明这几步都过了。

        ★ 先按摘要推上去再扫，扫的、签的、部署的是同一份。没过的只留下一份没有标签、没有签名的，
          部署命令不认它。
        """
        repository = f"{self.registry}/{image.repository}"
        with tempfile.TemporaryDirectory(prefix="atlas-publish-") as folder:
            built = Path(folder) / "built.json"
            # 缓存放在同一个仓库的 cache 标签里：没变的层摘要不变，服务器就不用重新拉
            cache = f"type=registry,ref={repository}:cache"
            self._build(
                image,
                [
                    *("--platform", PLATFORM, "--provenance=false", "--sbom=false"),
                    *("--label", f"org.opencontainers.image.source={SOURCE}"),
                    *("--cache-from", cache),
                    *("--cache-to", f"{cache},mode=max,image-manifest=true,ignore-error=true"),
                    *("--output", f"type=image,name={repository},push-by-digest=true,push=true"),
                    *("--metadata-file", str(built)),
                ],
            )
            reference = f"{repository}@{json.loads(built.read_text())['containerimage.digest']}"
            scan(reference)
            sign(reference, Path(folder) / "parts.json")
        # --prefer-index=false：标签直接指向刚才那一份，不再包一层
        tag = ["docker", "buildx", "imagetools", "create", "--prefer-index=false", "--tag"]
        _run([*tag, self.reference(image), reference])
        print(f"发布了 {self.reference(image)}")

    def _build(self, image: Image, options: list[str]) -> None:
        with tempfile.TemporaryDirectory(prefix="atlas-image-") as folder:
            self.prepare(image, Path(folder))
            command = ["docker", "buildx", "build", *options]
            args = self.build_args(image)
            # Docker 认得这几个名字：只在构建时用，不进镜像，也不影响缓存
            if proxy := os.environ.get("BUILD_PROXY"):
                args |= dict.fromkeys(("HTTP_PROXY", "HTTPS_PROXY"), proxy)
            for key, value in args.items():
                command += ["--build-arg", f"{key}={value}"]
            _run([*command, folder])


# ── 扫描、签名 ──


def scan(reference: str) -> None:
    """有已知漏洞就停下。放行的写在 .trivyignore.yaml。

    严重的一律不行；高危的只拦已经有修好的版本的：还没修的（多半是系统包里我们用不到的工具）拦下来也做不了什么。
    """
    trivy = [tool("trivy"), "image", "--quiet", "--image-src", "remote", "--platform", PLATFORM]
    trivy += ["--scanners", "vuln", "--ignorefile", str(ROOT / ".trivyignore.yaml")]
    trivy += ["--exit-code", "1"]
    _run([*trivy, "--severity", "CRITICAL", reference])
    _run([*trivy, "--severity", "HIGH", "--ignore-unfixed", reference])


def sign(reference: str, parts: Path) -> None:
    """附上成分清单，签名。用流水线自己的身份签（不用保管私钥），部署命令验的就是这个身份。"""
    trivy = [tool("trivy"), "image", "--quiet", "--image-src", "remote", "--platform", PLATFORM]
    _run([*trivy, "--format", "cyclonedx", "--output", str(parts), reference])
    cosign = tool("cosign")
    _run([cosign, "sign", "--yes", reference])
    _run(
        [
            *(cosign, "attest", "--yes", "--type", "cyclonedx"),
            *("--predicate", str(parts), reference),
        ]
    )


def tool(name: str) -> str:
    """固定版本的命令行工具在哪；没有就下载、核对校验值（scripts/tool.sh）。"""
    return subprocess.run(
        [str(ROOT / "scripts/tool.sh"), name], stdout=subprocess.PIPE, text=True, check=True
    ).stdout.strip()


def _run(command: list[str]) -> None:
    if subprocess.run(command).returncode:
        raise SystemExit(f"没有成功：{' '.join(command[:4])} …，原因见上面")


# ── 镜像仓库 ──


class Registry:
    """问镜像仓库有没有某个标签。公开的镜像不用登录；GITHUB_TOKEN 给了就带上（流水线里）。"""

    _ACCEPT = ", ".join(
        f"application/vnd.{kind}+json"
        for kind in (
            "oci.image.index.v1",
            "oci.image.manifest.v1",
            "docker.distribution.manifest.list.v2",
            "docker.distribution.manifest.v2",
        )
    )

    def __init__(self, registry: str) -> None:
        self.host, _, self.owner = registry.partition("/")

    def digest(self, image: Image) -> str | None:
        """这个标签指向的内容；没有这个标签是 None。连不上、没权限直接报错，不能当成没有。"""
        path = f"{self.owner}/{image.repository}"
        try:
            token = self._token(path)
            request = urllib.request.Request(
                f"https://{self.host}/v2/{path}/manifests/{image.tag}",
                method="HEAD",
                headers={"Authorization": f"Bearer {token}", "Accept": self._ACCEPT},
            )
            with urllib.request.urlopen(request, timeout=30) as response:
                return str(response.headers["Docker-Content-Digest"])
        except urllib.error.HTTPError as exc:
            # 还没推过的包：GHCR 对匿名的请求连令牌都不给（403），登录了的给 404
            if exc.code == 404 or (exc.code in (401, 403) and "GITHUB_TOKEN" not in os.environ):
                return None
            raise

    def _token(self, path: str) -> str:
        url = f"https://{self.host}/token?service={self.host}&scope=repository:{path}:pull"
        request = urllib.request.Request(url)
        if secret := os.environ.get("GITHUB_TOKEN"):
            login = base64.b64encode(f"token:{secret}".encode()).decode()
            request.add_header("Authorization", f"Basic {login}")
        with urllib.request.urlopen(request, timeout=30) as response:
            return str(json.load(response)["token"])


def missing(images: Images) -> list[dict[str, str]]:
    registry = Registry(images.registry)
    where = images.registry
    return [
        {
            "name": image.name,
            "kind": image.kind,
            "repository": f"{where}/{image.repository}",
            "tag": image.tag,
        }
        for image in images.all.values()
        if registry.digest(image) is None
    ]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    commands.add_parser("missing")
    commands.add_parser("inputs").add_argument("name")
    context = commands.add_parser("context")
    context.add_argument("name")
    context.add_argument("directory", type=Path)
    build = commands.add_parser("build")
    build.add_argument("names", nargs="*")
    commands.add_parser("publish").add_argument("name")
    args = parser.parse_args(argv)

    images = Images()
    if args.command == "list":
        for image in images.all.values():
            print(images.reference(image))
    elif args.command == "missing":
        print(json.dumps(missing(images)))
    elif args.command == "inputs":
        print("\n".join(images.pick([args.name])[0].inputs))
    elif args.command == "context":
        image = images.pick([args.name])[0]
        images.prepare(image, args.directory)
        print(json.dumps(images.build_args(image)))
    elif args.command == "build":
        chosen = images.pick(args.names) if args.names else list(images.all.values())
        # 建在别的镜像上面的，先把那些建好
        for image in {i.name: i for c in chosen for i in (*c.made_from, c)}.values():
            images.build_local(image)
    elif args.command == "publish":
        images.publish(images.pick([args.name])[0])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
