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
| Implementation and verification | Tracked from day zero. The Stage 1 "Application and environments" and "Companies and financial access" packages are in progress. See [Stage 1 progress](#stage-1-progress). |
| Release acceptance | Pending. Acceptance requires a complete commercial accounting period from opening balances through closing, with the approved workflows and controls demonstrated end to end. |

## Stage 1 progress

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

## Release gate

The first release is the complete commercial product. There is no MVP release. The full-period acceptance run must verify the approved workflows and reconcile the general ledger, subsidiary records, and reports with their source evidence. See [Release Acceptance](product.md#release-acceptance).
