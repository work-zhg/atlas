"""调用记录的月分区改由数据库函数建、删

Revision ID: m0008
Revises: m0007
Create Date: 2026-12-23

平时跑服务的账号只能读写数据，不能建表删表（infra-platform/accounts）。月分区是运行中唯一要建表的地方，
由属主的两个函数代劳，函数只会做这一件事：

    gw_call_partitions_ensure(从哪个月, 几个月)    建分区，有了就跳过
    gw_call_partitions_drop(截止月)                删掉截止月之前的分区，返回删了哪些；本月的删不掉
"""

from __future__ import annotations

from alembic import op

revision = "m0008"
down_revision = "m0007"
branch_labels = None
depends_on = None

# ★ SECURITY DEFINER：以函数属主的身份跑。search_path 写死，调用的人改不了它去找别处的同名表
_ENSURE = """
CREATE FUNCTION gw_call_partitions_ensure(p_from date, p_months int) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  first_day date;
BEGIN
  FOR i IN 0 .. least(p_months, 12) - 1 LOOP
    first_day := date_trunc('month', p_from::timestamp) + make_interval(months => i);
    EXECUTE format(
      'CREATE TABLE IF NOT EXISTS %I PARTITION OF gw_model_call FOR VALUES FROM (%L) TO (%L)',
      'gw_model_call_' || to_char(first_day, 'YYYYMM'),
      to_char(first_day, 'YYYY-MM-DD') || ' 00:00:00+00',
      to_char(first_day + interval '1 month', 'YYYY-MM-DD') || ' 00:00:00+00');
  END LOOP;
END $$
"""

_DROP = """
CREATE FUNCTION gw_call_partitions_drop(p_before date) RETURNS SETOF text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  part text;
  cutoff text := to_char(least(p_before, (now() AT TIME ZONE 'UTC')::date), 'YYYYMM');
BEGIN
  FOR part IN
    SELECT c.relname FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid
    WHERE i.inhparent = 'gw_model_call'::regclass AND c.relname ~ '^gw_model_call_[0-9]{6}$'
      AND right(c.relname, 6) < cutoff
    ORDER BY c.relname
  LOOP
    EXECUTE format('DROP TABLE %I', part);
    RETURN NEXT part;
  END LOOP;
END $$
"""


def upgrade() -> None:
    op.execute(_ENSURE)
    op.execute(_DROP)


def downgrade() -> None:
    op.execute("DROP FUNCTION gw_call_partitions_drop(date)")
    op.execute("DROP FUNCTION gw_call_partitions_ensure(date, int)")
