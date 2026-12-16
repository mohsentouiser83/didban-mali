-- Shared inventory ledger. Every stock effect is one posted movement with an exact
-- quantity and whole-rial value. Inbound owned movements open FIFO cost layers;
-- outbound movements consume them. Balances are maintained per stock position.
-- Existing purchase receipt layers and sales dispatch allocations are backfilled
-- in today's FIFO order and verified exactly. The old tables are kept unchanged.

-- Item inventory profile. Append-only: the current profile is the highest version,
-- and each movement records the version it was posted under.
CREATE TABLE inventory_item_profiles (
    company_id uuid NOT NULL,
    item_id uuid NOT NULL,
    version integer NOT NULL CHECK (version >= 1),
    item_kind varchar(20) GENERATED ALWAYS AS ('item'::varchar) STORED,
    base_unit varchar(40) NOT NULL CHECK (length(btrim(base_unit)) > 0),
    quantity_scale smallint NOT NULL CHECK (quantity_scale BETWEEN 0 AND 6),
    valuation_method varchar(10) NOT NULL DEFAULT 'fifo' CHECK (valuation_method = 'fifo'),
    tracks_lots boolean NOT NULL DEFAULT false,
    valuation_start_date date NOT NULL,
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, item_id, version),
    FOREIGN KEY (company_id, item_id, item_kind) REFERENCES master_data_records (company_id, id, kind)
);

CREATE TABLE inventory_unit_conversions (
    company_id uuid NOT NULL,
    item_id uuid NOT NULL,
    unit varchar(40) NOT NULL CHECK (length(btrim(unit)) > 0),
    item_kind varchar(20) GENERATED ALWAYS AS ('item'::varchar) STORED,
    base_quantity numeric NOT NULL
        CHECK (base_quantity > 0 AND base_quantity < 1e18 AND scale(base_quantity) <= 6),
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, item_id, unit),
    FOREIGN KEY (company_id, item_id, item_kind) REFERENCES master_data_records (company_id, id, kind)
);

CREATE TABLE inventory_item_barcodes (
    company_id uuid NOT NULL,
    barcode varchar(64) NOT NULL CHECK (length(btrim(barcode)) > 0 AND barcode = btrim(barcode)),
    item_id uuid NOT NULL,
    unit varchar(40),
    item_kind varchar(20) GENERATED ALWAYS AS ('item'::varchar) STORED,
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (company_id, barcode),
    FOREIGN KEY (company_id, item_id, item_kind) REFERENCES master_data_records (company_id, id, kind),
    FOREIGN KEY (company_id, item_id, unit) REFERENCES inventory_unit_conversions (company_id, item_id, unit)
);

CREATE INDEX inventory_item_barcodes_item ON inventory_item_barcodes (company_id, item_id);

CREATE TABLE inventory_lots (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies (id),
    item_id uuid NOT NULL,
    item_kind varchar(20) GENERATED ALWAYS AS ('item'::varchar) STORED,
    lot_code varchar(60) NOT NULL CHECK (length(btrim(lot_code)) > 0),
    expires_on date,
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, id, item_id),
    UNIQUE (company_id, item_id, lot_code),
    FOREIGN KEY (company_id, item_id, item_kind) REFERENCES master_data_records (company_id, id, kind)
);

-- One posting order per company. FIFO ties on the same date break on this sequence.
CREATE TABLE inventory_posting_counters (
    company_id uuid PRIMARY KEY REFERENCES companies (id),
    last_sequence bigint NOT NULL CHECK (last_sequence >= 0)
);

CREATE TABLE inventory_movements (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies (id),
    posting_sequence bigint NOT NULL CHECK (posting_sequence > 0),
    movement_kind varchar(20) NOT NULL CHECK (movement_kind IN (
        'opening', 'purchase_receipt', 'purchase_return', 'sales_issue', 'sales_return',
        'transfer_out', 'transfer_in', 'adjustment_in', 'adjustment_out', 'quarantine', 'release'
    )),
    direction varchar(3) NOT NULL CHECK (direction IN ('in', 'out')),
    item_id uuid NOT NULL,
    item_kind varchar(20) GENERATED ALWAYS AS ('item'::varchar) STORED,
    profile_version integer NOT NULL,
    warehouse_id uuid NOT NULL,
    warehouse_kind varchar(20) GENERATED ALWAYS AS ('warehouse'::varchar) STORED,
    branch_id uuid,
    lot_id uuid,
    stock_state varchar(12) NOT NULL DEFAULT 'available'
        CHECK (stock_state IN ('available', 'quarantined')),
    ownership varchar(10) NOT NULL DEFAULT 'owned' CHECK (ownership IN ('owned', 'consigned')),
    owner_id uuid,
    owner_kind varchar(20) GENERATED ALWAYS AS ('counterparty'::varchar) STORED,
    document_date date NOT NULL,
    quantity numeric NOT NULL CHECK (quantity > 0 AND quantity < 1e18 AND scale(quantity) <= 6),
    value_irr numeric NOT NULL CHECK (value_irr >= 0 AND value_irr < 1e24 AND scale(value_irr) = 0),
    source_kind varchar(30) NOT NULL CHECK (length(btrim(source_kind)) > 0),
    source_document_id uuid NOT NULL,
    source_line_id uuid NOT NULL,
    journal_id uuid,
    counterpart_movement_id uuid,
    reverses_movement_id uuid,
    posted_by uuid NOT NULL REFERENCES users (id),
    posted_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, id, direction, item_id, warehouse_id),
    UNIQUE (company_id, posting_sequence),
    UNIQUE (company_id, id, posting_sequence),
    UNIQUE (company_id, source_kind, source_line_id, direction),
    CONSTRAINT inventory_movement_reversed_once UNIQUE (company_id, reverses_movement_id),
    FOREIGN KEY (company_id, item_id, item_kind) REFERENCES master_data_records (company_id, id, kind),
    FOREIGN KEY (company_id, warehouse_id, warehouse_kind)
        REFERENCES master_data_records (company_id, id, kind),
    FOREIGN KEY (company_id, owner_id, owner_kind) REFERENCES master_data_records (company_id, id, kind),
    FOREIGN KEY (company_id, item_id, profile_version)
        REFERENCES inventory_item_profiles (company_id, item_id, version),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id),
    FOREIGN KEY (company_id, lot_id, item_id) REFERENCES inventory_lots (company_id, id, item_id),
    FOREIGN KEY (company_id, journal_id) REFERENCES journals (company_id, id),
    FOREIGN KEY (company_id, counterpart_movement_id) REFERENCES inventory_movements (company_id, id),
    FOREIGN KEY (company_id, reverses_movement_id) REFERENCES inventory_movements (company_id, id),
    CHECK (
        (movement_kind IN ('opening', 'purchase_receipt', 'sales_return', 'transfer_in', 'adjustment_in')
            AND direction = 'in')
        OR (movement_kind IN ('purchase_return', 'sales_issue', 'transfer_out', 'adjustment_out')
            AND direction = 'out')
        OR movement_kind IN ('quarantine', 'release')
    ),
    -- Paired movements: the inbound side names its outbound counterpart.
    CHECK ((counterpart_movement_id IS NOT NULL)
        = (direction = 'in' AND movement_kind IN ('transfer_in', 'quarantine', 'release'))),
    CHECK ((owner_id IS NOT NULL) = (ownership = 'consigned')),
    CHECK (ownership = 'owned' OR value_irr = 0),
    -- Consigned stock and state changes move no ledger value; every other movement has a journal.
    CHECK ((journal_id IS NULL) = (ownership = 'consigned' OR movement_kind IN ('quarantine', 'release'))),
    CHECK (reverses_movement_id IS NULL OR reverses_movement_id <> id),
    CHECK (counterpart_movement_id IS NULL OR counterpart_movement_id <> id)
);

CREATE INDEX inventory_movements_position
    ON inventory_movements (company_id, item_id, warehouse_id, document_date, posting_sequence);
CREATE INDEX inventory_movements_journal
    ON inventory_movements (company_id, journal_id) WHERE journal_id IS NOT NULL;
CREATE INDEX inventory_movements_source
    ON inventory_movements (company_id, source_kind, source_document_id);

-- A cost layer is opened only by an inbound owned movement.
CREATE TABLE inventory_cost_layers (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL,
    movement_id uuid NOT NULL,
    direction varchar(3) GENERATED ALWAYS AS ('in'::varchar) STORED,
    item_id uuid NOT NULL,
    warehouse_id uuid NOT NULL,
    branch_id uuid,
    lot_id uuid,
    stock_state varchar(12) NOT NULL CHECK (stock_state IN ('available', 'quarantined')),
    received_on date NOT NULL,
    posting_sequence bigint NOT NULL CHECK (posting_sequence > 0),
    quantity numeric NOT NULL CHECK (quantity > 0 AND quantity < 1e18 AND scale(quantity) <= 6),
    value_irr numeric NOT NULL CHECK (value_irr >= 0 AND value_irr < 1e24 AND scale(value_irr) = 0),
    origin_layer_id uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    UNIQUE (company_id, id, item_id, warehouse_id),
    UNIQUE (company_id, movement_id),
    FOREIGN KEY (company_id, movement_id, direction, item_id, warehouse_id)
        REFERENCES inventory_movements (company_id, id, direction, item_id, warehouse_id),
    FOREIGN KEY (company_id, movement_id, posting_sequence)
        REFERENCES inventory_movements (company_id, id, posting_sequence),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id),
    FOREIGN KEY (company_id, lot_id, item_id) REFERENCES inventory_lots (company_id, id, item_id),
    FOREIGN KEY (company_id, origin_layer_id) REFERENCES inventory_cost_layers (company_id, id)
);

CREATE INDEX inventory_cost_layers_fifo
    ON inventory_cost_layers (company_id, item_id, warehouse_id, received_on, posting_sequence);

CREATE TABLE inventory_layer_consumptions (
    company_id uuid NOT NULL,
    movement_id uuid NOT NULL,
    layer_id uuid NOT NULL,
    direction varchar(3) GENERATED ALWAYS AS ('out'::varchar) STORED,
    item_id uuid NOT NULL,
    warehouse_id uuid NOT NULL,
    quantity numeric NOT NULL CHECK (quantity > 0 AND quantity < 1e18 AND scale(quantity) <= 6),
    value_irr numeric NOT NULL CHECK (value_irr >= 0 AND value_irr < 1e24 AND scale(value_irr) = 0),
    PRIMARY KEY (company_id, movement_id, layer_id),
    FOREIGN KEY (company_id, movement_id, direction, item_id, warehouse_id)
        REFERENCES inventory_movements (company_id, id, direction, item_id, warehouse_id),
    FOREIGN KEY (company_id, layer_id, item_id, warehouse_id)
        REFERENCES inventory_cost_layers (company_id, id, item_id, warehouse_id)
);

CREATE INDEX inventory_layer_consumptions_layer ON inventory_layer_consumptions (company_id, layer_id);

-- A posted change to a layer's cost after receipt, such as landed cost or a price
-- correction. The share already consumed is recognised through its own rows.
CREATE TABLE inventory_layer_adjustments (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL,
    layer_id uuid NOT NULL,
    adjustment_kind varchar(20) NOT NULL CHECK (adjustment_kind IN ('landed_cost', 'price_correction')),
    document_date date NOT NULL,
    amount_irr numeric NOT NULL
        CHECK (amount_irr <> 0 AND abs(amount_irr) < 1e24 AND scale(amount_irr) = 0),
    remaining_share_irr numeric NOT NULL CHECK (abs(remaining_share_irr) < 1e24 AND scale(remaining_share_irr) = 0),
    consumed_share_irr numeric NOT NULL CHECK (abs(consumed_share_irr) < 1e24 AND scale(consumed_share_irr) = 0),
    journal_id uuid NOT NULL,
    source_kind varchar(30) NOT NULL CHECK (length(btrim(source_kind)) > 0),
    source_document_id uuid NOT NULL,
    posted_by uuid NOT NULL REFERENCES users (id),
    posted_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    FOREIGN KEY (company_id, layer_id) REFERENCES inventory_cost_layers (company_id, id),
    FOREIGN KEY (company_id, journal_id) REFERENCES journals (company_id, id),
    CHECK (remaining_share_irr + consumed_share_irr = amount_irr)
);

CREATE INDEX inventory_layer_adjustments_layer ON inventory_layer_adjustments (company_id, layer_id);

CREATE TABLE inventory_adjustment_consumptions (
    company_id uuid NOT NULL,
    adjustment_id uuid NOT NULL,
    movement_id uuid NOT NULL,
    direction varchar(3) GENERATED ALWAYS AS ('out'::varchar) STORED,
    value_irr numeric NOT NULL CHECK (value_irr <> 0 AND abs(value_irr) < 1e24 AND scale(value_irr) = 0),
    PRIMARY KEY (company_id, adjustment_id, movement_id),
    FOREIGN KEY (company_id, adjustment_id) REFERENCES inventory_layer_adjustments (company_id, id),
    FOREIGN KEY (company_id, movement_id) REFERENCES inventory_movements (company_id, id)
);

-- Lower of cost and net realisable value. Allowances never change layer cost.
CREATE TABLE inventory_valuation_allowances (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies (id),
    item_id uuid NOT NULL,
    item_kind varchar(20) GENERATED ALWAYS AS ('item'::varchar) STORED,
    warehouse_id uuid,
    warehouse_kind varchar(20) GENERATED ALWAYS AS ('warehouse'::varchar) STORED,
    allowance_kind varchar(12) NOT NULL CHECK (allowance_kind IN ('write_down', 'reversal')),
    as_of date NOT NULL,
    amount_irr numeric NOT NULL CHECK (amount_irr > 0 AND amount_irr < 1e24 AND scale(amount_irr) = 0),
    net_realizable_value_irr numeric NOT NULL
        CHECK (net_realizable_value_irr >= 0 AND net_realizable_value_irr < 1e24
            AND scale(net_realizable_value_irr) = 0),
    evidence jsonb NOT NULL CHECK (jsonb_typeof(evidence) = 'object'),
    journal_id uuid NOT NULL,
    posted_by uuid NOT NULL REFERENCES users (id),
    posted_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    FOREIGN KEY (company_id, item_id, item_kind) REFERENCES master_data_records (company_id, id, kind),
    FOREIGN KEY (company_id, warehouse_id, warehouse_kind)
        REFERENCES master_data_records (company_id, id, kind),
    FOREIGN KEY (company_id, journal_id) REFERENCES journals (company_id, id)
);

CREATE INDEX inventory_valuation_allowances_item
    ON inventory_valuation_allowances (company_id, item_id, as_of);

CREATE TABLE inventory_reservations (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies (id),
    order_id uuid NOT NULL,
    order_line_id uuid NOT NULL,
    item_id uuid NOT NULL,
    warehouse_id uuid NOT NULL,
    warehouse_kind varchar(20) GENERATED ALWAYS AS ('warehouse'::varchar) STORED,
    branch_id uuid,
    lot_id uuid,
    quantity numeric NOT NULL CHECK (quantity > 0 AND quantity < 1e18 AND scale(quantity) <= 6),
    consumed_quantity numeric NOT NULL DEFAULT 0
        CHECK (consumed_quantity >= 0 AND scale(consumed_quantity) <= 6),
    status varchar(10) NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'released', 'consumed')),
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_by uuid NOT NULL REFERENCES users (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (company_id, id),
    FOREIGN KEY (company_id, order_id, order_line_id, item_id)
        REFERENCES trade_order_lines (company_id, order_id, id, item_id),
    FOREIGN KEY (company_id, warehouse_id, warehouse_kind)
        REFERENCES master_data_records (company_id, id, kind),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id),
    FOREIGN KEY (company_id, lot_id, item_id) REFERENCES inventory_lots (company_id, id, item_id),
    CHECK (consumed_quantity <= quantity),
    CHECK ((status = 'consumed') = (consumed_quantity = quantity))
);

CREATE INDEX inventory_reservations_active
    ON inventory_reservations (company_id, item_id, warehouse_id) WHERE status = 'active';
CREATE INDEX inventory_reservations_order_line
    ON inventory_reservations (company_id, order_id, order_line_id);

CREATE TABLE inventory_stock_balances (
    id uuid PRIMARY KEY,
    company_id uuid NOT NULL REFERENCES companies (id),
    item_id uuid NOT NULL,
    item_kind varchar(20) GENERATED ALWAYS AS ('item'::varchar) STORED,
    warehouse_id uuid NOT NULL,
    warehouse_kind varchar(20) GENERATED ALWAYS AS ('warehouse'::varchar) STORED,
    branch_id uuid,
    lot_id uuid,
    stock_state varchar(12) NOT NULL CHECK (stock_state IN ('available', 'quarantined')),
    ownership varchar(10) NOT NULL CHECK (ownership IN ('owned', 'consigned')),
    quantity numeric NOT NULL CHECK (quantity >= 0 AND quantity < 1e18 AND scale(quantity) <= 6),
    value_irr numeric NOT NULL CHECK (value_irr >= 0 AND value_irr < 1e24 AND scale(value_irr) = 0),
    last_posting_sequence bigint NOT NULL CHECK (last_posting_sequence > 0),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT inventory_stock_balance_position UNIQUE NULLS NOT DISTINCT
        (company_id, item_id, warehouse_id, branch_id, lot_id, stock_state, ownership),
    FOREIGN KEY (company_id, item_id, item_kind) REFERENCES master_data_records (company_id, id, kind),
    FOREIGN KEY (company_id, warehouse_id, warehouse_kind)
        REFERENCES master_data_records (company_id, id, kind),
    FOREIGN KEY (company_id, branch_id) REFERENCES branches (company_id, id),
    FOREIGN KEY (company_id, lot_id, item_id) REFERENCES inventory_lots (company_id, id, item_id),
    CHECK (quantity > 0 OR value_irr = 0),
    CHECK (ownership = 'owned' OR value_irr = 0)
);

CREATE INDEX inventory_stock_balances_warehouse ON inventory_stock_balances (company_id, warehouse_id);

-- Backfill -----------------------------------------------------------------------
-- The migration role owns these tables but sets no company. Lift FORCE on the source
-- tables for this transaction only and restore it before commit.
CREATE TEMP TABLE didban_0022_forced ON COMMIT DROP AS
    SELECT c.oid::regclass AS rel
    FROM pg_class AS c
    WHERE c.relnamespace = 'public'::regnamespace
      AND c.relforcerowsecurity
      AND c.relname IN (
          'master_data_records', 'journals', 'trade_document_lines', 'purchase_receipt_layers',
          'sales_dispatch_postings', 'sales_dispatch_lines', 'sales_dispatch_allocations'
      );

DO $$
DECLARE r record;
BEGIN
    FOR r IN SELECT rel FROM didban_0022_forced LOOP
        EXECUTE format('ALTER TABLE %s NO FORCE ROW LEVEL SECURITY', r.rel);
    END LOOP;
END $$;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM purchase_receipt_layers AS layer
        JOIN journals AS journal ON journal.company_id = layer.company_id AND journal.id = layer.journal_id
        WHERE journal.posted_at IS NULL
        UNION ALL
        SELECT 1 FROM sales_dispatch_postings AS posting
        JOIN journals AS journal ON journal.company_id = posting.company_id AND journal.id = posting.journal_id
        WHERE journal.posted_at IS NULL
    ) THEN
        RAISE EXCEPTION '0022: a stock effect refers to an unposted journal';
    END IF;
END $$;

CREATE TEMP TABLE didban_0022_movements ON COMMIT DROP AS
WITH effects AS (
    SELECT layer.company_id, 'purchase_receipt'::varchar AS movement_kind, 'in'::varchar AS direction,
           layer.item_id, layer.warehouse_id, layer.branch_id, layer.document_date,
           layer.quantity, layer.value_irr, 'purchase_receipt'::varchar AS source_kind,
           layer.receipt_id AS source_document_id, layer.receipt_line_id AS source_line_id,
           layer.journal_id, journal.sequence AS journal_sequence, line.position,
           journal.posted_by, journal.posted_at, 0 AS source_rank
    FROM purchase_receipt_layers AS layer
    JOIN journals AS journal ON journal.company_id = layer.company_id AND journal.id = layer.journal_id
    JOIN trade_document_lines AS line
        ON line.company_id = layer.company_id AND line.id = layer.receipt_line_id
    UNION ALL
    SELECT dl.company_id, 'sales_issue', 'out', dl.item_id, posting.warehouse_id, posting.branch_id,
           posting.document_date, dl.quantity, dl.cost_irr, 'sales_dispatch', dl.dispatch_id,
           dl.dispatch_line_id, posting.journal_id, journal.sequence, line.position,
           journal.posted_by, journal.posted_at, 1
    FROM sales_dispatch_lines AS dl
    JOIN sales_dispatch_postings AS posting
        ON posting.company_id = dl.company_id AND posting.dispatch_id = dl.dispatch_id
    JOIN journals AS journal ON journal.company_id = posting.company_id AND journal.id = posting.journal_id
    JOIN trade_document_lines AS line
        ON line.company_id = dl.company_id AND line.id = dl.dispatch_line_id
)
SELECT gen_random_uuid() AS id,
       row_number() OVER (
           PARTITION BY company_id
           ORDER BY document_date, journal_sequence, position, source_rank, source_line_id
       ) AS posting_sequence,
       effects.*
FROM effects;

INSERT INTO inventory_item_profiles
    (company_id, item_id, version, base_unit, quantity_scale, valuation_start_date, created_by)
SELECT item.company_id, item.id, 1, item.unit, 6,
       LEAST(item.created_at::date, COALESCE(first_effect.document_date, item.created_at::date)),
       item.updated_by
FROM master_data_records AS item
LEFT JOIN (
    SELECT company_id, item_id, min(document_date) AS document_date
    FROM didban_0022_movements GROUP BY company_id, item_id
) AS first_effect ON first_effect.company_id = item.company_id AND first_effect.item_id = item.id
WHERE item.kind = 'item';

INSERT INTO inventory_movements (
    id, company_id, posting_sequence, movement_kind, direction, item_id, profile_version,
    warehouse_id, branch_id, document_date, quantity, value_irr, source_kind,
    source_document_id, source_line_id, journal_id, posted_by, posted_at
)
SELECT id, company_id, posting_sequence, movement_kind, direction, item_id, 1,
       warehouse_id, branch_id, document_date, quantity, value_irr, source_kind,
       source_document_id, source_line_id, journal_id, posted_by, posted_at
FROM didban_0022_movements;

INSERT INTO inventory_cost_layers (
    id, company_id, movement_id, item_id, warehouse_id, branch_id, stock_state,
    received_on, posting_sequence, quantity, value_irr
)
SELECT gen_random_uuid(), company_id, id, item_id, warehouse_id, branch_id, 'available',
       document_date, posting_sequence, quantity, value_irr
FROM didban_0022_movements
WHERE direction = 'in';

INSERT INTO inventory_layer_consumptions
    (company_id, movement_id, layer_id, item_id, warehouse_id, quantity, value_irr)
SELECT allocation.company_id, issue.id, layer.id, issue.item_id, issue.warehouse_id,
       allocation.quantity, allocation.cost_irr
FROM sales_dispatch_allocations AS allocation
JOIN didban_0022_movements AS issue
    ON issue.company_id = allocation.company_id AND issue.source_kind = 'sales_dispatch'
   AND issue.source_line_id = allocation.dispatch_line_id
JOIN didban_0022_movements AS receipt
    ON receipt.company_id = allocation.company_id AND receipt.source_kind = 'purchase_receipt'
   AND receipt.source_line_id = allocation.receipt_line_id
JOIN inventory_cost_layers AS layer
    ON layer.company_id = receipt.company_id AND layer.movement_id = receipt.id;

INSERT INTO inventory_stock_balances (
    id, company_id, item_id, warehouse_id, branch_id, stock_state, ownership,
    quantity, value_irr, last_posting_sequence
)
SELECT gen_random_uuid(), company_id, item_id, warehouse_id, branch_id, 'available', 'owned',
       sum(CASE direction WHEN 'in' THEN quantity ELSE -quantity END),
       sum(CASE direction WHEN 'in' THEN value_irr ELSE -value_irr END),
       max(posting_sequence)
FROM didban_0022_movements
GROUP BY company_id, item_id, warehouse_id, branch_id;

INSERT INTO inventory_posting_counters (company_id, last_sequence)
SELECT company_id, max(posting_sequence) FROM didban_0022_movements GROUP BY company_id;

-- Verification: the new ledger must reproduce the old stock exactly.
DO $$
DECLARE mismatch bigint;
BEGIN
    IF (SELECT count(*) FROM inventory_cost_layers) <> (SELECT count(*) FROM purchase_receipt_layers)
        OR (SELECT count(*) FROM inventory_movements WHERE direction = 'out')
            <> (SELECT count(*) FROM sales_dispatch_lines)
        OR (SELECT count(*) FROM inventory_layer_consumptions)
            <> (SELECT count(*) FROM sales_dispatch_allocations) THEN
        RAISE EXCEPTION '0022: backfill row counts differ from the source tables';
    END IF;

    -- Each layer's remainder equals the receipt less its dispatch allocations.
    SELECT count(*) INTO mismatch
    FROM inventory_cost_layers AS layer
    JOIN inventory_movements AS receipt
        ON receipt.company_id = layer.company_id AND receipt.id = layer.movement_id
    JOIN purchase_receipt_layers AS old
        ON old.company_id = receipt.company_id AND old.receipt_line_id = receipt.source_line_id
    LEFT JOIN (
        SELECT company_id, layer_id, sum(quantity) AS quantity, sum(value_irr) AS value_irr
        FROM inventory_layer_consumptions GROUP BY company_id, layer_id
    ) AS used ON used.company_id = layer.company_id AND used.layer_id = layer.id
    LEFT JOIN (
        SELECT company_id, receipt_line_id, sum(quantity) AS quantity, sum(cost_irr) AS value_irr
        FROM sales_dispatch_allocations GROUP BY company_id, receipt_line_id
    ) AS old_used ON old_used.company_id = old.company_id AND old_used.receipt_line_id = old.receipt_line_id
    WHERE layer.quantity <> old.quantity OR layer.value_irr <> old.value_irr
       OR COALESCE(used.quantity, 0) <> COALESCE(old_used.quantity, 0)
       OR COALESCE(used.value_irr, 0) <> COALESCE(old_used.value_irr, 0)
       OR layer.quantity < COALESCE(used.quantity, 0)
       OR layer.value_irr < COALESCE(used.value_irr, 0)
       OR ((layer.quantity = COALESCE(used.quantity, 0)) <> (layer.value_irr = COALESCE(used.value_irr, 0)));
    IF mismatch > 0 THEN
        RAISE EXCEPTION '0022: % cost layers differ from the receipt and allocation history', mismatch;
    END IF;

    -- Each issue consumes exactly its quantity and recorded cost.
    SELECT count(*) INTO mismatch
    FROM inventory_movements AS issue
    LEFT JOIN (
        SELECT company_id, movement_id, sum(quantity) AS quantity, sum(value_irr) AS value_irr
        FROM inventory_layer_consumptions GROUP BY company_id, movement_id
    ) AS used ON used.company_id = issue.company_id AND used.movement_id = issue.id
    WHERE issue.direction = 'out'
      AND (COALESCE(used.quantity, 0) <> issue.quantity OR COALESCE(used.value_irr, 0) <> issue.value_irr);
    IF mismatch > 0 THEN
        RAISE EXCEPTION '0022: % issues do not match their FIFO consumption', mismatch;
    END IF;

    -- Each balance equals the open remainder of its position's layers.
    SELECT count(*) INTO mismatch
    FROM inventory_stock_balances AS balance
    FULL JOIN (
        SELECT layer.company_id, layer.item_id, layer.warehouse_id, layer.branch_id,
               sum(layer.quantity - COALESCE(used.quantity, 0)) AS quantity,
               sum(layer.value_irr - COALESCE(used.value_irr, 0)) AS value_irr
        FROM inventory_cost_layers AS layer
        LEFT JOIN (
            SELECT company_id, layer_id, sum(quantity) AS quantity, sum(value_irr) AS value_irr
            FROM inventory_layer_consumptions GROUP BY company_id, layer_id
        ) AS used ON used.company_id = layer.company_id AND used.layer_id = layer.id
        GROUP BY layer.company_id, layer.item_id, layer.warehouse_id, layer.branch_id
    ) AS open_layers
        ON open_layers.company_id = balance.company_id AND open_layers.item_id = balance.item_id
       AND open_layers.warehouse_id = balance.warehouse_id
       AND open_layers.branch_id IS NOT DISTINCT FROM balance.branch_id
    WHERE balance.id IS NULL OR open_layers.company_id IS NULL
       OR balance.quantity <> open_layers.quantity OR balance.value_irr <> open_layers.value_irr;
    IF mismatch > 0 THEN
        RAISE EXCEPTION '0022: % stock balances differ from their open cost layers', mismatch;
    END IF;
END $$;

DO $$
DECLARE r record;
BEGIN
    FOR r IN SELECT rel FROM didban_0022_forced LOOP
        EXECUTE format('ALTER TABLE %s FORCE ROW LEVEL SECURITY', r.rel);
    END LOOP;
END $$;

-- Company isolation ---------------------------------------------------------------
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'inventory_item_profiles', 'inventory_unit_conversions', 'inventory_item_barcodes',
        'inventory_lots', 'inventory_posting_counters', 'inventory_movements',
        'inventory_cost_layers', 'inventory_layer_consumptions', 'inventory_layer_adjustments',
        'inventory_adjustment_consumptions', 'inventory_valuation_allowances',
        'inventory_reservations', 'inventory_stock_balances'
    ] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format(
            'CREATE POLICY %I ON %I USING (company_id = didban_current_company())'
            ' WITH CHECK (company_id = didban_current_company())',
            t || '_company_isolation', t
        );
    END LOOP;
END $$;
