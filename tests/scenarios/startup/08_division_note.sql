-- dialect: bigquery
-- expect: DIVISION_BY_ZERO
select campaign_id, spend / conversions as cost_per_conversion
from `acme-prod.marketing.daily`
