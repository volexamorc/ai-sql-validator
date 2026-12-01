-- dialect: bigquery
-- expect: DIALECT_ILIKE,DIALECT_CAST_OPERATOR
select id::int as user_id, email
from `acme-prod.app.users`
where email ilike '%@gmail.com'
