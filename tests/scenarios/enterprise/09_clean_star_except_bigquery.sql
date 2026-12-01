-- dialect: bigquery
-- expect: clean
select * except (ssn, dob) from `corp-prod.hr.employees` where active
