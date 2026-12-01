-- dialect: snowflake
-- expect: MERGE_SOURCE_UNIQUENESS
merge into analytics.dim_customer t
using staging.customers s on t.customer_id = s.customer_id
when matched then update set t.email = s.email, t.updated_at = s.updated_at
when not matched then insert (customer_id, email, updated_at) values (s.customer_id, s.email, s.updated_at);
