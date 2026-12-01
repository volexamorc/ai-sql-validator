-- dialect: bigquery
-- expect: clean
{{ config(materialized='view') }}
with source as (
    select * from {{ source('stripe', 'charges') }}
),
renamed as (
    select
        id as charge_id,
        customer as customer_id,
        amount / 100.0 as amount_usd,
        lower(status) as status,
        created as created_at
    from source
)
select * from renamed
