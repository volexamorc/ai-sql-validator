-- dialect: databricks
-- expect: clean
merge into gold.dim_account t
using (
    select account_id, owner, status, updated_at
    from (
        select *, row_number() over (partition by account_id order by updated_at desc) as rn
        from silver.accounts
    ) where rn = 1
) s
on t.account_id = s.account_id
when matched then update set t.owner = s.owner, t.status = s.status, t.updated_at = s.updated_at
when not matched then insert (account_id, owner, status, updated_at) values (s.account_id, s.owner, s.status, s.updated_at)
