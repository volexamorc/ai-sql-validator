-- dialect: snowflake
-- expect: DIALECT_FUNC
select order_id, safe_divide(revenue, units) as unit_price, safe_cast(zip as number) as zip_n
from analytics.fct_orders
