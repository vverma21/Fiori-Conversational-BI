-- One row per invoice/order. Extracts table number from "Dine In (3)" format.
with source as (
    select * from raw.orders
),

cleaned as (
    select
        order_no::integer                                           as order_id,
        -- created_at set directly by pandas in load_to_duckdb.py (both sources)
        created_at::timestamp                                       as ordered_at,
        date_trunc('day',  created_at)::date                       as order_date,
        date_trunc('month', created_at)::date                      as order_month,

        -- extract table number from "Dine In (3)" or "Dine In (10)"
        try_cast(
            regexp_extract(order_type, '\((\d+)\)', 1)
        as integer)                                                 as table_no,

        order_type,
        sub_order_type,
        items,

        coalesce(my_amount_inr, 0)::double         as base_amount,
        coalesce(total_discount_inr, 0)::double    as discount,
        coalesce(total_tax_inr, 0)::double         as tax,
        coalesce(round_off_inr, 0)::double         as round_off,
        coalesce(grand_total_inr, 0)::double       as grand_total,
        coalesce(delivery_charge_inr, 0)::double   as delivery_charge,

        payment_type,
        status
    from source
    where created_at is not null
      and order_no is not null
      and grand_total_inr > 0
)

select * from cleaned
