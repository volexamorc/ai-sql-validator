-- dialect: snowflake
-- expect: clean
merge into analytics.dim_customer t
using (
    select customer_id, email, updated_at
    from staging.customers
    qualify row_number() over (partition by customer_id order by updated_at desc) = 1
) s on t.customer_id = s.customer_id
when matched and s.updated_at > t.updated_at then update set t.email = s.email, t.updated_at = s.updated_at
when not matched then insert (customer_id, email, updated_at) values (s.customer_id, s.email, s.updated_at);
