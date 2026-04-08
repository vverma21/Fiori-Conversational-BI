-- Daily aggregates — used for forecasting current month
with orders as (
    select * from {{ ref('stg_orders') }}
),

daily as (
    select
        order_date,
        order_month,
        strftime(order_date, '%d %b %Y')            as date_label,
        count(*)                                    as order_count,
        round(sum(grand_total), 2)                  as daily_revenue,
        round(avg(grand_total), 2)                  as avg_bill_value,
        count(distinct table_no)                    as active_tables
    from orders
    group by order_date, order_month
    order by order_date
)

select * from daily
