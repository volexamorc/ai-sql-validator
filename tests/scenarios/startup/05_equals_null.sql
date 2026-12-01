-- dialect: bigquery
-- expect: NULL_COMPARE
select id from `acme-prod.app.users` where churned_at = null
