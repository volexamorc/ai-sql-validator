-- dialect: databricks
-- expect: DESTRUCTIVE_STATEMENT
truncate table gold.snapshot_accounts;
insert into gold.snapshot_accounts select account_id, status from silver.accounts;
