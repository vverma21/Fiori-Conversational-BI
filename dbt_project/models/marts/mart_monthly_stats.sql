-- Monthly aggregates: orders, revenue, avg bill value, items sold
with orders as (
    select * from {{ ref('stg_orders') }}
),

monthly as (
    select
        order_month,
        strftime(order_month, '%b %Y')              as month_label,
        count(*)                                    as order_count,
        round(sum(grand_total), 2)                  as total_revenue,
        round(avg(grand_total), 2)                  as avg_bill_value,
        round(min(grand_total), 2)                  as min_bill,
        round(max(grand_total), 2)                  as max_bill,
        count(distinct table_no)                    as active_tables,
        round(sum(discount), 2)                     as total_discount,
        round(sum(tax), 2)                          as total_tax
    from orders
    group by order_month
    order by order_month
)

select * from monthly
