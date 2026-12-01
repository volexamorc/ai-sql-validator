-- dialect: snowflake
-- expect: DIALECT_STAR_EXCEPT
select * except (ssn) from hr.employees
