-- dialect: bigquery
-- expect: clean
select e.event_id, item.sku, item.qty
from `acme-prod.app.events` e, unnest(e.items) as item
where e.event_date >= date_sub(current_date(), interval 7 day)
qualify row_number() over (partition by e.event_id order by e.ingested_at desc) = 1
