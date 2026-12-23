"""账号管理：每个服务只有自己的钥匙。

    settings.py   清单：哪个服务用哪个库、连接上限、能碰哪些 Redis 键
    postgres.py   一个库的账号和权限：属主 / 迁移 / 运行 a、b / 抽数
    redis.py      Redis 的账号和权限
    vault.py      口令写到哪：每个服务自己的 K8s Secret
    manager.py    照清单核对、换口令
    __main__.py   命令行，部署时由 K8s 任务跑（deploy/local/14-accounts.yaml）

★ 只有它用得到数据库和 Redis 的管理员口令；各服务只拿到自己的账号。
"""
