insert into analytics.daily_revenue
select o.order_date, sum(o.amount) as revenue
from raw.orders o
join raw.order_items i on i.order_id = o.id
where o.status = 'completed'
group by 1
