"""凭据 · 网站与主机信任领域（c4-model/agent/credentials/code-credentials-sites.html）。

凭据能选哪些网站、SSH 连这些网站时认哪把主机公钥。用户不用核对指纹：常见站点内置官方公布的主机公钥，
其他网站第一次在租户里用到时取一次记住，每天复查，变了才提示。

    service.py   SiteCatalog（入口）、HostTrustRepository、RepoInstanceSource（扩展点）、
                 recheck_hosts
    builtin.py   BuiltinSites：GitHub、GitLab.com、Gitee
    scanner.py   HostKeyScanner：只握手不登录；用户填的地址只连公网
    values.py    Site、SshEndpoint、HostKeys、RepoInstance 与几种错误
"""
