-- dialect: databricks
-- expect: DIALECT_TOP,DIALECT_FUNC,PARSE_ERROR
select top 10 safe_cast(account_id as int) as account_id from silver.accounts
