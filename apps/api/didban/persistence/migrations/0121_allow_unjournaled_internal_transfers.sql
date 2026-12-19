-- D04 preserves the carrying value on both sides of an internal warehouse transfer.
-- Transfers have their own immutable paired movement evidence and need no GL entry.
-- Historical transfers with a journal link retain that link.
ALTER TABLE inventory_movements DROP CONSTRAINT inventory_movements_check4;
ALTER TABLE inventory_movements ADD CONSTRAINT inventory_movements_check4 CHECK (
    CASE
        WHEN ownership = 'consigned' OR movement_kind IN ('quarantine', 'release')
            THEN journal_id IS NULL
        WHEN movement_kind IN ('transfer_in', 'transfer_out')
            THEN TRUE
        ELSE journal_id IS NOT NULL
    END
);
