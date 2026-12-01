-- dialect: databricks
-- expect: clean
insert overwrite table gold.daily_events partition (event_date)
select user_id, event_type, count(*) as n, event_date
from silver.events
where event_date >= date_sub(current_date(), 3)
group by user_id, event_type, event_date
