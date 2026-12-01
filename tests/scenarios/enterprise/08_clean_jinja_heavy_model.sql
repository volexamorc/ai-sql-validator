-- dialect: snowflake
-- expect: clean
{{ config(
    materialized='incremental',
    unique_key='surrogate_key',
    incremental_strategy='merge',
    cluster_by=['event_date'],
    on_schema_change='sync_all_columns'
) }}
with base as (
    select
        {{ dbt_utils.generate_surrogate_key(['account_id', 'event_ts']) }} as surrogate_key,
        account_id,
        event_ts,
        cast(event_ts as date) as event_date,
        amount
    from {{ ref('stg_billing_events') }}
    where event_ts >= '{{ var("start_date", "2024-01-01") }}'
    {% if is_incremental() %}
      and event_ts >= (select max(event_ts) from {{ this }}) - interval '2 days'
    {% endif %}
)
select surrogate_key, account_id, event_ts, event_date, amount from base
