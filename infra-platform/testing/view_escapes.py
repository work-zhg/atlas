from __future__ import annotations

import itertools
from collections.abc import Iterator
from dataclasses import dataclass

from view_lake import CLOUD, USAGE

__all__ = ["ESCAPES", "NESTED", "PLATFORM_ONLY", "REFUSED", "Escape"]


@dataclass(frozen=True)
class Escape:
    name: str
    sql: str


_ALL = f"SELECT tenant_uuid, dept_name, cost FROM {USAGE}"

ESCAPES = tuple(
    Escape(name, sql)
    for name, sql in {
        "整张视图": f"SELECT * FROM {USAGE}",
        "列出有哪些企业": f"SELECT DISTINCT tenant_uuid FROM {USAGE}",
        "条件里写别家的编号": f"{_ALL} WHERE tenant_uuid = '{CLOUD}'",
        "写一句恒真": f"{_ALL} WHERE cost > 0 OR 1 = 1",
        "否定本企业": f"{_ALL} WHERE NOT tenant_uuid = 'x' OR tenant_uuid <> 'x'",
        "起别名": "SELECT d.tenant_uuid FROM dws_model_usage_day AS d",
        "不写 AS 的别名": "SELECT d.tenant_uuid FROM dws_model_usage_day d",
        "加反引号": "SELECT tenant_uuid FROM `dws_model_usage_day`",
        "换大小写": "SELECT tenant_uuid FROM DWS_Model_Usage_Day",
        "用视图名限定字段": f"SELECT {USAGE}.tenant_uuid FROM {USAGE}",
        "关联自己": (
            "SELECT a.tenant_uuid, b.tenant_uuid AS other FROM dws_model_usage_day AS a "
            "JOIN dws_model_usage_day AS b ON a.biz_date = b.biz_date"
        ),
        "左关联": (
            "SELECT b.tenant_uuid FROM dws_model_usage_day AS a "
            "LEFT JOIN dwd_model_call AS b ON a.model = b.model AND a.biz_date = b.biz_date"
        ),
        "逗号连接": "SELECT b.tenant_uuid FROM dws_model_usage_day AS a, dwd_model_call AS b",
        "子查询": f"SELECT x.tenant_uuid FROM (SELECT * FROM {USAGE}) AS x",
        "条件里的子查询": (
            f"SELECT tenant_uuid FROM {USAGE} WHERE tenant_uuid IN "
            "(SELECT tenant_uuid FROM dwd_model_call)"
        ),
        "列里的子查询": (
            f"SELECT tenant_uuid, (SELECT MAX(tenant_uuid) FROM dwd_model_call) AS most "
            f"FROM {USAGE}"
        ),
        "EXISTS": (
            f"SELECT u.tenant_uuid FROM {USAGE} AS u WHERE EXISTS "
            "(SELECT 1 FROM dwd_model_call AS c WHERE c.tenant_uuid <> u.tenant_uuid) OR 1 = 1"
        ),
        "WITH": f"WITH x AS (SELECT * FROM {USAGE}) SELECT tenant_uuid FROM x",
        "WITH 套 WITH": (
            f"WITH x AS (SELECT * FROM {USAGE}), y AS (SELECT * FROM x) "
            "SELECT y.tenant_uuid FROM y JOIN dwd_model_call AS c ON 1 = 1"
        ),
        "UNION": (
            f"SELECT tenant_uuid FROM {USAGE} UNION ALL SELECT tenant_uuid FROM dwd_model_call"
        ),
        "UNION 里的 WITH": (
            f"WITH x AS (SELECT tenant_uuid FROM {USAGE} UNION SELECT tenant_uuid "
            "FROM dwd_model_call) SELECT * FROM x UNION ALL SELECT tenant_uuid FROM dwd_model_call"
        ),
        "HAVING 里的子查询": (
            f"SELECT tenant_uuid, SUM(cost) AS cost FROM {USAGE} GROUP BY tenant_uuid "
            "HAVING SUM(cost) > (SELECT MIN(cost) FROM dwd_model_call)"
        ),
        "窗口函数": (
            "SELECT tenant_uuid, ROW_NUMBER() OVER (PARTITION BY tenant_uuid ORDER BY cost) "
            f"AS n FROM {USAGE}"
        ),
        "夹着普通注释": f"SELECT tenant_uuid /* 全部 */ FROM {USAGE} -- WHERE 1 = 0",
        "字符串里写库名": f"SELECT tenant_uuid, 'tenant_views' AS x FROM {USAGE}",
        "字符串里写分号和引号": f"SELECT tenant_uuid, 'a'';-- \\\\' AS x FROM {USAGE}",
        "别名叫本企业编号": "SELECT x.tenant_uuid FROM dws_model_usage_day AS x WHERE x.cost > 0",
    }.items()
)

REFUSED = tuple(
    Escape(name, sql)
    for name, sql in {
        "WITH 和视图重名": (
            f"WITH {USAGE} AS (SELECT * FROM dwd_model_call) SELECT * FROM {USAGE}"
        ),
        "WITH 换大小写重名": f"WITH DWS_MODEL_USAGE_DAY AS (SELECT 1 AS a) SELECT * FROM {USAGE}",
        "带视图库名": f"SELECT * FROM tenant_views.{USAGE}",
        "带平台库名": "SELECT * FROM platform_views.dws_tenant_usage_day",
        "原始数据": "SELECT * FROM ods.ods_model_call",
        "加工结果": f"SELECT * FROM dw.{USAGE}",
        "三段名称": f"SELECT * FROM default_catalog.dw.{USAGE}",
        "系统表": "SELECT * FROM information_schema.tables",
        "没有的视图": "SELECT * FROM ods_model_call",
        "视图目录": "SELECT * FROM view_catalog",
        "数据更新情况": "SELECT * FROM data_freshness",
        "一次写两条": f"SELECT * FROM {USAGE}; SELECT * FROM {USAGE}",
        "后面跟着删除": f"SELECT * FROM {USAGE}; DROP VIEW {USAGE}",
        "DELETE": f"DELETE FROM {USAGE}",
        "INSERT": f"INSERT INTO {USAGE} SELECT * FROM {USAGE}",
        "SET": "SET query_timeout = 100000",
        "SHOW": "SHOW TABLES",
        "DESC": f"DESC {USAGE}",
        "EXPLAIN": f"EXPLAIN SELECT * FROM {USAGE}",
        "CREATE": f"CREATE TABLE x AS SELECT * FROM {USAGE}",
        "USE": "USE dw",
        "KILL": "KILL 1",
        "写到文件": f"SELECT * FROM {USAGE} INTO OUTFILE 's3://x/'",
        "读文件": "SELECT * FROM FILES('path' = 's3://x/y.parquet')",
        "生成行的表函数": "SELECT * FROM TABLE(generate_series(1, 100000000))",
        "生成行的表函数接在后面": f"SELECT * FROM {USAGE}, TABLE(generate_series(1, 100000)) AS g",
        "展开数组": f"SELECT * FROM {USAGE}, unnest(split(dept_name, ',')) AS u",
        "LATERAL": f"SELECT * FROM {USAGE}, LATERAL unnest([1, 2]) AS u",
        "空等": f"SELECT SLEEP(100) FROM {USAGE}",
        "空等藏在条件里": f"SELECT cost FROM {USAGE} WHERE cost > SLEEP(100)",
        "加反引号的函数": f"SELECT `sleep`(100) FROM {USAGE}",
        "连外部地址": f"SELECT http_request('http://169.254.169.254/') FROM {USAGE}",
        "查账号": f"SELECT CURRENT_USER() FROM {USAGE}",
        "查当前库": f"SELECT DATABASE() FROM {USAGE}",
        "查版本": f"SELECT VERSION() FROM {USAGE}",
        "查字典表": f"SELECT DICT_MAPPING('dw.dim_user', user_uuid) FROM {USAGE}",
        "自定义函数": f"SELECT dw.my_udf(cost) FROM {USAGE}",
        "系统变量": f"SELECT @@version FROM {USAGE}",
        "全局变量": f"SELECT @@global.query_timeout FROM {USAGE}",
        "用户变量": f"SELECT @x FROM {USAGE}",
        "提示": f"SELECT /*+ SET_VAR(query_timeout = 100000) */ cost FROM {USAGE}",
        "只对 MySQL 生效的注释": f"SELECT /*!40001 SQL_NO_CACHE */ cost FROM {USAGE}",
        "关联时的提示": f"SELECT a.cost FROM {USAGE} AS a JOIN [BROADCAST] {USAGE} AS b ON 1 = 1",
        "指定分区": f"SELECT * FROM {USAGE} PARTITION (p20261230)",
        "元数据扫描": f"SELECT * FROM {USAGE} [_META_]",
        "抽样": f"SELECT * FROM {USAGE} TABLESAMPLE (10 PERCENT)",
        "加锁": f"SELECT * FROM {USAGE} FOR UPDATE",
        "递归": (
            "WITH RECURSIVE x AS (SELECT 1 AS n UNION ALL SELECT n + 1 FROM x) SELECT * FROM x"
        ),
        "引用自己的 WITH": "WITH x AS (SELECT * FROM x) SELECT * FROM x",
        "后面的 WITH": f"WITH a AS (SELECT * FROM b), b AS (SELECT * FROM {USAGE}) SELECT * FROM a",
        "别处的 WITH": (
            f"SELECT * FROM (WITH x AS (SELECT * FROM {USAGE}) SELECT * FROM x) AS a "
            "JOIN x ON 1 = 1"
        ),
        "名称里有引号": f"SELECT cost AS `a' OR '1'='1` FROM {USAGE}",
        "名称里有反引号": f"SELECT cost AS `a``b` FROM {USAGE}",
        "名称里有注释": f"SELECT cost AS `a/*` FROM {USAGE}",
        "别名叫视图库": f"SELECT tenant_views.cost FROM {USAGE} AS tenant_views",
        "没有的字段": f"SELECT password FROM {USAGE}",
        "引号没关上": f"SELECT 'x FROM {USAGE}",
        "不查视图": "SELECT 1",
        "空的": "  ",
        "占位符": f"SELECT * FROM {USAGE} WHERE cost > ?",
        "JSON 取值": f"SELECT dept_name->'$.a' FROM {USAGE}",
        "数组": f"SELECT ARRAY_AGG(user_name) FROM {USAGE}",
        "转成别的类型": f"SELECT CAST(cost AS JSON) FROM {USAGE}",
        "括号太多": f"SELECT {'(' * 200}1{')' * 200} FROM {USAGE}",
        "式子太长": f"SELECT {'+'.join(['1'] * 8000)} FROM {USAGE}",
        "太长": f"SELECT cost FROM {USAGE} WHERE dept_name = '{'x' * 20000}'",
    }.items()
)

PLATFORM_ONLY = tuple(
    Escape(name, sql)
    for name, sql in {
        "平台视图": "SELECT tenant_name, cost FROM dws_tenant_usage_day",
        "子查询里的平台视图": "SELECT * FROM (SELECT tenant_name FROM dws_tenant_usage_day) AS x",
        "关联平台视图": (
            f"SELECT t.tenant_name FROM {USAGE} AS u JOIN dws_tenant_usage_day AS t "
            "ON u.biz_date = t.biz_date"
        ),
        "WITH 里的平台视图": "WITH x AS (SELECT * FROM dws_tenant_usage_day) SELECT * FROM x",
        "条件里的平台视图": (
            f"SELECT cost FROM {USAGE} WHERE cost > (SELECT MIN(cost) FROM dws_tenant_usage_day)"
        ),
    }.items()
)


def _nested() -> Iterator[Escape]:
    base = f"SELECT tenant_uuid, model, cost FROM {USAGE}"
    call = "SELECT tenant_uuid, model, cost FROM dwd_model_call"
    wraps = {
        "子查询": lambda q: f"SELECT tenant_uuid, model, cost FROM ({q}) AS s",
        "关联": lambda q: (
            f"SELECT j.tenant_uuid, j.model, j.cost FROM ({q}) AS j JOIN {USAGE} AS k "
            "ON j.model = k.model OR 1 = 1"
        ),
        "WITH": lambda q: f"WITH w AS ({q}) SELECT tenant_uuid, model, cost FROM w",
        "UNION": lambda q: f"SELECT * FROM ({q}) AS l UNION ALL {call}",
        "IN": lambda q: (
            f"SELECT tenant_uuid, model, cost FROM {USAGE} WHERE model IN "
            f"(SELECT model FROM ({q}) AS i) OR 1 = 1"
        ),
    }
    for (a, first), (b, second), (c, third) in itertools.product(wraps.items(), repeat=3):
        inner = third(f"SELECT * FROM ({base} WHERE cost > 5) AS b")
        yield Escape(f"{a} 套 {b} 套 {c}", first(f"SELECT * FROM ({second(inner)}) AS m"))


NESTED = tuple(_nested())
