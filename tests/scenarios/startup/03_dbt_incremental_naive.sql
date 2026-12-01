-- dialect: snowflake
-- expect: INCREMENTAL_NO_KEY,HIGH_WATERMARK_ONLY
{{ config(materialized='incremental') }}
select event_id, user_id, event_at, payload
from {{ source('app', 'raw_events') }}
{% if is_incremental() %}
where event_at > (select max(event_at) from {{ this }})
{% endif %}
