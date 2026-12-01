-- dialect: bigquery
-- expect: DIALECT_FUNC,DIALECT_INTERVAL_STRING
select date(created_at) as day, count(*) as signups
from `acme-prod.app.users`
where created_at >= now() - interval '30 days'
group by 1
order by 1
