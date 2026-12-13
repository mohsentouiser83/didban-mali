# Current Status

## Day-zero baseline

The user approved this planning baseline on December 12, 2026. The commercial release plan starts at day zero. Implementation, testing, and acceptance of each capability are tracked from this baseline. D18 resets the repository to this baseline on December 13, 2026. No implementation exists yet.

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
| Architecture | Approved. The plan uses a modular application, PostgreSQL, and a separate background worker. See [Architecture and Development Guide](architecture.md#approved-architecture-for-the-commercial-release). |
| Acceptance execution plan | D17 sets the regulatory verification process, the Telegram, Bale, and Moadian acceptance path, and manufacturing delivery after the complete commercial release. Regulatory review, authorized provider access and verification, and manufacturing acceptance remain execution work. See [Execution decisions for acceptance](backlog.md#execution-decisions-for-acceptance). |
| Implementation and verification | Begin tracking build and test status from day zero. Record the evidence and exact scope for each completed verification. |
| Release acceptance | Pending. Acceptance requires a complete commercial accounting period from opening balances through closing, with the approved workflows and controls demonstrated end to end. |

## Release gate

The first release is the complete commercial product. There is no MVP release. The full-period acceptance run must verify the approved workflows and reconcile the general ledger, subsidiary records, and reports with their source evidence. See [Release Acceptance](product.md#release-acceptance).
