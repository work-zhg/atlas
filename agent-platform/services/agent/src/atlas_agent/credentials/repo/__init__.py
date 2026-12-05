"""凭据 · 代码仓库账号领域（c4-model/agent/credentials/code-credentials-repo.html）。

Atlas 这一侧怎么和代码仓库（coderepo）打交道：显示主体在各实例上的账号、为数字员工建账号、
把 SSH 公钥登记到账号上并记住实例返回的公钥 id。账号和项目权限归 coderepo，私钥归 Atlas。"""

from .client import CodeRepoClient, CodeRepoRejected, CodeRepoUnavailable, RepoAccount, RepoInstance
from .service import RepoAccounts, RepoNotConnected, make_client, sweep_pending

__all__ = [
    "CodeRepoClient",
    "CodeRepoRejected",
    "CodeRepoUnavailable",
    "RepoAccount",
    "RepoAccounts",
    "RepoInstance",
    "RepoNotConnected",
    "make_client",
    "sweep_pending",
]
