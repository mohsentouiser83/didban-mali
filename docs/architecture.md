# Architecture and Development Guide

## Approved architecture for the commercial release

Approved December 12, 2026. Didban Mali is a modular application in a private installation. Deploy a web application, an API backed by PostgreSQL, and a separate background worker. Keep the financial effects of one operation in one database transaction. Run file processing, AI requests, external submissions and inquiries, and scheduled report delivery in the background. See [Current Status](current-status.md) for what has been implemented and verified.

### Domain ownership

| Domain | Owned data and decisions |
| --- | --- |
| Identity and access | Users, company memberships, roles, branch permissions, independent financial permissions, and messaging account pairing. |
| Company settings | Company legal and tax identity, branch tax units, fiscal-year start, display unit, document numbering and number issuance, and the letterhead and document templates under D24. Settings are versioned, and documents and reports keep the version they used. Fiscal periods themselves belong to the ledger. |
| Ledger and fiscal periods | Chart of accounts, versioned drafts, posted journals, reversals, opening and closing entries, fiscal periods, and period locks. All general ledger effects pass through its posting workflow. |
| Trade and counterparties | Customers and suppliers, terms and contracts, sales and purchase orders, invoices, discounts, returns, and open invoice balances. |
| Inventory and costing | Items and units, warehouses, reservations, receipts and issues, transfers, counts, FIFO layers, and valued stock movements. |
| Treasury and settlement | Cash, banks, checks, receipts and payments, allocations, and reconciliation. |
| Payroll, fixed assets, budgets, and taxation | Each area owns its models, domain rules, and access controls. Its accounting effects use the shared posting workflow. |
| Reporting, dashboards, and analysis | Report definitions, report versions, dashboards, metrics, and evidence references. Read ledger, inventory, and treasury data through the owning domain's contract. |
| Documents, AI, and integrations | Private source documents, extraction and proposals, background jobs, and connectors for Moadian, banking, POS, online sales, email, and messaging. Each connector owns its external contract, request identity, and delivery status. |

### Financial consistency, evidence, and access

- Use one shared posting workflow for the web application, API, and bots. Before committing, revalidate the current permission, fiscal period, exact draft version, balance, and applicable inventory or settlement capacity. Commit the journal and its related stock and settlement effects together. Repeated requests create one effect.
- Apply the [Iranian accounting and statutory basis](financial-rules.md#iranian-accounting-and-statutory-basis) through versioned financial rules and effective-dated statutory parameters. Preserve the applied rule and source version in journals, reports, and statutory outputs so prior results remain reproducible.
- Keep report values traceable to a ledger line or commercial or bank event, and to the original file and source row where applicable. Give the original file, interpretation revisions, posted journal, reversal, and report approval separate identities. Protect financial history during corrections and migrations.
- Keep work queue cases linked to source exceptions and approved actions. Store case ownership, due date, outcome, and forecast versus observed impact as evidence distinct from the ledger. For data readiness, return the applicable cutoff, source coverage, and reason with the result. For each close package, retain the exact approved statement versions, supporting entries, and evidence references with scoped access.
- Enforce company isolation in application services and at the database layer with company-scoped relationships and PostgreSQL row-level security. Apply the same permissions to reporting, downloads, worker jobs, and messaging workflows. Authorize access to private files through time-limited, revocable access.
- Resolve each member's effective permission from the company role, supported module actions, and applicable individual overrides. Expose both the result and its source to authorized administrators. Enforce the action at the API and service boundaries, including import confirmation and export generation and download. Retain separate checks for posting, report approval, and payroll confidentiality.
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
- Separate development, test, and production environments. Give database changes a versioned migration and validate upgrades on a representative copy before applying them to existing data. Verify recovery of the database, private files, and report evidence together.
- Cover financial arithmetic and inventory costs with numeric reference cases. Run local development and all automated backend tests on PostgreSQL started through Docker Compose (D21). Verify posting, concurrency, company isolation, and database migrations on PostgreSQL with the restricted application role. Test workflows in the built-in Codex Browser and test integrations in authorized service environments. Include duplicate requests, permission revocation, provider failure, and restoration in acceptance.
- Run a full commercial accounting period from migration through closing and reconcile the reports with the general and subsidiary ledgers. Satisfy the [complete commercial release scope and acceptance criteria](product.md#first-release-commitment). Determine capacity, response times, recovery time, and acceptable data loss from representative commercial workloads and measure them during acceptance.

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
| `docker-compose.yml` | Complete deployable stack: `db`, `migrate`, `api`, `worker`, and `web` in the `didban-day0` Compose project. |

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

## Compose, upgrades, and recovery

- Start from `.env.example`. Set `DIDBAN_WEB_ORIGIN` to the exact web origin and provide independent URL-safe values for `DIDBAN_POSTGRES_ADMIN_PASSWORD` and `DIDBAN_APP_DB_PASSWORD`. Validate with `docker compose config --quiet`, then start with `docker compose up -d`. Compose runs the migration service before starting the API and worker. The Compose project is `didban-day0`. Keep its volumes separate from the `didban-fresh`, `didban-mali`, and `didban-demo` volumes of earlier implementations.
- Provisioning of the first account arrives with the companies and financial access package. For production, set `DIDBAN_ENVIRONMENT=production` and `DIDBAN_PRODUCTION=true`, configure the HTTPS web origin, and terminate TLS at the reverse proxy. Keep the database on the restricted application role.
- Upgrade an existing installation after taking verified backups of the database and private files. Use the Compose migration service or run `PYTHONPATH=apps/api .venv/bin/python -m didban.migrate` with the installation's settings and the API and worker stopped. Readiness checks require a compatible schema at startup.
- Create a coordinated backup outside the repository with `.venv/bin/python scripts/backup.py --mode compose --output /path/outside/repo/didban-backup`. It pauses the API and worker, writes `database.dump`, `private.tar`, and a `manifest.json` with checksums, the schema version, row counts, and the private file listing, and restricts the files to the current user. Keep restricted access to the backup.
- Rehearse restoration in a separate Compose project with `.venv/bin/python scripts/restore.py --mode compose --input /path/outside/repo/didban-backup --project didban-day0-restore --db-port 55441`. It refuses the source project and existing target volumes, then verifies checksums, schema version, row counts, private files, and application role access. Verify permissions and fixed report evidence together with these checks once those modules exist before accepting recovery.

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
