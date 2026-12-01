-- dialect: snowflake
-- expect: clean
with
c1 as (
    select account_id, sum(amount) as amt_1, max(event_ts) as last_ts_1
    from analytics.events_1
    where event_date >= dateadd(day, -90, current_date())
    group by 1
),
c2 as (
    select account_id, sum(amount) as amt_2, max(event_ts) as last_ts_2
    from analytics.events_2
    where event_date >= dateadd(day, -90, current_date())
    group by 1
),
c3 as (
    select account_id, sum(amount) as amt_3, max(event_ts) as last_ts_3
    from analytics.events_3
    where event_date >= dateadd(day, -90, current_date())
    group by 1
),
c4 as (
    select account_id, sum(amount) as amt_4, max(event_ts) as last_ts_4
    from analytics.events_4
    where event_date >= dateadd(day, -90, current_date())
    group by 1
),
c5 as (
    select account_id, sum(amount) as amt_5, max(event_ts) as last_ts_5
    from analytics.events_5
    where event_date >= dateadd(day, -90, current_date())
    group by 1
),
c6 as (
    select account_id, sum(amount) as amt_6, max(event_ts) as last_ts_6
    from analytics.events_6
    where event_date >= dateadd(day, -90, current_date())
    group by 1
),
c7 as (
    select account_id, sum(amount) as amt_7, max(event_ts) as last_ts_7
    from analytics.events_7
    where event_date >= dateadd(day, -90, current_date())
    group by 1
),
c8 as (
    select account_id, sum(amount) as amt_8, max(event_ts) as last_ts_8
    from analytics.events_8
    where event_date >= dateadd(day, -90, current_date())
    group by 1
),
c9 as (
    select account_id, sum(amount) as amt_9, max(event_ts) as last_ts_9
    from analytics.events_9
    where event_date >= dateadd(day, -90, current_date())
    group by 1
),
c10 as (
    select account_id, sum(amount) as amt_10, max(event_ts) as last_ts_10
    from analytics.events_10
    where event_date >= dateadd(day, -90, current_date())
    group by 1
),
c11 as (
    select account_id, sum(amount) as amt_11, max(event_ts) as last_ts_11
    from analytics.events_11
    where event_date >= dateadd(day, -90, current_date())
    group by 1
),
c12 as (
    select account_id, sum(amount) as amt_12, max(event_ts) as last_ts_12
    from analytics.events_12
    where event_date >= dateadd(day, -90, current_date())
    group by 1
),
joined as (
    select c1.account_id, c1.amt_1, c2.amt_2, c3.amt_3, c4.amt_4, c5.amt_5, c6.amt_6
    from c1
    left join c2 using (account_id) left join c3 using (account_id) left join c4 using (account_id)
    left join c5 using (account_id) left join c6 using (account_id)
),
ranked as (
    select *, row_number() over (partition by account_id order by amt_1 desc) as rn from joined
)
select account_id, amt_1, amt_2, amt_3, amt_4, amt_5, amt_6 from ranked where rn = 1
