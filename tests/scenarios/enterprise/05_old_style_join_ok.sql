-- dialect: snowflake
-- expect: clean
select o.order_id, c.region
from analytics.fct_orders o, analytics.dim_customer c
where o.customer_id = c.customer_id and o.order_date >= '2026-01-01'
