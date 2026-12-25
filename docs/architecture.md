# Architecture and Development Guide

## Approved architecture for the commercial release

Approved December 12, 2026. Didban Mali is a modular application in a private installation. Deploy a web application, an API backed by PostgreSQL, and a separate background worker. Keep the financial effects of one operation in one database transaction. Run file processing, AI requests, external submissions and inquiries, and scheduled report delivery in the background. See [Current Status](current-status.md) for what has been implemented and verified.

### Domain ownership

| Domain | Owned data and decisions |
| --- | --- |
| Identity and access | Users, company memberships, named accesses, branch permissions, independent financial permissions, and messaging account pairing. |
| Company settings | Company legal and tax identity, branch tax units, fiscal-year start, display unit, document numbering and number issuance, and the letterhead and document templates under D24. Settings are versioned, and documents and reports keep the version they used. Fiscal periods themselves belong to the ledger, including the independent date and journal sequence range locks under D51. |
| Ledger and fiscal periods | Chart of accounts, versioned drafts, posted journals, reversals, opening and closing entries, fiscal periods, and period locks. All general ledger effects pass through its posting workflow. |
| Trade and counterparties | Customers and suppliers, terms and contracts, sales and purchase orders, goods and service invoices, discounts, returns, and open invoice balances. Under D52 service invoices preserve catalog service and account evidence, use the common purchase payable and posting lifecycle, and have no warehouse receipt or stock movement. Under D54 service returns share the purchase-return payable and tax records and reverse the original service account without FIFO effects. D55 connects service invoices and returns to the versioned exchange-rate and open currency balances; original VAT and gross payable evidence are stored in the invoice approval, and supplier claims participate in the common settlement adjustment and invoice revaluation services. D56 uses the shared order and document creation services in one transaction for direct invoice drafts, and the shared purchase-cost service for inline linked cost drafts. Related movements use the existing document match workflow and independent posting paths. |
| Inventory and costing | Items and units, warehouses, reservations, receipts and issues, transfers, counts, FIFO layers, and valued stock movements. |
| Treasury and settlement | Cash, banks, checks, receipts and payments, allocations, and reconciliation. Under D65 the web routes `treasury/open-items` and `treasury/settlements` combine authorized reads through `use-settlement-registers.ts`. Existing directional routes use the same views with a fixed scope. The API checks each direction independently. Under D68, `treasury/operations` and `treasury/operations/cash-count` use the cash count list and form. The settlement service records the optional fee with its source and approval evidence. A transfer fee uses a linked treasury document with its own journal. The authorized `treasury/operations/[documentId]` route opens this document and historical evidence. |
| Payroll, fixed assets, budgets, and taxation | Each area owns its models, domain rules, and access controls. Its accounting effects use the shared posting workflow. |
| Reporting, dashboards, and analysis | Report definitions, report versions, dashboards, metrics, and evidence references. Read ledger, inventory, and treasury data through the owning domain's contract. |
| Documents, AI, and integrations | Private source documents, extraction and proposals, background jobs, and connectors for Moadian, banking, POS, online sales, email, and messaging. Each connector owns its external contract, request identity, and delivery status. |

### Financial consistency, evidence, and access

- Use one shared posting workflow for the web application, API, and bots. Before committing, revalidate the current permission, fiscal period, exact draft version, balance, and applicable inventory or settlement capacity. Commit the journal and its related stock and settlement effects together. Repeated requests create one effect.
- Apply the [Iranian accounting and statutory basis](financial-rules.md#iranian-accounting-and-statutory-basis) through versioned financial rules and effective-dated statutory parameters. Preserve the applied rule and source version in journals, reports, and statutory outputs so prior results remain reproducible.
- Keep report values traceable to a ledger line or commercial or bank event, and to the original file and source row where applicable. Give the original file, interpretation revisions, posted journal, reversal, and report approval separate identities. Protect financial history during corrections and migrations.
- Keep work queue cases linked to source exceptions and approved actions. Store case ownership, due date, outcome, and forecast versus observed impact as evidence distinct from the ledger. For data readiness, return the applicable cutoff, source coverage, and reason with the result. For each close package, retain the exact approved statement versions, supporting entries, and evidence references with scoped access.
- Enforce company isolation in application services and at the database layer with company-scoped relationships and PostgreSQL row-level security. Apply the same permissions to reporting, downloads, worker jobs, and messaging workflows. Authorize access to private files through time-limited, revocable access.
- Resolve each member’s effective permission from the union of assigned company-scoped accesses and supported business-entity operations (D58, D59). Preserve independent financial permissions and branch-scope controls. Version and audit profile definitions and member assignments. Migrate existing organizational roles and individual overrides to assigned accesses without changing effective access, retaining historical audit evidence. Expose both the result and its profile sources to authorized administrators. Enforce the action at the API and service boundaries, including import confirmation and export generation and download. Retain separate checks for posting, report approval, and payroll confidentiality.
- Persist external work in a durable transactional outbox with a stable request identity and independently tracked status. Revalidate authority when dispatching a request. Recover from retries and duplicate delivery without repeating a financial effect or external submission. For an unknown Moadian outcome, inquire using the original request identity. [Transactional outbox pattern](https://docs.aws.amazon.com/en_en/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html)

### AI, reporting, and degraded operation

- Calculate totals, balances, FIFO, tax, and allocations in deterministic financial services. Give the assistant scoped tools for evidence, analysis, and authorized operations. Route posting, transfers, report delivery, and other mutations through the same application workflows and controls used by the web UI.
- Use separate commercial and manufacturing analytical definitions over shared ledger, cash, and evidence services. Produce variance drivers and cash projections in deterministic services. Pass source references, calculation basis, coverage limitations, and explicit scenario assumptions to the assistant so explanations remain traceable and financial actions stay in the approval workflow.
- For [liquidity management](product.md#liquidity-management), use shared cash inputs and evidence for the daily overview, period report, and forecast. Compute zero-balance and operating-floor breaches separately in the financial services, and keep scenario comparisons separate from posted transactions. Pass dated cash drivers to the assistant for explanation.
- Treat files and incoming messages as untrusted data. Validate structured model outputs against their schema, company scope, current permissions, and financial rules. Preserve source evidence and show uncertainty where the inputs do not support a definitive answer. [OWASP prompt injection prevention guidance](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html)
- Evaluate the same report definition for tables, charts, dashboards, PDF, Excel, and scheduled delivery. Show the data basis and last calculation time on live views. Retain the report version and evidence required to reproduce fixed outputs.
- Resolve each widget's compatible report filters, widget filters, and authorized entity scope in the shared reporting path. Use that resolved definition for preview, drill-down, and export. Follow the [report builder and dashboard design](../design.md#report-builder-and-dashboard-design) for the approved widget types and layout.
- Give each main module a standard downloadable Excel template and an AI-assisted path for external workbook layouts. Both use the shared table toolbar workflow. Feed proposed sheet and column mappings into the same server-side validation and preview used for template inputs. Validate required fields, types, and duplicates, record the confirmed mapping and source rows, and apply the normal financial controls.
- Use shared Excel and PDF export infrastructure for every data table. Evaluate the authorized query and filters on the server across all result pages. Preserve exact Excel values and identifiers, use a print-ready Persian RTL PDF layout, and enforce export and sensitive-data permissions for both formats.
- Wire table-specific `TableDownloadMenu`, `TableDownloadLinks`, and `WorkbookExportLink` controls through the owning `Table`'s `actions` prop or a single-table `TableToolbarScope` with `TableExchange`. Apply this throughout the application, including detail views, reports and all overlays. Keep independent table scopes when several tables share a screen, and verify export placement with their rendered toolbars. Approved December 22, 2026.
- Manual entry, deterministic accounting, reports backed by financial data, and approval workflows remain available during model outages. Model-dependent work shows a waiting or actionable error state and can resume from its recorded progress when the provider recovers.

### Operational assistant and messaging channels

- Link Telegram and Bale accounts to individual application identities. Scope conversations and in-progress actions by authenticated user and company, and keep messaging account links revocable. Resolve the company and check current membership and action permissions on the server when executing each request.
- Process text, voice, and supported files through the shared assistant workflow. Keep the original input and relevant extracted data within the authorized evidence scope. Ask for clarification when an operational input is ambiguous.
- Route tool requests through the owning application services as the linked user. Use the normal validation, audit, confirmation, and exact-version approval controls. Preserve stable request identities across channel delivery and retries. Return the result and an authorized record reference when available.

- Persist multi-step assistant cases with the user, company, input evidence, answers, and item-level status. Resolve case links through the normal application authorization checks and resume the existing case from its latest state. Read pending work from the existing finance work queue. Track batch outcomes by item and retain the operation identity and record reference so replaying a request does not repeat completed effects.

### Cache layers and component boundaries

Approved on December 12, 2026.

| Layer | Responsibility |
|---|---|
| Reference data cache | Cache low-change reference data and lists at the read layer. Scope cached reads to the company and applicable access context. |
| Report result cache | Cache expensive report calculations by company, effective access scope, period, report definition and version, effective filters, and source data version. Keep fixed reports tied to their saved version. Display the latest calculation time for live reports. |
| Client read cache | Reuse short-lived reads during navigation and deduplicate concurrent requests. Scope the cache to the current session, company, permissions, and query. Clear or isolate entries when the session, company, or access scope changes. |

- Invalidate or refresh affected reads after a successful commit. Include affected widgets and dependent reports in invalidation. Check current permissions and record versions on the server when serving protected data, posting, or approving a record.
- Use Server Components for the initial page shell, authorized initial data reads, and preparation of the initial view data. Keep authorization and financial calculations on the server in their owning layers.
- Use focused Client Components for local interaction, including drag and drop, resize, interactive filters, chart tooltips, and toasts. Keep the client boundary as small as the interaction allows. Follow the [shared server action notification pattern](../design.md#server-action-notifications) for results of user-initiated writes and jobs.

### Development and release controls

- Use Tailwind CSS and shared design tokens for UI styling. Handwritten CSS requires a concrete need that Tailwind and the shared primitives cannot meet. Keep the exception narrowly scoped and document the reason.
- Treat security and accessibility as acceptance requirements for every panel. Verify company and action permissions on the server for panel reads and writes, including direct requests. Apply the [UI verification criteria](../design.md#ui-verification-coverage) to panels and overlays.
- Keep architecture and code cohesive across modules. Follow existing boundaries, keep interfaces and dependencies explicit, reuse shared components and services, and keep changes focused. Handle validation, permissions, partial failures, retries, and concurrent updates where relevant to the workflow.
- Maintain a complete, deployable Docker Compose stack for the web application, API, worker, migrations, database, and persistent data. Verify deployment and recovery using the [Compose workflow](#compose-upgrades-and-recovery).
- Use pnpm for every JavaScript dependency and script command, including Docker builds. Do not use npm or npx. Approved December 13, 2026.
- Use FastAPI and SQLAlchemy for the API and financial services, PostgreSQL for operational data, and Next.js and TypeScript for the Persian interface. Run a separate worker for files, AI, and connections. Keep financial rules in domain services shared by web, API, and bot workflows. Derive OpenAPI and database snapshots from executable source.
- Separate development, test, and production environments. Keep synthetic financial data and sample companies in isolated onboarding or test installations (D50). Give database changes a versioned migration and validate upgrades on a representative copy before applying them to existing data. Verify recovery of the database, private files, and report evidence together.
- Cover financial arithmetic and inventory costs with numeric reference cases. Run local development and all automated backend tests on PostgreSQL started through Docker Compose (D21). Verify posting, concurrency, company isolation, and database migrations on PostgreSQL with the restricted application role. Test workflows in the built-in Codex Browser and test integrations in authorized service environments. Include duplicate requests, permission revocation, provider failure, and restoration in acceptance.
- Enforce the D50 commercial production profile at the company creation service, and preserve access to existing companies. Restrict company-wide model usage in the API to installation administrators with company settings view permission and all-branch access. The messenger API exposes available gateway channels and rejects pairing requests for unconfigured gateways. Keep sensitive gateway configuration on the server.
- Run a full commercial accounting period from migration through closing and reconcile the reports with the general and subsidiary ledgers. Satisfy the [complete commercial release scope and acceptance criteria](product.md#first-release-commitment). Determine capacity, response times, recovery time, and acceptable data loss from representative commercial workloads and measure them during acceptance.

## Inventory transaction model

Approved December 13, 2026, in D32 through D36. This section describes the shared inventory model that Stage 2 builds before the remaining inventory work packages. It applies the [inventory and valuation rules](financial-rules.md#inventory-and-valuation).

### Current implementation

- `purchase_receipt_layers` holds one immutable layer per approved purchase receipt line, posted with its journal.
- A sales dispatch computes available FIFO stock as receipt layers minus earlier posted `sales_dispatch_allocations`, and records its allocations with the dispatch journal. Stock writes are serialized with a transaction advisory lock per company, warehouse, and item.
- A dispatch dated before a later posted dispatch for the same stock is rejected. An allocation whose FIFO cost is not a whole rial is rejected.
- Items are generic master data records with a free-text `unit`. There is no unit precision, unit conversion, barcode, or lot, serial, or expiry tracking.
- Transfers, stocktakes, returns, waste, quarantine, landed costs, late cost adjustments, reservations, and write-downs have no persistence.

Adding each movement type as its own special case would split the cardex, valuation, and ledger reconciliation across unrelated tables. The approved model replaces this with one movement ledger.

### Design principles

- **One source of truth.** Every change in physical quantity, stock state, or carrying value is an immutable row in `stock_movements`. Balances, the cardex, and valuation reports derive from movements and cost layers.
- **Atomic with the journal.** Movements, layer changes, and consumptions commit in the same transaction as the approved journal through the shared posting workflow. A draft has no stock effect. Reservations are the only stock record written without a journal, and they carry no value.
- **Exact amounts.** Quantities and values use `NUMERIC` without floating point. Cost shares are computed exactly (`Fraction`) and converted to whole rials only under the cumulative layer rounding rule (D33).
- **Idempotent.** Each movement has a unique source key (source document line and movement role). A repeated request finds the existing effect and creates nothing.
- **Corrections append.** A posted movement is never edited. A correction posts a linked reversal and replacement, following the journal correction rule.
- **Company isolation.** Every table has `company_id` in its primary key or a company-scoped unique key, company-scoped foreign keys, and row-level security.

### Item inventory profile

| Table | Purpose |
| --- | --- |
| `item_inventory_profiles` | One row per stocked item: base unit, quantity precision (0 to 6 decimal places), tracking mode (`none`, `lot`, `serial`), expiry required, valuation method (FIFO, with effective date), stocked or non-stocked, and an optional weight per base unit for weight-based landed cost allocation (D36). Versioned, and each movement records the profile version it used. |
| `item_unit_conversions` | Alternative units with an exact factor to the base unit and their own precision. Documents may enter quantities in an alternative unit. Movements always store the base-unit quantity and the entered unit and quantity. |
| `item_barcodes` | Barcodes, unique per company, each mapped to an item and unit. |
| `stock_lots` | Lot or serial identity per item with optional manufacture and expiry dates. A serial item has quantity one per serial. |

The existing free-text `unit` becomes the base unit of the profile during migration, and the migrated profile gets a quantity precision of 6 decimal places so that no currently accepted quantity is rejected. An administrator may lower an item's precision afterwards (approved December 14, 2026, under D32). A quantity finer than the item's precision is rejected with a field error.

### Stock movement ledger

`stock_movements` (one row per affected stock position):

| Field | Meaning |
| --- | --- |
| `id`, `company_id` | Identity. |
| `movement_type` | One of the types in the table below. |
| `direction` | `in` or `out` for the stock position. |
| `warehouse_id`, `branch_id`, `item_id`, `lot_id` | Stock position. `lot_id` is set for lot and serial items. |
| `stock_state` | `available`, `in_transit`, or `quarantined`. A change of state is an `out` and an `in` movement pair. |
| `ownership` | `owned` or `consigned_in`, with the owning party for consigned stock. Consigned stock carries quantity and no value (D35). |
| `quantity` | Base-unit quantity, positive. |
| `entered_unit`, `entered_quantity` | As entered on the source document. |
| `value_irr` | Carrying value moved, from cost layers. |
| `document_date`, `posting_sequence` | Ordering. `posting_sequence` is a per-company sequence assigned at commit. |
| `source_type`, `source_id`, `source_line_id`, `source_role` | Source document line. Unique together. |
| `journal_id` | Posted journal that carries the effect. Null only for consigned stock and quantity-only state changes approved under the same workflow. |
| `counterpart_movement_id` | Links pairs such as transfer out and in, or quarantine and release. |
| `reverses_movement_id` | Links a reversal to the original movement. |
| `profile_version`, `created_by`, `created_at` | Audit. |

| Movement type | Effect |
| --- | --- |
| `purchase_receipt` | `in` available. Creates a cost layer at the receipt cost, provisional where the invoice is not yet matched. |
| `purchase_in_transit` | `in` in transit when an invoice precedes receipt and control has passed. `transfer_to_available` moves it to the warehouse on approved delivery. |
| `sales_issue` | `out` available. Consumes FIFO layers. Cost of goods sold equals consumed value. |
| `sales_return` | `in` available or quarantined. Restores the original cost of the consumed layers it reverses. |
| `purchase_return` | `out`. Consumes the specific layer of the original purchase line. |
| `transfer_out`, `transfer_in` | Source `out` to in transit, then destination `in`. Carrying cost and original layer dates are preserved. No revenue or cost of goods sold. |
| `transfer_discrepancy` | Loss or difference on arrival, with a reason and authorized adjustment. |
| `count_adjustment` | Stocktake shortage or surplus at the count cutoff, with a reason. |
| `waste` | Write-off of damaged, expired, or lost stock, with a reason. |
| `quarantine`, `release` | State change between available and quarantined. Value moves with the layers. |
| `opening_balance` | Migration and opening stock, with source evidence. |

### Cost layers and consumption

- `cost_layers` holds one row per incoming valued movement: original movement, item, warehouse, lot, stock state, receipt date, FIFO order key, original quantity, and original cost. Rows are immutable. Remaining quantity and cost are derived from consumptions and adjustments.
- `layer_consumptions` links each outgoing movement to the layers it consumed, with exact quantity and value. This is the generalized form of `sales_dispatch_allocations`.
- FIFO order is `(receipt date, posting sequence, source line position)`. A transferred layer keeps the receipt date of its origin layer and links to it, so a transfer does not change FIFO order.
- An issue that would make any stock position negative, or that needs a layer with unsupported cost, is rejected.
- Each consumption's cost is the layer's rounded cumulative consumed cost minus the cost already recorded for that layer. The consumption that exhausts a layer takes its exact remaining cost (D33).
- `layer_cost_adjustments` records landed costs and late adjustments per layer with the allocation basis (value, quantity, or weight) and amount. The default basis is line value (D36). The adjustment is split by the consumed share at the adjustment date: the remaining share changes the layer, and the consumed share goes to cost of goods sold, or to the other destination the consumption went to. If a consumption falls in a locked period, its share posts in the current open period with a link to the original consumption.
- `inventory_allowances` records write-downs and reversals by item and warehouse with recoverable-value evidence and the approved journal. Layers keep their historical cost. A reversal is capped at the cumulative write-down for that stock.

### Reservations and availability

- `stock_reservations` records reserved quantity by order line, warehouse, item, and lot, with status (`active`, `consumed`, `released`) and version. A reservation has no journal and no value.
- Sellable quantity = available physical quantity minus active reservations. Issuing against an order consumes its reservation in the same transaction.
- A reservation is rejected when it would exceed sellable quantity at the time it is made.

### Balances, locking, and backdating

- `stock_balances` holds the current quantity and value per company, warehouse, branch, item, lot, stock state, and ownership. The branch is part of the stock position, so FIFO layers are consumed only within the same warehouse and branch (approved December 14, 2026, under D32). It is updated in the posting transaction and is fully rebuildable from movements and layers. A verification check compares the two.
- Writers lock the affected stock positions in a stable order before reading layers, as the current advisory lock does, so concurrent issues from different documents serialize.
- A receipt or issue dated before a later posted issue for the same stock position is rejected. The error identifies the blocking document by number and date. Corrections use a linked reversal and replacement dated in an open period, and posted consumptions are not recalculated (D34).

### Posting workflow

1. Validate the draft against the item profile, unit precision, and lot, serial, and expiry requirements.
2. In the posting transaction, lock the order or source document, then the stock positions.
3. Revalidate permission, fiscal period, exact draft version, order capacity, and sellable quantity.
4. Plan FIFO consumption in the deterministic inventory service and build the journal lines from the planned values.
5. Insert the journal, movements, layers, consumptions, and balance updates, and consume reservations. Commit once.

The web application, API, assistant, and bots all reach inventory through this workflow.

### Migration of existing data

- Convert each `purchase_receipt_layers` row into a `purchase_receipt` movement and its cost layer with the same quantity, value, date, warehouse, branch, and journal.
- Convert each posted sales dispatch line into a `sales_issue` movement, and each `sales_dispatch_allocations` row into a `layer_consumptions` row with the same quantity and cost.
- Build `stock_balances` from the migrated rows and verify that quantities and values per stock position equal the values computed by the current code before the migration. A mismatch aborts the migration.
- Point the purchase receipt, sales dispatch, and invoice workflows at the new model in the same change. After verification, remove the old tables in a separate migration without compatibility views (D32).
- Regenerate `database/schema.sql` and `contracts/openapi.json`, update the ORM registry, and keep all existing backend tests passing. Add a regression test for migrated balances and numeric reference cases for FIFO, transfers, returns, and late cost splits.

### Code placement

| Path | Responsibility |
| --- | --- |
| `apps/api/didban/inventory/fifo.py` | Pure exact FIFO allocation (existing). |
| `apps/api/didban/inventory/profiles.py` | Item profiles, units, conversions, barcodes, and lots. |
| `apps/api/didban/inventory/movements.py` | Movement planning and the posting effect for every movement type. |
| `apps/api/didban/inventory/costing.py` | Layer consumption, landed costs, late adjustments, and allowances. |
| `apps/api/didban/inventory/reservations.py` | Reservations and sellable quantity. |
| `apps/api/didban/inventory/queries.py` | Balances, cardex, and valuation read contracts for reporting. |
| `apps/api/didban/persistence/inventory_models.py` | ORM models for the tables above. |

Trade documents call the inventory services and never write inventory tables directly. Reporting reads inventory through `queries.py`.

### Approved decisions

| Decision | Subject |
| --- | --- |
| [D32](financial-rules.md#approved-decisions) | The model in this section, migration of existing data, and removal of the old tables without compatibility views. |
| [D33](financial-rules.md#approved-decisions) | Whole-rial rounding on the cumulative consumed cost of each layer. |
| [D34](financial-rules.md#approved-decisions) | Rejection of backdated receipts and issues before a later posted issue. |
| [D35](financial-rules.md#approved-decisions) | Ownership on every movement, and consigned stock at quantity without value. |
| [D36](financial-rules.md#approved-decisions) | Line value as the default landed cost basis. |

## Repository structure

D18 resets the repository to the day-zero documentation baseline. Stage 1 "Application and environments" created this structure on December 13, 2026. Update this section as further parts land.

| Path | Responsibility |
| --- | --- |
| `apps/api/didban/http` | FastAPI application factory and routes: validation, authorization, service calls, and responses. `didban.api:app` is the ASGI entry point. |
| `apps/api/didban/worker` | Separate background worker (`python -m didban.worker`) in the same package and container image as the API, run as its own Compose service (D22). It claims due outbox messages and processes each one inside its company scope. |
| `apps/api/didban/company` | Company settings domain (D24): versioned identity and settings, Jalali calendar conversion, document numbering and gapless issuance inside the caller's transaction, and letterhead and document templates. |
| `apps/api/didban/ledger` | Ledger domain. The chart of accounts (D25) starts once from an approved template stored as versioned data in `templates/`, records the template origin, and maps each operating role to one subsidiary account. Journals and fiscal periods arrive with later packages. |
| `apps/api/didban/jobs` | Durable transactional outbox with a stable request identity per company and topic, and the background handler registry shared by the API and worker. |
| `apps/api/didban/persistence` | PostgreSQL engine and company-scoped transactions, the ORM registry in `models.py`, versioned SQL migrations in `migrations/`, and the migration runner. `python -m didban.migrate` applies migrations with the owner role. |
| `apps/api/tests` | Backend tests on the Compose PostgreSQL `didban_test` database with the restricted application role, including the architecture tests for the worker and HTTP boundary. |
| `apps/web` | Next.js and TypeScript Persian RTL interface. Shared primitives live in `components/ui`, data access in `lib`, and the licensed IRANYekanX web weights with their `FontLicense.txt` in `app/fonts/iranyekanx`. |
| `contracts/openapi.json`, `database/schema.sql` | Generated OpenAPI and fresh-install DDL snapshots. |
| `infra/postgres/init` | First-initialization script that creates the restricted `didban_app` role and the `didban_test` database. |
| `scripts/` | Contract generation, coordinated backup, restore rehearsal, the development API launcher, and local database URL helpers. Bootstrap of the first account arrives with the companies and financial access package. |
| `docker-compose.yml` | Complete deployable stack: `db`, `migrate`, `api`, `worker`, and `web` in the `didban-mali` Compose project. |

The API and worker connect as `didban_app`, which is not a superuser, cannot bypass row-level security, and owns no tables. Migrations run as `didban_owner`. Company-scoped transactions set `didban.company_id`, which the row-level security policies enforce.

See [Financial Rules and Approved Decisions](financial-rules.md) for the controls the posting workflow enforces. Run external provider calls outside open financial database transactions and revalidate provider results at the point of use.

## Local development

Use Python 3.12, Node.js 22, and the pnpm version pinned in `package.json`. Run these commands from the repository root in a fresh local environment. Keep existing `.env` files and installation data intact. Fill the placeholders in `.env` with independent URL-safe random values.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r apps/api/requirements.txt
pnpm install --frozen-lockfile
cp -n .env.example .env
docker compose up -d db
docker compose run --rm migrate
```

Run the API and web in separate terminals. `pnpm dev:api` builds the application role's database URL from `.env`.

```bash
pnpm dev:api
pnpm dev:web
```

The development API listens on port `8000`, the web application on port `3000`, and the Compose PostgreSQL service on `127.0.0.1:55440`. The first-account bootstrap command arrives with the companies and financial access package.

### Local test account

- Email: `admin@example.test`
- Password: `didban123456`

Use this account in the local development installation only.

## Compose, upgrades, and recovery

- Start from `.env.example`. Set `DIDBAN_WEB_ORIGIN` to the exact web origin and provide independent URL-safe values for `DIDBAN_POSTGRES_ADMIN_PASSWORD` and `DIDBAN_APP_DB_PASSWORD`. Validate with `docker compose config --quiet`, then start with `docker compose up -d`. Compose runs the migration service before starting the API and worker. The default local Compose project is `didban-mali`, effective 2026-12-19. Use this same stack throughout development. Preserve the existing database and private storage when moving from `didban-day0`. Check for volumes from earlier implementations before adopting the new name. Use separate Compose projects and ports for isolated verification and restoration, and remove temporary containers and networks when verification ends. Preserve their volumes and evidence until authorized to delete them. Existing production installations retain their configured project identity and storage.
- Provisioning of the first account arrives with the companies and financial access package. For production, set `DIDBAN_ENVIRONMENT=production` and `DIDBAN_PRODUCTION=true`, configure the HTTPS web origin, keep `DIDBAN_ALLOW_ALL_ORIGINS=false`, and terminate TLS at the reverse proxy. Keep the database on the restricted application role. `DIDBAN_ALLOW_ALL_ORIGINS=true` is a temporary development setting for cross-origin testing. Production rejects this configuration.
- Upgrade an existing installation after taking verified backups of the database and private files. Use the Compose migration service or run `PYTHONPATH=apps/api .venv/bin/python -m didban.migrate` with the installation's settings and the API and worker stopped. Readiness checks require a compatible schema at startup.
- Create a coordinated backup outside the repository with `.venv/bin/python scripts/backup.py --mode compose --output /path/outside/repo/didban-backup`. It pauses the API and worker, writes `database.dump`, `private.tar`, and a `manifest.json` with checksums, the schema version, row counts, and the private file listing, and restricts the files to the current user. Keep restricted access to the backup.
- Rehearse restoration in a separate Compose project with `.venv/bin/python scripts/restore.py --mode compose --input /path/outside/repo/didban-backup --project didban-mali-restore --db-port 55441`. It refuses the source project and existing target volumes, then verifies checksums, schema version, row counts, private files, and application role access. Verify permissions and fixed report evidence together with these checks once those modules exist before accepting recovery.

## Verification

Start the Compose PostgreSQL service first with `docker compose up -d db`. The backend tests reset and migrate the isolated `didban_test` database.

```bash
PYTHONPATH=apps/api .venv/bin/python -m pytest apps/api/tests
PYTHONPATH=apps/api .venv/bin/python -m ruff check apps/api scripts
pnpm typecheck
pnpm lint
pnpm test
pnpm build
```

`pnpm test` runs the backend suite. There is no frontend test suite.

- Add no frontend tests. Verify frontend changes using the existing automated checks and the built-in Codex Browser. Use the existing frontend suite when it covers affected behavior.
- Reproduce and verify each bug fix through the affected workflow. Add a backend regression test when the bug exposes a meaningful coverage gap, such as an accounting invariant, permission boundary, or data integrity rule.
- Use restricted-role PostgreSQL to verify RLS, database constraints, concurrency, and migrations. Use non-production data for posting and integration tests.
- Check the affected UI in the built-in Codex Browser. Verify relevant desktop and mobile layouts, keyboard interactions, loading and error states, and reduced motion. Record the cases actually exercised.
- Generate the OpenAPI and fresh-install DDL snapshots from executable source with `.venv/bin/python scripts/generate_contracts.py` when their inputs change. Inspect the OpenAPI snapshot in `contracts/openapi.json`, the DDL snapshot in `database/schema.sql`, and the ORM registry in `apps/api`. Installed databases follow versioned migrations.
- Architecture tests in `apps/api/tests` will enforce dependency and retirement boundaries. See [Domain ownership](#domain-ownership) for responsibility boundaries. A source-level domain contracts module will record cross-domain contracts.
