-- One row per item line. Links to stg_orders via invoice_no = order_id.
with source as (
    select * from raw.items
),

cleaned as (
    select
        try_cast(invoice_no as integer)            as order_id,
        order_timestamp::timestamp                 as ordered_at,
        date_trunc('day', order_timestamp)::date   as order_date,
        date_trunc('month', order_timestamp)::date as order_month,

        trim(item_name)                            as item_name,
        trim(category)                             as category,
        try_cast(table_no as integer)              as table_no,
        server_name,

        coalesce(try_cast(price as double), 0)       as unit_price,
        coalesce(try_cast(qty as double), 0)         as quantity,
        coalesce(try_cast(sub_total as double), 0)   as sub_total,
        coalesce(try_cast(discount as double), 0)    as discount,
        coalesce(try_cast(tax as double), 0)         as tax,
        coalesce(try_cast(final_total as double), 0) as final_total
    from source
    where invoice_no is not null
      and item_name is not null
)

select * from cleaned
