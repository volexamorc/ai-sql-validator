-- dialect: snowflake
-- expect: NON_IDEMPOTENT_INSERT
insert into analytics.daily_sales
select sale_date, store_id, sum(amount) as revenue
from raw.sales
where sale_date = current_date() - 1
group by 1, 2;
