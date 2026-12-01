-- dialect: snowflake
-- expect: CARTESIAN_JOIN
select o.order_id, c.region
from analytics.fct_orders o, analytics.dim_customer c
where o.order_date >= '2026-01-01'
