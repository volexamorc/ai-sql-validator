-- dialect: snowflake
-- expect: clean
select
    d.date_day,
    s.region,
    sum(f.amount) as revenue,
    sum(f.amount) / nullif(count(distinct f.order_id), 0) as avg_order_value
from analytics.dim_date d
left join analytics.fct_orders f on f.order_date = d.date_day and f.status = 'Completed'
left join analytics.dim_store s on s.store_id = f.store_id
where d.date_day >= dateadd(day, -30, current_date())
group by 1, 2
