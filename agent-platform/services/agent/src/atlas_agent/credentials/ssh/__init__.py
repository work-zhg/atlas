"""凭据 · SSH 密钥领域（c4-model/agent/credentials/code-credentials-ssh-key.html）。

    values.py      CredentialOwner、SshEndpoint、HostKeys、KeyPair、SshMaterial 与几种错误
    keys.py        KeyPairGenerator（ed25519）、HostKeyScanner（ssh-keyscan，只握手不登录）
    repository.py  SshKeyRepository：ssh_key、ssh_key_event
    service.py     SshKeyService（入口）、OwnerAccess（谁能管）

整体设计见 c4-model/agent/credentials/design-credentials.html。
"""
