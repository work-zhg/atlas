"""BuiltinSites：常见站点的清单，随平台版本发布。

GitHub、GitLab.com 的主机公钥取自官方公布的（GitHub：https://api.github.com/meta 的 ssh_keys；
GitLab.com：docs.gitlab.com「GitLab.com settings › SSH known_hosts entries」，指纹已和文档核对）；
Gitee 没有公布完整公钥，取自 2026-12-05 从国内直连 ssh-keyscan 的结果。

★ 内置站点不连、不复查：官方换钥匙时随平台版本更新这里。
"""

from __future__ import annotations

from types import MappingProxyType

from .values import CodeHost, HostKeys, Site, SiteRef, SiteSource, SshEndpoint

__all__ = ["BuiltinSites"]

_GITHUB = SshEndpoint("github.com")
_GITLAB = SshEndpoint("gitlab.com")
_GITEE = SshEndpoint("gitee.com")

#: 名字（SiteRef.ref）→ 站点
_SITES: MappingProxyType[str, Site] = MappingProxyType(
    {
        "github": Site(
            ref=SiteRef(SiteSource.BUILTIN, "github"),
            name="GitHub",
            ssh=_GITHUB,
            http_hosts=("github.com", "api.github.com"),
            code_host=CodeHost.GITHUB,
            add_key_url="https://github.com/settings/ssh/new",
        ),
        "gitlab": Site(
            ref=SiteRef(SiteSource.BUILTIN, "gitlab"),
            name="GitLab.com",
            ssh=_GITLAB,
            http_hosts=("gitlab.com",),
            code_host=CodeHost.GITLAB,
            add_key_url="https://gitlab.com/-/user_settings/ssh_keys",
        ),
        "gitee": Site(
            ref=SiteRef(SiteSource.BUILTIN, "gitee"),
            name="Gitee",
            ssh=_GITEE,
            http_hosts=("gitee.com",),
            add_key_url="https://gitee.com/profile/sshkeys",
        ),
    }
)

_KEYS: dict[SshEndpoint, HostKeys] = {
    _GITHUB: HostKeys.of(
        _GITHUB,
        [
            "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl",
            "ecdsa-sha2-nistp256 AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYAAAAIbmlzdHAyNTYAAABBBEmKSENjQEez"
            "OmxkZMy7opKgwFB9nkt5YRrYMjNuG5N87uRgg6CLrbo5wAdT/y6v0mKV0U2w0WZ2YB/++Tpockg=",
            "ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABgQCj7ndNxQowgcQnjshcLrqPEiiphnt+VTTvDP6mHBL9j1aN"
            "UkY4Ue1gvwnGLVlOhGeYrnZaMgRK6+PKCUXaDbC7qtbW8gIkhL7aGCsOr/C56SJMy/BCZfxd1nWzAOxSDPgV"
            "smerOBYfNqltV9/hWCqBywINIR+5dIg6JTJ72pcEpEjcYgXkE2YEFXV1JHnsKgbLWNlhScqb2UmyRkQyytRL"
            "tL+38TGxkxCflmO+5Z8CSSNY7GidjMIZ7Q4zMjA2n1nGrlTDkzwDCsw+wqFPGQA179cnfGWOWRVruj16z6Xy"
            "vxvjJwbz0wQZ75XK5tKSb7FNyeIEs4TT4jk+S4dhPeAUC5y+bDYirYgM4GC7uEnztnZyaVWQ7B381AK4Qdrw"
            "t51ZqExKbQpTUNn+EjqoTwvqNj4kqx5QUCI0ThS/YkOxJCXmPUWZbhjpCg56i+2aB6CmK2JGhn57K5mj0MNd"
            "BXA4/WnwH6XoPWJzK5Nyu2zB3nAZp+S5hpQs+p1vN1/wsjk=",
        ],
    ),
    _GITLAB: HostKeys.of(
        _GITLAB,
        [
            "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAfuCHKVTjquxvt6CM6tdG4SLp1Btn/nOeHHE5UOzRdf",
            "ecdsa-sha2-nistp256 AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYAAAAIbmlzdHAyNTYAAABBBFSMqzJeV9rU"
            "zU4kWitGjeR4PWSa29SPqJ1fVkhtj3Hw9xjLVXVYrU9QlYWrOLXBpQ6KWjbjTDTdDkoohFzgbEY=",
            "ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABAQCsj2bNKTBSpIYDEGk9KxsGh3mySTRgMtXL583qmBpzeQ+j"
            "qCMRgBqB98u3z++J1sKlXHWfM9dyhSevkMwSbhoR8XIq/U0tCNyokEi/ueaBMCvbcTHhO7FcwzY92WK4Yt0a"
            "GROY5qX2UKSeOvuP4D6TPqKF1onrSzH9bx9XUf2lEdWT/ia1NEKjunUqu1xOB/StKDHMoX4/OKyIzuS0q/T1"
            "zOATthvasJFoPrAjkohTyaDUz2LN5JoH839hViyEG82yB+MjcFV5MU3N1l1QL3cVUCh93xSaua1N85qivl+s"
            "iMkPGbO5xR/En4iEY6K2XPASUEMaieWVNTRCtJ4S8H+9",
        ],
    ),
    _GITEE: HostKeys.of(
        _GITEE,
        [
            "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIEKxHSJ7084RmkJ4YdEi5tngynE8aZe2uEoVVsB/OvYN",
            "ecdsa-sha2-nistp256 AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYAAAAIbmlzdHAyNTYAAABBBMuEoYdx6to5"
            "oxR60IWj8uoe1aI0X1fKOHWOtLqTg1tsLT1iFwXV5JmFjU46EzeMBV/6EmI1uaRI6HiEPtPtJHE=",
            "ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABAQDMzG3r+88lWSDK9fyjcZmYsWGDBDmGoAasKMAmjoFloGt9"
            "HRQX2Qp4f9FY2XK/hsHYinvoh5Xytl9iaUNUWMfYR8q6VEMtOO87DgoAFcfKZHt0/nbAg9RoNTKYt6v8tPwY"
            "pr7N0JP/01nE4LFsNDnstr6H0bXSAzbKWCETLZfdPV4l2uSpRn3bU0ugoZ0aSKz5Dc/IloBfGCTvkSsxUydM"
            "Rd/Chpjt6VxncDbp+Fa6pzsseK8OQzrg6Fgc5783EN3EQqZ2skqyCwExtx95BJlfx1B3luZnWfpkwNDnrZRT"
            "/Qx0OrWqyf0q6f9uQr+UG1S8qDcUn3e/9onq3rwBri8/",
        ],
    ),
}


class BuiltinSites:
    """常见站点的清单。"""

    @staticmethod
    def all() -> list[Site]:
        return list(_SITES.values())

    @staticmethod
    def get(name: str) -> Site | None:
        """按名字（SiteRef.ref）取。"""
        return _SITES.get(name)

    @staticmethod
    def host_keys(endpoint: SshEndpoint) -> HostKeys | None:
        """是内置站点就给内置的主机公钥（coderepo 里接的 GitHub 组织也走 github.com:22）。"""
        return _KEYS.get(endpoint)
