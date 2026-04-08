-- Per-table performance over the full dataset
with orders as (
    select * from {{ ref('stg_orders') }}
),

table_stats as (
    select
        table_no,
        count(*)                            as total_orders,
        round(sum(grand_total), 2)          as total_revenue,
        round(avg(grand_total), 2)          as avg_bill_value,
        round(min(grand_total), 2)          as min_bill,
        round(max(grand_total), 2)          as max_bill,
        count(distinct order_date)          as days_active,
        round(sum(grand_total) / nullif(count(distinct order_date), 0), 2) as avg_daily_revenue
    from orders
    where table_no is not null
    group by table_no
    order by total_revenue desc
)

select * from table_stats
