"""对各托管平台的适配器（CodeHost 的实现）：唯一的扩展点。加一个平台只加一个实现和一个 HostKind。"""

from .base import HealthReport, HttpHost
from .gitea import GiteaHost
from .github import GitHubHost, GitHubTokenCache, github_org
from .gitlab import GITLAB_LEVELS, GitLabHost

__all__ = [
    "GITLAB_LEVELS",
    "GitHubHost",
    "GitHubTokenCache",
    "GitLabHost",
    "GiteaHost",
    "HealthReport",
    "HttpHost",
    "github_org",
]
