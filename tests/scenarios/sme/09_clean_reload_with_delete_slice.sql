-- dialect: snowflake
-- expect: clean
begin;
delete from analytics.daily_sales where sale_date = '2026-11-30';
insert into analytics.daily_sales
select sale_date, store_id, sum(amount) from raw.sales where sale_date = '2026-11-30' group by 1, 2;
commit;
