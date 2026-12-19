-- Preserve the scanned barcode and exact unit conversion alongside the immutable base quantity.
ALTER TABLE trade_order_lines ADD COLUMN quantity_evidence jsonb;
ALTER TABLE trade_order_lines ADD CONSTRAINT trade_order_quantity_evidence_check CHECK (
    quantity_evidence IS NULL OR (
        jsonb_typeof(quantity_evidence) = 'object'
        AND quantity_evidence ?& ARRAY['unit', 'quantity', 'base_unit', 'base_quantity_per_unit', 'profile_version', 'barcode']
        AND (quantity_evidence->>'quantity')::numeric > 0
        AND (quantity_evidence->>'base_quantity_per_unit')::numeric > 0
        AND quantity = (quantity_evidence->>'quantity')::numeric * (quantity_evidence->>'base_quantity_per_unit')::numeric
    )
);
