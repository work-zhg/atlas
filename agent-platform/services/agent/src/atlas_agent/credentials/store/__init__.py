"""凭据 · 凭据库领域（c4-model/agent/credentials/code-credentials-store.html）。

凭据归谁、谁能管、原文怎么保管。五种类型、三种主体（租户的共享凭据、人、数字员工）共用一个聚合
Credential；每条占一个或几个「槽」，同一主体一个槽只能有一条，也是三级覆盖的依据。

    service.py     CredentialService（唯一入口）
    access.py      OwnerAccess：人管自己的；数字员工的归智能体所有者；共享的要 settings:manage
    repository.py  CredentialRepository：credential、credential_slot、credential_owner_setting、
                   credential_event
    values.py      CredentialOwner、CredentialInput、OpenCredential、领域事件与错误
"""
