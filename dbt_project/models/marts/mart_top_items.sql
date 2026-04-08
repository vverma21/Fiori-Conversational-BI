-- Item-level performance: best sellers by revenue and quantity
with items as (
    select * from {{ ref('stg_items') }}
),

item_stats as (
    select
        item_name,
        category,
        count(*)                            as times_ordered,
        round(sum(quantity), 0)             as total_qty,
        round(sum(sub_total), 2)            as total_revenue,
        round(avg(unit_price), 2)           as avg_price,
        round(sum(discount), 2)             as total_discount,
        round(sum(tax), 2)                  as total_tax
    from items
    where item_name is not null and item_name != ''
    group by item_name, category
    order by total_revenue desc
)

select * from item_stats
