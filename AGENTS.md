# Didban Mali repository instructions

## Start here

Use the [project documentation index](README.md#project-documentation). The five core documents are maintained in English.

| Task | Reference |
| --- | --- |
| Product scope, company profiles, and release requirements | [Product and Scope](docs/product.md) |
| Accounting rules, authority, and approved decisions | [Financial Rules and Approved Decisions](docs/financial-rules.md) |
| System boundaries, code map, local setup, and checks | [Architecture and Development Guide](docs/architecture.md) |
| Day-zero planning baseline and verification evidence | [Current Status](docs/current-status.md) |
| Work packages, priorities, and acceptance criteria | [Backlog](docs/backlog.md) |

- Didban Mali is complete accounting software with AI-assisted analysis, custom reports and dashboards, an intelligent assistant, and messaging bots. Commercial and manufacturing are the active profiles. The first public release is the complete commercial product. Development stages are internal milestones.
- Use the day-zero register for current decisions and executable source for current runtime behavior. The README points to the Git archive for historical research.
- Ask before changing document content. An explicit request to change a specific document or section authorizes that change. Record approved decisions with their date and scope, and keep affected contracts and backlog entries in sync with approval. Keep policy, implementation, and verification evidence distinct. Confirm unresolved product choices one at a time.
- Work in this repository. Use the environments in the development guide and keep their databases and private storage isolated. Preserve existing installation data and financial evidence. [Design](design.md) is the sole design reference.

## Financial and product controls

- Read the applicable financial rules before changing accounting behavior. Use the governing Iranian standards, laws, and effective period. Keep exact amounts and preserve source evidence, interpretation, and policy versions. Distinguish missing, partial, estimated, and verified values.
- Recheck current company membership, module and action permissions, and version on the server. Keep posting, report approval, reconciliation, and confidential payroll authority independent. Ownership alone grants neither posting nor report approval.
- Keep automatic journals as drafts until an authorized person approves the exact version. Apply dependent effects atomically and once across web, bots, retries, and concurrent requests. Preserve final journals, linked reversals and replacements, audited period locks, and fixed report versions. Archive sources with dependencies and follow the financial rules for permanent deletion.
- An essential clarification pauses its whole processing session server-side until a valid answer arrives. Use a focused shared Dialog. Dismissing it preserves the question, session state, and committed evidence. Missing coverage follows the partial-results rules.
- Route assistant-initiated operations through the same authorized workflows as the application. Recheck current user and company permissions and apply the existing confirmation and exact-version approval controls. Use test data and non-sending integrations during verification. Real financial posting, message delivery, or statutory submission requires explicit authorization.
- Company comparison, intercompany eliminations, the standalone processing-run list, and general file uploads are retired. Preserve document evidence, specialized imports, and report review. For a requested feature retirement, remove its entry points and dedicated executable code, tests, and generated contracts while preserving shared dependencies and audit evidence.

## Engineering

- Keep the codebase cohesive. Follow the established module boundaries, reuse shared implementations, and keep dependencies explicit. Use the normal application workflow and handle failures, permissions, and consistency across affected modules.
- Use pnpm for all JavaScript dependency and script commands. Do not use npm or npx.
- Keep the application deployable as a complete Docker Compose stack. Follow the [container deployment and recovery workflow](docs/architecture.md#compose-upgrades-and-recovery).
- Use only existing containers for all repository work, including development, testing, migrations, deployment and recovery. Never create or recreate a container, even temporarily or through scripts, Docker Compose, tools or delegated work. If a task requires a new container, stop that step and report the blocker. Preserve existing volumes and evidence. Approved December 27, 2026. This supersedes the December 24, 2026 exception for isolated verification.
- Verify bug fixes through the affected workflow. Add a backend regression test when it materially improves coverage of an important behavior or invariant.
- Keep web views focused on rendering and interaction callbacks. Put data access, transformations, and orchestration in hooks or services. Keep API routes focused on validation, authorization, service calls, and responses. Put financial rules and transaction boundaries in domain or application services and persistence in the data layer.
- Reuse focused shared modules. Use TypeScript types and Python annotations, validate external input, and keep secrets and sensitive records out of logs and unauthorized responses.
- Keep financial periods independently manageable and keep distinct business workflows addressable. Verify behavior through its normal entry points. Update the ORM registry and regenerate OpenAPI and fresh-install DDL when their runtime sources change. Follow the [verification commands](docs/architecture.md#verification).

## Frontend engineering

- Place every add, create or register action for the main list in the existing `PageHeader.actions` opposite the single page title, including tabbed and empty views. Use the same `justify-between` title row when the active tab changes. Keep these actions out of table toolbars, empty states and duplicate headings. Use the existing section title row for additions within a distinct secondary section. Verify one visible page heading and one action in the built-in browser at desktop and mobile widths. Approved December 24, 2026.
- Use shared tabs for switching between sibling views and sections throughout the project, including settings, dialogs and drawers. Keep Select for form values and report calculation inputs. Preserve authorized routes and existing navigation for distinct workflows. Do not duplicate unrelated workflow navigation as page action buttons. Approved December 22, 2026.
- Omit dedicated return-to-list buttons and links from all record and report detail pages, including settings. This applies to «فهرست …», «بازگشت به فهرست» and equivalent parent-register links, in headers and detail content. Preserve existing authorized navigation, contextual actions and links to specific related records and evidence. Approved December 22, 2026.
- Show authorized list data by default. Use table-header column filters for list filtering throughout the project, without separate dropdowns or prerequisite selections for row attributes. Approved December 20, 2026. Preserve required form inputs and report calculation scope controls.
- For every current and future table row with an authorized detail view, use the shared `TR.detail` to open that record's page, dialog or drawer from any non-interactive part of the row. Preserve the exact record, version and list context. Keep a keyboard-accessible detail action. Links, buttons, menus, selection controls, tree toggles and text selection must work independently. Verify row clicks and these controls in the built-in browser at desktop and mobile widths. Approved December 25, 2026 (D67).
- Place every table-specific export in its own shared table toolbar, including detail tables, reports, dialogs and drawers. Use `Table.actions` or `TableToolbarScope` with `TableExchange`; keep separate scopes for separate tables. Verify placement in the built-in browser. Approved December 22, 2026.
- Add no frontend tests. Verify frontend changes with the existing checks and the built-in Codex Browser.
- Before UI design or layout work, apply the [project UI/UX skill](.agents/skills/ui-ux-design/SKILL.md). [Design](design.md) defines the visual theme and shared component interaction patterns.
- Style the UI with Tailwind CSS and the existing design tokens. Use handwritten CSS only for a requirement that Tailwind and the shared primitives cannot meet. Keep any exception as small as possible and document why it is necessary. Reuse or extend the shared primitives in `apps/web/components/ui` for controls, overlays, tables, charts, and feedback. Keep native controls and overlay infrastructure inside those primitives.
- Preserve security and accessibility in every panel, including settings, dialogs, and drawers. Enforce data access and action permissions on the server. Verify accessible labels, keyboard use, focus, contrast, RTL, and reduced-motion behavior where applicable.
- Preserve field validation and values after submission errors, associate errors with their fields, and focus the first invalid field. Keep copy to concise labels, actions, data, validation and API errors, and material status. Show material limitations at the affected result. Keep chart gaps for missing values and render single-point series visibly.

## Navigation and verification

- Use the same full-width row styling for all top-level sidebar items of the same kind. A link with a separate disclosure button must look like one grouped row. Share the height, padding, icon and caret alignment, typography, corners, hover and active background. Keep both controls independently keyboard accessible. For every sidebar change, compare the affected row with adjacent peers in the built-in Codex Browser on desktop and mobile, including hover, active, keyboard focus and compact desktop states. Approved December 24, 2026.
- Keep reports as the direct sidebar link «گزارش‌ها», using the same full-width row, icon, spacing, hover and active styles as other direct sidebar items. Do not add a separate disclosure button or report submenus to the sidebar (reaffirmed December 21, 2026). Keep settings in the existing gear menu, with dedicated authorized routes and a shared navigation catalog. Use the gear categories for accounting, master data, analytical dimensions, company, users, files and sources, and automation and AI. Keep company configuration and branches under «شرکت», and user management, access profiles, and access audit history under «کاربران» as a separate category (approved December 22, 2026). Keep connection management separate within the gear menu. Avoid adding top-level navigation for auxiliary actions.
- Keep the cashflow period report and 30-day forecast separately addressable. Lead with the cash overview and open daily detail on demand. Keep receipt-history management contextual until a relocation is approved.
- Retain assistant conversations across routes in the same company and clear them on company or session change.
- Use the built-in Codex Browser for all project UI checks. Exercise affected and dependent views at desktop and mobile widths, relevant populated, empty, loading and error states, keyboard and focus behavior, and reduced motion. Check rendered charts and real transitions. Record the cases actually exercised. Source inspection and unit tests cannot establish live delivery, production financial acceptance, or browser verification.
- For generated PDFs, embed available IRANYekanX weights and ask before using a fallback. Use Persian RTL shaping and the digits appropriate to the document language. Default to A4 with 18–22 mm margins. Visually check important PDFs for clipping, direction, and font rendering.
