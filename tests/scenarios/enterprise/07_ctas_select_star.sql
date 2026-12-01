-- dialect: snowflake
-- expect: SELECT_STAR_INTO_TABLE
create or replace table mart.customer_360 as
select * from raw.customers c join raw.addresses a on a.customer_id = c.customer_id
