{{ config(tags=['ai']) }}

-- Daily rollup of the AI layer's own health: pass rate, latency, cost, per
-- feature and per source (live app traffic vs. the golden-set eval run).
select
    date_trunc('day', event_ts) as event_date,
    feature,
    source,
    count(*)                                  as events,
    count_if(succeeded)                       as succeeded_events,
    count_if(not succeeded)                   as failed_events,
    round(avg(iff(passed, 1, 0)), 3)          as pass_rate,
    round(avg(judge_score), 2)                as avg_judge_score,
    round(avg(latency_ms), 1)                 as avg_latency_ms,
    round(sum(estimated_cost_usd), 4)         as total_cost_usd
from {{ source('ai', 'llm_events') }}
group by 1, 2, 3
