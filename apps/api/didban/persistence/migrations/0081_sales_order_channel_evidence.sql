ALTER TABLE trade_orders
    ADD COLUMN sales_channel_id uuid,
    ADD COLUMN sales_channel_kind varchar(20)
        GENERATED ALWAYS AS ('sales_channel'::varchar) STORED,
    ADD COLUMN sales_channel_name varchar(200),
    ADD CONSTRAINT trade_orders_sales_channel_scope
        CHECK (
            (sales_channel_id IS NULL AND sales_channel_name IS NULL)
            OR (kind = 'sale' AND sales_channel_id IS NOT NULL AND sales_channel_name IS NOT NULL
                AND length(btrim(sales_channel_name)) > 0)
        ),
    ADD CONSTRAINT trade_orders_sales_channel_reference
        FOREIGN KEY (company_id, sales_channel_id, sales_channel_kind)
        REFERENCES master_data_records (company_id, id, kind);
