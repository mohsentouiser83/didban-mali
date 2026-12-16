-- Stage 2 commercial extensions: reviewable returns, counts, traceability,
-- consignment, valuation actions, commercial terms, settlement adjustments and
-- replenishment evidence.
CREATE TABLE trade_returns (
    id uuid PRIMARY KEY, company_id uuid NOT NULL REFERENCES companies(id),
    direction varchar(8) NOT NULL CHECK (direction IN ('purchase','sale')),
    document_date date NOT NULL, warehouse_id uuid NOT NULL, counterparty_id uuid NOT NULL,
    reference varchar(120) NOT NULL, request_key varchar(200) NOT NULL,
    request_digest char(64) NOT NULL, status varchar(12) NOT NULL,
    version integer NOT NULL CHECK (version >= 1), created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(), posted_by uuid REFERENCES users(id), posted_at timestamptz,
    UNIQUE(company_id, request_key),
    UNIQUE(company_id, id)
);
CREATE TABLE trade_return_lines (
    company_id uuid NOT NULL, return_id uuid NOT NULL, position integer NOT NULL,
    item_id uuid NOT NULL, source_line_id uuid, quantity numeric NOT NULL CHECK(quantity > 0),
    unit_price_irr numeric NOT NULL CHECK(unit_price_irr >= 0),
    PRIMARY KEY(company_id, return_id, position), FOREIGN KEY(company_id, return_id) REFERENCES trade_returns(company_id,id)
);
CREATE TABLE inventory_stocktakes (
    id uuid PRIMARY KEY, company_id uuid NOT NULL REFERENCES companies(id), warehouse_id uuid NOT NULL,
    count_date date NOT NULL, reference varchar(120) NOT NULL, status varchar(12) NOT NULL,
    version integer NOT NULL, created_by uuid NOT NULL REFERENCES users(id), created_at timestamptz NOT NULL DEFAULT now(),
    posted_by uuid REFERENCES users(id), posted_at timestamptz,
    UNIQUE(company_id, id)
);
CREATE TABLE inventory_stocktake_lines (
    company_id uuid NOT NULL, stocktake_id uuid NOT NULL, position integer NOT NULL,
    item_id uuid NOT NULL, lot_id uuid, expected_quantity numeric NOT NULL CHECK(expected_quantity >= 0),
    counted_quantity numeric NOT NULL CHECK(counted_quantity >= 0), reason varchar(500),
    PRIMARY KEY(company_id, stocktake_id, position), FOREIGN KEY(company_id, stocktake_id) REFERENCES inventory_stocktakes(company_id,id)
);
CREATE TABLE inventory_adjustments (
    id uuid PRIMARY KEY, company_id uuid NOT NULL REFERENCES companies(id), stocktake_id uuid,
    item_id uuid NOT NULL, warehouse_id uuid NOT NULL, direction varchar(12) NOT NULL,
    quantity numeric NOT NULL CHECK(quantity > 0), reason varchar(500) NOT NULL,
    status varchar(12) NOT NULL, created_by uuid NOT NULL REFERENCES users(id), created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE inventory_lot_serials (
    id uuid PRIMARY KEY, company_id uuid NOT NULL REFERENCES companies(id), item_id uuid NOT NULL,
    lot_code varchar(60) NOT NULL, expires_on date, serial_code varchar(120), status varchar(12) NOT NULL,
    created_by uuid NOT NULL REFERENCES users(id), created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(company_id,item_id,lot_code,serial_code)
);
CREATE TABLE inventory_consignments (
    id uuid PRIMARY KEY, company_id uuid NOT NULL REFERENCES companies(id), item_id uuid NOT NULL,
    warehouse_id uuid NOT NULL, owner_id uuid NOT NULL, quantity numeric NOT NULL CHECK(quantity > 0),
    status varchar(12) NOT NULL, reference varchar(120) NOT NULL, created_by uuid NOT NULL REFERENCES users(id), created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE inventory_valuation_actions (
    id uuid PRIMARY KEY, company_id uuid NOT NULL REFERENCES companies(id), item_id uuid NOT NULL,
    warehouse_id uuid, action_kind varchar(12) NOT NULL CHECK(action_kind IN ('write_down','reversal')),
    as_of date NOT NULL, amount_irr numeric NOT NULL CHECK(amount_irr > 0), net_realizable_value_irr numeric NOT NULL CHECK(net_realizable_value_irr >= 0),
    evidence jsonb NOT NULL, status varchar(12) NOT NULL, version integer NOT NULL, created_by uuid NOT NULL REFERENCES users(id), created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE commercial_contracts (
    id uuid PRIMARY KEY, company_id uuid NOT NULL REFERENCES companies(id), counterparty_id uuid NOT NULL,
    contract_kind varchar(40) NOT NULL, valid_from date NOT NULL, valid_to date, terms jsonb NOT NULL,
    status varchar(12) NOT NULL, version integer NOT NULL, created_by uuid NOT NULL REFERENCES users(id), created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE commercial_price_rules (
    id uuid PRIMARY KEY, company_id uuid NOT NULL REFERENCES companies(id), item_id uuid NOT NULL,
    price_group varchar(40) NOT NULL, valid_from date NOT NULL, valid_to date, min_quantity numeric NOT NULL CHECK(min_quantity > 0),
    unit_price_irr numeric NOT NULL CHECK(unit_price_irr >= 0), margin_floor_irr numeric,
    status varchar(12) NOT NULL, version integer NOT NULL, created_by uuid NOT NULL REFERENCES users(id), created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE commercial_credit_limits (
    id uuid PRIMARY KEY, company_id uuid NOT NULL REFERENCES companies(id), counterparty_id uuid NOT NULL,
    limit_irr numeric NOT NULL CHECK(limit_irr >= 0), valid_from date NOT NULL, valid_to date,
    version integer NOT NULL, created_by uuid NOT NULL REFERENCES users(id), created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE settlement_adjustments (
    id uuid PRIMARY KEY, company_id uuid NOT NULL REFERENCES companies(id), direction varchar(12) NOT NULL,
    counterparty_id uuid NOT NULL, source_invoice_id uuid, amount_irr numeric NOT NULL CHECK(amount_irr > 0),
    reference varchar(120) NOT NULL, status varchar(12) NOT NULL, version integer NOT NULL, created_by uuid NOT NULL REFERENCES users(id), created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE replenishment_suggestions (
    id uuid PRIMARY KEY, company_id uuid NOT NULL REFERENCES companies(id), item_id uuid NOT NULL, warehouse_id uuid NOT NULL,
    on_hand_quantity numeric NOT NULL, reserved_quantity numeric NOT NULL, in_transit_quantity numeric NOT NULL,
    minimum_quantity numeric NOT NULL, suggested_quantity numeric NOT NULL, reason varchar(500) NOT NULL,
    status varchar(12) NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
