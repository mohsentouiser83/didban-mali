# Current Status

## Day-zero baseline

The user approved this planning baseline on December 12, 2026. The commercial release plan starts at day zero. Implementation, testing, and acceptance of each capability are tracked from this baseline. D18 resets the repository to this baseline on December 13, 2026. Stage 1 implementation started on December 13, 2026. See [Stage 1 progress](#stage-1-progress).

## Approved decisions

| Area | Status |
| --- | --- |
| Product scope | Approved. The first release covers the full commercial accounting scope, including AI-assisted analysis, custom reports and dashboards, the assistant, and messaging bots. See [Product and Scope](product.md#first-release-commitment). |
| Active company profiles | Commercial and manufacturing under D09. Commercial remains the first release. D06 and D07 approve the [manufacturing scope](product.md#manufacturing-profile) and [financial rules and acceptance](financial-rules.md#manufacturing-financial-rules). Other profiles are deferred. The approved [services definition](product.md#services-profile) is retained. |
| Financial rules | D03 and D04 define the approved commercial workflows. D10 requires verification against the [Iranian accounting and statutory basis](financial-rules.md#iranian-accounting-and-statutory-basis). D19 sets the invoice warehouse rule. D20 adds foreign-currency accounting and revaluation. Rule-level mapping and verification are pending. |
| Payroll, member permissions, and file exchange | D11 approves employment contracts, monthly insurance and payroll tax lists, individual module and action permissions, both Excel import paths for every main module, and Excel and PDF export from every data table. Track implementation and verification from the day-zero baseline. See [Permissions and spreadsheet exchange](product.md#permissions-and-spreadsheet-exchange). |
| AI-assisted financial management and liquidity | D12 approves distinct [commercial and manufacturing analytical objectives](product.md#ai-assisted-financial-management). D13 approves the [daily liquidity view, 30-day forecast, scenario comparisons, and configurable operating cash floor](product.md#liquidity-management). |
| Operational controls and release verification | D14 approves the [finance work queue, data readiness, and period-close package](product.md#finance-work-queue-data-readiness-and-close-package) and the [acceptance and traceability matrix](backlog.md#acceptance-and-traceability-matrix). Track verification evidence from the day-zero baseline. |
| Personal operational assistant | D15 approves per-user access in the application, Telegram, and Bale, with text, voice, and file input for questions and authorized operations. Implementation and channel acceptance are pending. See [Personal operational assistant](product.md#personal-operational-assistant). |
| Multi-step assistant workflows | D16 approves batch review, resuming work between the bots and application, pending work queries, and traceable receipts. Implementation and acceptance are pending. See [Multi-step assistant workflows](product.md#multi-step-assistant-workflows). |
| Company settings | D24 sets the fiscal year start, rial default display unit, numbering by document type, today's Tehran date as the new-document default, letterhead and per-document-type templates, and legal or natural-person identity with branch tax units. Identifier and fiscal requirements are verified under D10 before acceptance. See [Approved decisions](financial-rules.md#approved-decisions). |
| Installation administrator and company membership | D23 keeps company creation separate from membership. An installation administrator manages access for every active company but needs an explicit membership and role for financial data. See [Approved decisions](financial-rules.md#approved-decisions). |
| Architecture | Approved. The plan uses a modular application, PostgreSQL, and a separate background worker. See [Architecture and Development Guide](architecture.md#approved-architecture-for-the-commercial-release). |
| Acceptance execution plan | D17 sets the regulatory verification process, the Telegram, Bale, and Moadian acceptance path, and manufacturing delivery after the complete commercial release. Regulatory review, authorized provider access and verification, and manufacturing acceptance remain execution work. See [Execution decisions for acceptance](backlog.md#execution-decisions-for-acceptance). |
| Implementation and verification | Tracked from day zero. The Stage 1 "Application and environments" and "Companies and financial access" packages are in progress. See [Stage 1 progress](#stage-1-progress). Stage 2 receivables and payables settlement is in progress. See [Stage 2 progress](#stage-2-progress). |
| Release acceptance | Pending. Acceptance requires a complete commercial accounting period from opening balances through closing, with the approved workflows and controls demonstrated end to end. |

## Stage 1 progress

The earlier package sections record their original verification runs. See the [consolidated Stage 1 handoff](#consolidated-stage-1-handoff) for the current technical results and outstanding acceptance work.

### Application and environments

Status: in progress. Implemented December 13, 2026, on branch `chatbox/stage1-application-environments`. The package is not accepted until the open items below are closed.

| Area | Implemented scope |
| --- | --- |
| API | FastAPI application with `/api/health/live` and `/api/health/ready`. Readiness requires the database schema version to match the latest migration. Environment settings separate development, test, and production. Production rejects a non-HTTPS origin and inconsistent environment flags, and disables the OpenAPI and docs routes. |
| Worker | Separate `python -m didban.worker` entry point and Compose service (D22). It claims due outbox messages and processes each inside its company scope, with bounded retry and permanent failure. |
| Database | PostgreSQL 17 through Compose (D21). Versioned SQL migrations with checksums and an advisory lock, applied by `didban_owner`. The API and worker use the restricted `didban_app` role. The outbox has company-scoped row-level security and a unique request identity per company and topic. |
| Web | Next.js 16 and TypeScript Persian RTL shell with the approved tokens, motion tokens, reduced-motion handling, IRANYekanX weights 400–800, and the base `Button`, `ButtonLink`, `Badge`, `Panel`, and `PageHeader` primitives. The system status page reads API readiness. |
| Operations | Compose project `didban-day0` with `db`, `migrate`, `api`, `worker`, and `web`. Coordinated backup and separate-project restore rehearsal scripts. Generated `contracts/openapi.json` and `database/schema.sql`. |

### Verification evidence

Environment: macOS arm64, Docker Desktop 29.10.1, Compose v5.8.1, Python 3.12.16, Node.js 22.16.0, pnpm 12.16.1, PostgreSQL 17 Alpine image running under amd64 emulation.

| Case | Result |
| --- | --- |
| Backend suite on Compose PostgreSQL with the restricted role | 27 passed. Covers migrations, rerun and checksum protection, role restrictions, RLS isolation between two companies, request identity, worker success, retry, permanent failure and rollback, readiness, settings validation, SQLite rejection, the worker and HTTP import boundary, and the ORM registry against migrated tables. |
| Static checks | `ruff check apps/api scripts`, `pnpm typecheck`, `pnpm lint`, and `pnpm build` passed. |
| Compose deployment | `migrate` applied 0001 and 0002 and exited 0. `api` reported healthy with readiness `ok` at schema 0002. `worker` started and processed a `system.ping` message to `succeeded` in one attempt. `web` returned HTTP 200 with `lang="fa"` and `dir="rtl"`. |
| Backup and restore rehearsal | A coordinated backup with one private file and one outbox row wrote `database.dump`, `private.tar`, and `manifest.json` with owner-only permissions, and the paused services resumed. Restore into the separate `didban-day0-restore` project verified checksums, schema 0002, row counts, private files, and `didban_app` access. Restoring into the source project and writing a backup inside the repository were refused. The rehearsal environment was removed afterward. |
| Browser review | Status page reviewed in the built-in browser at 559 × 826 px, below the `md` breakpoint. Verified RTL, IRANYekanX at weights 400 and 500 with `font-synthesis: none`, a 24 px / 500 page title, 14 px body text, token colors, the status label beside its color, the reduced-motion rule, and no horizontal overflow. A missing ZWNJ in the page description was found and fixed. |

### Open items for this package

- Review the status page at a desktop width of at least 768 px. The built-in browser panel offered only a 559 px viewport.
- Emulate reduced motion in the browser instead of checking only the CSS rule. Keyboard order has no cases yet because the page has no interactive controls.
- Enter the six-digit IRANYekanX license code in `apps/web/app/fonts/iranyekanx/FontLicense.txt` as the font license requires.
- Use a native arm64 PostgreSQL image on Apple silicon to avoid emulation.
- First-account bootstrap is implemented by the one-time installation setup in [Companies and financial access](#companies-and-financial-access).

### Companies and financial access

Status: in progress. Implemented December 13, 2026, on branch `chatbox/stage1-companies-access`. The identity, company, membership, and access core is committed. The HTTP routes, web views, and the work below are not yet committed. The package is not accepted until the open items below are closed.

| Area | Implemented scope |
| --- | --- |
| Identity and sessions | One-time installation setup creates the organization and first installation administrator. Passphrase sign-in with lockout, HTTP-only session cookie, sign-out, and an origin and request-header check on state-changing requests. Installation administrators create users. |
| Companies, branches, and memberships | Commercial and manufacturing company profiles. Branch create and edit with version checks. Memberships with role, branch scope (all or selected branches), activation, and version checks. Migration 0003 adds the identity and access tables, with forced company-scoped row-level security on branches, memberships, membership branches, permission overrides, and the access audit. |
| Permissions | Catalog by module and action: view, create, edit, delete, import, export, approve, and post where supported. Role defaults for finance manager, advisor, owner, and viewer. Explicit member allow or deny overrides take precedence and each effective permission reports its source. Posting, report approval, reconciliation, and payroll are separate permissions. Ownership grants none of them, and the viewer role has no payroll access. Every request rechecks current membership, permissions, and branch scope on the server. Non-members receive not found. Installation administrator access follows D23. |
| Jobs | A job rechecks the requesting user's current authority in the message's company scope when it runs. Revoked or missing authority fails the job permanently. |
| Audit | User, company, branch, membership, and permission changes are recorded with actor and time and listed per company. |
| Web | Setup, sign-in, company list, company workspace, installation users, members and member detail with permission overrides, branches, and access audit. Settings open from the gear menu with search over authorized entries. Shared `Dialog`, `TextField`, `SelectField`, table, state, and toast primitives. |
| Contracts | `contracts/openapi.json` regenerated with the access routes. `database/schema.sql` regenerated with no change. |

#### Verification evidence

| Case | Result |
| --- | --- |
| Backend suite | 55 passed on Compose PostgreSQL, including 19 access service tests and 8 access API tests. A regression test verifies that duplicate user and duplicate member conflicts name the `email` field. |
| Static checks | `ruff check apps/api scripts`, `pnpm typecheck`, `pnpm lint`, and `next build` passed. |
| Browser review, forms and dialogs | Built-in browser against an isolated API and web stack on the `didban_test` database. Setup, company, installation user, member, branch create, branch edit, and settings dialogs were exercised. Verified field errors tied to their controls, focus on the first invalid field, preserved values after server errors, busy submit state, modal dialogs, initial focus, Escape and close returning focus to the opener, settings search filtering and its empty result, and redirect to the workspace after setup and company creation. |
| Defects found and fixed | Focus on the first invalid field depended on an animation frame. Dialog initial focus ran before `showModal` and lost the opener. Escape did not close dialogs reliably. A conditionally rendered dialog did not return focus on unmount. A duplicate email conflict was not attached to the email field. Each fix was rechecked in the browser, except the email field attachment, which is covered by the backend test only. |
| Browser review, narrow width | At 559 × 804 px, below the `md` breakpoint: setup, companies, company dialog, workspace header, and branches with a long branch name have no horizontal overflow. Inputs, buttons, and header controls are at least 44 px high. The branch table scrolls inside its own container. RTL, `lang="fa"`, and IRANYekanX were confirmed. |
| Reduced motion | The global `prefers-reduced-motion: reduce` rule is present in the built CSS and covers the only active animation (`page-reveal`, 0.28 s). The built-in browser cannot emulate the preference. |

#### Open items for this package

- Recheck in the browser that a duplicate email error appears on the email field after restarting the verification API with the current code.
- Exercise the member detail permission overrides, effective-permission sources, membership deactivation, and the access audit page in the browser.
- Run the backlog acceptance case with different rights for two users in one company and a third in another company, including revoked import, export, posting, and payroll access.
- Review desktop widths of at least 768 px and emulate reduced motion in a browser that supports it.
- Commit the HTTP routes, web views, regenerated OpenAPI contract, D23, and this record.

### Fiscal periods and annual locks

Implemented on December 13, 2026, as the first part of the periods, journals, and posting package. The annual lock and report date-range decision is recorded in [Approved decisions](financial-rules.md#approved-decisions). The financial posting and report workflows remain open for acceptance.

| Case | Result |
| --- | --- |
| Fiscal-period workflow | Company members with the applicable permissions can create an annual period and review its history from accounting settings. Closing and reopening require the current version and a reason. The history preserves the actor, version, time, and reason. Creating the first period freezes the fiscal calendar in the same transaction. |
| PostgreSQL verification through migration 0006 | 123 backend tests passed on isolated Docker Compose PostgreSQL with the restricted application role. The period API test verified inclusive Jalali year boundaries, calendar locking and rollback, company isolation, permission denial, duplicate years, required reasons, stale updates, and preservation of history after reopening. |
| Browser verification | The built-in Codex Browser exercised the empty list, period creation with Persian digits, field validation, duplicate-year errors, closing, reopening, and history at 1180 × 820 and 390 × 844. Keyboard navigation, initial and returned focus, RTL, and the absence of page-level horizontal overflow at 390 px were checked. Reduced motion was not emulated. |
| Build and contracts | Type checking, linting, and web build passed. OpenAPI and fresh-install DDL were regenerated for the fiscal-period change. |

Financial posting against a closed period, opening-balance imports, and report date ranges require verification through their own workflows.

### Consolidated Stage 1 handoff

December 13, 2026. The representative commercial-company checkpoint was exercised from company setup and a private opening workbook through exact-version posting, correction, and report reconciliation. The shared core supports both active company profiles, with the approved starting chart for commercial companies. Formal financial and provider acceptance remains open as described below.

| Area | Implemented and exercised scope |
| --- | --- |
| Application and recovery | Built and started the complete Compose stack with native ARM64 PostgreSQL 17 in a separate project. The migration service applied schema `0010`, the restricted API returned ready, the web served the Persian workspace, and the worker processed a real test workbook. The coordinated backup and separate-project restore matched table counts and the private source file. |
| Company access and settings | The browser exercised the active company and period, gear navigation, a finance manager, a read-only viewer, an owner, and an unrelated company member. A viewer had no create, import, or export controls. An unrelated member could not open the first company's journals. An owner applied an individual denial and verified its effective source and the audit event. The installation administrator deactivated the test viewer, whose company list and direct route then denied company access. Duplicate-email validation focused the email field and preserved the entered name. Backend tests cover current permission revocation, branch scope, approval, posting, payroll confidentiality and installation authority. |
| Chart, master data, and currencies | Versioned commercial chart with 133 accounts, manual and initial custom chart setup, subsidiary detail positions, role mapping, company master records and analytical dimensions, and configured currencies with default rate sources. The browser built the commercial chart, created a project and saved the USD manual rate source. The tests cover the restricted role, branch-scoped master records, stale changes and chart identity after posting. |
| Periods, journals, and reports | Audited annual periods, exact rial and toman amounts, opening and manual drafts, provenance when copying a posted journal as a template, exact-version posting, linked reversal and replacement, and trial balance, journal/account activity and dimension reports. Tests cover a closed period, explicit report dates spanning annual periods, concurrent approvals, retry, and independent company, branch and payroll scope. |
| Evidence and Excel | Specialized templates and external-workbook mapping, worker-backed preview, reviewed versions, row errors and duplicate detection, safe repeated confirmation, protected source bytes, and creation of a journal draft from reviewed opening rows. The model-proposal test uses a non-sending mapper and requires explicit review before import. The default installation offers header matching and user-reviewed mapping while the AI connection is unavailable. |
| Table output | Current server-side export authority controls XLSX and PDF. Reports and journal exports use the authorized filter and exact amounts across result pages. The ten company settings and access lists use their module export permissions. Persian PDFs use A4 with 20 mm margins. The portrait dimension, landscape trial balance with long amounts, and multi-page ledger were visually inspected. Poppler verified that the four bundled IRANYekanX weights are embedded with Unicode maps. The user directed the use of the bundled weights with the license-code field left blank. The Compose API image supplies the PDF renderer's native Pango dependencies. |
| Integration contracts | Durable company-scoped request identities and versioned lifecycle events for bank, store, POS, gateway, fiscal, email, messaging, and AI capabilities. Non-sending tests exercise renewal, stable request identity, permission revocation, and matched inquiry for an unknown fiscal result. |

Approved December 13, 2026. A current installation administrator who may view the installation-wide users list may export that same list to XLSX or PDF. This approval applies to the installation directory. Company access and financial exports continue to use their company-scoped authority.

The final backend suite passed 147 tests with the restricted role on native Compose PostgreSQL 17. Ruff, TypeScript, ESLint, the production web build, and the complete Compose rebuild passed. OpenAPI and fresh-install DDL were regenerated. A restored stack returned the same posted opening journal, byte-identical workbook, `1002.5` rial on each side of the trial balance, and valid XLSX and PDF exports.

#### Reference amounts and browser evidence

- The workbook provided `100.25` toman on one side and `1002.5` rial on the other. The browser preview showed two ready rows and confirmation created one draft. Exact-version approval produced `JV-1405-000001` for `1002.5` rial on each side with a link to the original workbook.
- The next draft used two debit lines totaling `1500` rial and a `1500` rial credit. Approval assigned `JV-1405-000002`. The subsequent correction produced `JV-1405-000003` and `JV-1405-000004` for the reversal and `2100` rial replacement. The trial balance showed closing debits of `1752.5` and `1350` rial and a closing credit of `3102.5` rial. Account activity linked all four records. The one-day opening report returned only `1002.5` rial per side, and the annual dimension report displayed the unallocated result.
- The built-in Codex Browser exercised the functional workflow at `1180 × 820` and `390 × 844`. Verified Persian RTL, no page-level horizontal overflow in the tested setup, journal, project, and report pages, internal table scrolling, loading and empty states, invalid-field focus, the safe initial confirmation focus, Escape and focus return, and downloading the journal PDF with the selected fiscal year and posting status intact. The browser exposes visibility and viewport controls and did not emulate the operating system's reduced-motion preference.
- Copied a posted journal into an editable template draft. Two browser tabs edited the same version. The second showed the new server version and preserved its entered description. After review, saving produced version 3 and kept the journal as a draft. The installation administrator downloaded both directory formats in the browser, and the finance company member's navigation omitted the installation list.

#### Preliminary Iranian rule-to-source mapping

The references below start the D10 crosswalk. Qualified local review must confirm the applicability, effective period, exceptions, and evidence for the intended entity and release period.

| Rule and source | Stage 1 reference case |
| --- | --- |
| Direct Taxes Act, Article 155. The available consolidated text distinguishes the default Farvardin tax year and the statutory fiscal year of eligible legal persons. [Enacted text and amendments](https://law-ir.ir/law/cat/1668/) | Exercise the default fiscal year, a different approved Jalali start month, inclusive dates, and the fiscal year identifier used for numbering under D24. Confirm statutory applicability separately from application numbering policy. |
| Commercial Code, Articles 6–8 and 13, adopted in 1311. These provisions identify the journal and general ledger and address chronological entries and retention. [Published statutory text](https://adlio.ir/law/%D9%82%D8%A7%D9%86%D9%88%D9%86-%D8%AA%D8%AC%D8%A7%D8%B1%D8%AA-%D9%85%D8%B5%D9%88%D8%A8-1311-02-13/) | Trace registered journal dates and account movements, then reproduce the original and the linked correction from their stored versions. Confirm current electronic-books requirements as part of the statutory output work. |
| Audit Organization, Accounting Standards 1 and 34, applicable to periods starting from 1398/01/01 in the published versions. Standard 1 covers classification and comparative presentation, and Standard 34 covers error correction and applicable prior-period restatement. [Standard 1](https://hesabgaranpishtaz.ir/wp-content/uploads/2023/12/1.pdf) · [Standard 34](https://hesabgaranpishtaz.ir/wp-content/uploads/2023/12/34.pdf) | Map the chart groupings and trial-balance rows to the later statement layouts. Preserve the accounting evidence for a correction and verify comparative presentation and restatement in the applicable reporting package. |
| Audit Organization, Accounting Standard 16, revised in 1400 and effective for periods beginning in 1401 in the published version. [Published Standard 16](https://persianacc.ir/%D8%A7%D8%B3%D8%AA%D8%A7%D9%86%D8%AF%D8%A7%D8%B1%D8%AF-%D8%AD%D8%B3%D8%A7%D8%A8%D8%AF%D8%A7%D8%B1%DB%8C-%D8%B4%D9%85%D8%A7%D8%B1%D9%87-16-%D8%AC%D8%AF%DB%8C%D8%AF/) | The current case configures a default rate source. Initial recognition, period-end rates, documented alternatives and advances require their D20 financial cases in Stage 3. |
| Central Bank Act, amended Article 58. The enacted text gives the Bank responsibility for announcing the start of the currency transition. [Published promulgation](https://kargozin.com/wp-content/uploads/2025/11/%D9%82%D8%A7%D9%86%D9%88%D9%86-%D8%A7%D8%B5%D9%84%D8%A7%D8%AD-%D8%A8%D9%86%D8%AF-%D8%A7%D9%84%D9%81-%D9%85%D8%A7%D8%AF%D9%87-%DB%B5%DB%B8-%D9%82%D8%A7%D9%86%D9%88%D9%86-%D8%A8%D8%A7%D9%86%DA%A9-%D9%85%D8%B1%DA%A9%D8%B2%DB%8C-%D8%AC%D9%85%D9%87%D9%88%D8%B1%DB%8C-%D8%A7%D8%B3%D9%84%D8%A7%D9%85%DB%8C-%D8%A7%DB%8C%D8%B1%D8%A7%D9%86-1.pdf#page=2) | The reference amounts use the unit convention approved in D24. Confirm transition terminology, effective dates, and historical amount handling against the official notice for the intended release period. |

#### Outstanding acceptance work

- Obtain qualified Iranian accounting review of the D10 crosswalk, including identifier formats, commercial chart classification and the governing releases and effective periods. Complete the applicable statutory evidence with the owning workflows.
- Arrange authorized AI, Telegram, Bale, and Moadian test access under D17. Record actual service outcomes separately. The non-sending cases establish the adapter and lifecycle controls.
- Exercise reduced motion through a browser environment with an emulation or preference control. Extend the case matrix to the remaining per-view visual and interaction states.
- Complete opening inventory, receivables and payables, checks and fixed assets with their owning modules. Exercise their accounting effects and the relevant reporting and fixed-version approval packages in the later phases.

## Stage 2 progress

### Receivables and payables settlement

December 13, 2026. The backend for customer receipts and supplier payments is implemented and exercised through the API. Formal acceptance of the Receivables and payables package remains open as described below.

| Area | Implemented and exercised scope |
| --- | --- |
| Records and schema | Migration `0021` adds `settlements`, `settlement_allocations`, and `settlement_postings`. Each settlement has a direction, receipt or payment, and the routes for one direction return 404 for a settlement of the other. OpenAPI and fresh-install DDL were regenerated. |
| Allocation and advances | A settlement allocates whole-rial amounts to posted invoices of the same counterparty dated on or before the settlement, at most once per invoice. An allocation above the invoice's open balance is rejected on its field. The unallocated remainder is recorded as a customer advance (`30301`) or a supplier advance (`10601`). |
| Exact-version posting | Preparation creates a journal draft with review evidence. Posting requires the settlement, journal approval, and journal posting permissions and the exact version and digest. The generic journal posting route rejects a settlement draft with 409. Under the invoice locks, posting rechecks the counterparty references, each open balance, the allocated and advance amounts, and the account mappings. A change rolls back the journal and its number. |
| Concurrency and retry | Posting takes the settlement lock and a lock on each allocated invoice in a fixed order. Two receipts that each claim `600` rial of an `800` rial invoice were posted concurrently. One posted and the other was rejected with 422 on its allocation and stayed a draft. Two concurrent posts of the same settlement returned the same result with one effect. |

#### Reference amounts

- Supplier payment: a `250` rial purchase invoice and a `300` rial cash payment. Allocating `251` rial was rejected. Posting `250` rial credited cash `300`, cleared the payable `30101`, and debited the supplier advance `50`. The open-items list showed no open balance, and a further allocation of `1` rial to the invoice was rejected.
- Concurrent customer receipts: after the winning `600` rial receipt, the trial balance showed `600` rial cash and `200` rial receivable. A `200` rial receipt then cleared the receivable to `800` rial cash, and the open-items list showed no open balance. Five repeated runs of the concurrency test passed.

The backend suite passed 202 tests. Ruff, TypeScript, and ESLint passed.

#### Open items for this package

- The tests exercise the cash-box instrument only. Exercise the other approved instruments with their treasury packages.
- Run the multi-invoice settlement case with safe reversal, and verify aging, refunds, approved offsets, allowances, and write-offs against the [Receivables and payables](backlog.md#stage-2-trading-warehouses-and-transaction-flow) criteria.
- No browser verification of settlement views is recorded.

## Release gate

The first release is the complete commercial product. There is no MVP release. The full-period acceptance run must verify the approved workflows and reconcile the general ledger, subsidiary records, and reports with their source evidence. See [Release Acceptance](product.md#release-acceptance).
