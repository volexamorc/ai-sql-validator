-- dialect: bigquery
-- expect: LEFT_JOIN_FILTERED
select u.id, u.email, s.plan
from `acme-prod.app.users` u
left join `acme-prod.app.subscriptions` s on s.user_id = u.id
where s.plan = 'pro'
