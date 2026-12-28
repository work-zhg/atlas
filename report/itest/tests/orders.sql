CREATE EXTENSION pg_stat_statements;

CREATE TABLE orders (
  order_id bigint PRIMARY KEY,
  order_date date NOT NULL,
  region text NOT NULL,
  category text NOT NULL,
  customer text NOT NULL,
  quantity integer NOT NULL,
  amount numeric(12, 2) NOT NULL
);
COMMENT ON TABLE orders IS '订单';
COMMENT ON COLUMN orders.order_date IS '下单日期';
COMMENT ON COLUMN orders.region IS '大区';
COMMENT ON COLUMN orders.category IS '品类';
COMMENT ON COLUMN orders.customer IS '客户';
COMMENT ON COLUMN orders.quantity IS '件数';
COMMENT ON COLUMN orders.amount IS '金额';
INSERT INTO orders
SELECT n,
  current_date - (n % 60)::integer - 1,
  (ARRAY['华东', '华南', '华北', '西部'])[(n / 60) % 4 + 1],
  (ARRAY['手机', '电脑', '家电', '服饰', '食品', '图书', '家居', '玩具', '运动'])[(n / 240) % 9 + 1],
  '客户' || lpad((n % 200)::text, 3, '0'),
  n % 5 + 1,
  (n % 97) * 10 + 5
FROM generate_series(1, 10000) AS n;

CREATE VIEW slow_orders AS
WITH pause AS MATERIALIZED (SELECT pg_sleep(60))
SELECT o.* FROM orders o CROSS JOIN pause;
COMMENT ON VIEW slow_orders IS '慢表';

CREATE VIEW second_orders AS
WITH pause AS MATERIALIZED (SELECT pg_sleep(1))
SELECT o.* FROM orders o CROSS JOIN pause;
COMMENT ON VIEW second_orders IS '一秒表';

CREATE VIEW half_orders AS
WITH pause AS MATERIALIZED (SELECT pg_sleep(0.5))
SELECT o.* FROM orders o CROSS JOIN pause;
COMMENT ON VIEW half_orders IS '半秒表';

CREATE TABLE wide (
  day date NOT NULL,
  shop text NOT NULL,
  channel text NOT NULL,
  visits integer NOT NULL,
  sales numeric(12, 2) NOT NULL
);
COMMENT ON TABLE wide IS '多列表';
COMMENT ON COLUMN wide.day IS '日期';
COMMENT ON COLUMN wide.shop IS '门店';
COMMENT ON COLUMN wide.channel IS '渠道';
COMMENT ON COLUMN wide.visits IS '到店人数';
COMMENT ON COLUMN wide.sales IS '销售额';
INSERT INTO wide
SELECT current_date - (n % 30)::integer - 1,
  '门店' || (n % 5 + 1),
  (ARRAY['线上', '线下'])[n % 2 + 1],
  n % 50,
  n * 2
FROM generate_series(1, 300) AS n;

GRANT CONNECT ON DATABASE itest TO reader, writer;
GRANT USAGE ON SCHEMA public TO reader, writer;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO reader, writer;
GRANT INSERT, UPDATE, DELETE ON orders TO writer;
