-- dialect: snowflake
-- expect: NOT_IN_SUBQUERY
select customer_id from analytics.dim_customer
where customer_id not in (select customer_id from analytics.churned)
