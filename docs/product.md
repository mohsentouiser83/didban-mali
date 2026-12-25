# Product and Scope

## Product definition

Didban Mali is complete accounting software for all company types, including manufacturing companies. Its product scope includes AI-assisted financial analysis, custom reports that can become dashboards, an intelligent assistant, and bots across messaging platforms. The user approved this product definition on December 12, 2026, in decision D01. See [Financial Rules and Approved Decisions](financial-rules.md#approved-decisions).

## Users and needs

| User | Core need |
| --- | --- |
| Finance manager or accountant | Run daily accounting, reconcile transactions, review and post journals, and close financial periods. |
| Advisor or external accountant | Review financial data across authorized companies, investigate discrepancies, and act within company-scoped permissions. |
| Owner or executive | Understand results, cash position, receivables, payables, and the evidence behind significant changes. |
| Viewer | Read the information permitted by their assigned accesses. |

A company can keep its primary books in Didban Mali. It can also use data from other accounting systems for analysis and control. Both uses depend on traceable financial data, company isolation, and current permissions.

## Product capabilities

| Area | Scope |
| --- | --- |
| Accounting | Chart of accounts, journals, financial periods, purchases and sales, receivables and payables, receipts and payments, banking, checks, inventory, payroll, reconciliation, and financial reporting. Company-specific workflows are defined separately. |
| Financial analysis | Examine revenue, expenses, profit, cash, receivables, and payables. Compare periods and explain changes using source evidence. Cash forecasts and scenarios remain distinct from actuals. |
| Reports and dashboards | Build and save custom reports, use them as dashboards, and export supported reports. Control the source, period, and approval version. |
| Intelligent assistant | Answer questions, explain results with evidence, and perform operations the user is authorized to perform in the application. Apply the same review, confirmation, and approval workflows. |
| Messaging bots | Access permitted features through bots in messaging platforms. Confirm multi-platform scope and capabilities channel by channel. |
| Specialized inputs | Enter transactions directly and use dedicated import or intake workflows. Preserve source evidence, validate input, and ask for clarification when ambiguity prevents a valid result. |

## Operating model

- Each organization has a private installation with multiple isolated companies. Accounts are created or invited by an administrator. The product uses Persian RTL, with the approved experience in [Design](../design.md).
- Company membership controls access. Posting, report approval, reconciliation, and confidential payroll access follow the applicable rules in [Financial Rules and Approved Decisions](financial-rules.md).
- The active scope is commercial and manufacturing under D09. Commercial companies remain the first release profile. Preserve the services definition for later use. See [Company profiles beyond the first release](#company-profiles-beyond-the-first-release).
- Iranian accounting standards and applicable domestic laws and regulations govern every profile. This includes accounting treatment, financial statements, payroll, insurance, and statutory filing. See the [Iranian accounting and statutory basis](financial-rules.md#iranian-accounting-and-statutory-basis). The full list of messaging platforms remains open. See [Backlog](backlog.md#other-product-decisions).
- Check the actual support and verification limits of a capability in [Current Status](current-status.md).

## First release commitment

**The first public release must be a complete accounting product for commercial companies. There is no MVP release.** Every capability defined below is required for launch, including the operational, AI, reporting, automation, and support capabilities. The team may build and verify in stages. Internal milestones, demos, and pilots do not reduce the scope of the first release. Each profile-specific capability must be ready for the commercial profiles it serves, including multi-branch, multi-warehouse, wholesale, retail, and online selling. Foreign trade includes foreign-currency accounting and revaluation under D20. The user approved this scope on December 12, 2026, in D02.

The product should help finance teams complete their work faster through a fluent interface, automation of repetitive work, and an intelligent assistant. Users should be able to create the report they need immediately, turn it into a dashboard, and send it by email or messaging. Competitive pricing is a product objective.

### Accounting and company management

| Area | Required capability |
| --- | --- |
| Company setup | Company, branches, warehouses, cashboxes, bank accounts, fiscal years, Jalali dates, rial and toman display, currencies and default exchange-rate sources, business and tax identities, numbering schemes, stationery, master data, and opening balances. |
| Accounts and financial dimensions | Account groups, general ledger, subaccounts, and floating detail accounts. Commercial chart templates, account nature and operational roles, and dimensions for cost centers, projects, branches, and sales channels. Allocate income and costs across dimensions and show unallocated amounts. |
| Journals and ledgers | Manual entries, templates, recurring entries, drafts derived from operations, attachments, review, and explicit exact-version approval. Preserve posted entries and correct by linked reversal and replacement. Provide account activity, journal, general and subsidiary ledgers, trial balance, and memorandum accounts. |
| Adjustments and close | Prepayments, advances, accrued costs and revenue, provisions, inventory adjustments, and allocation to relevant periods. Reconcile subsidiary ledgers with the general ledger. Support month-end and year-end checklists, opening and closing entries, period locks, and authorized reopening with reason and audit history. |
| Fixed assets | Acquisition and commissioning, asset identifiers, location and custodian, classification, depreciation, transfer, improvement, impairment, disposal, and scrapping. Report cost, accumulated depreciation, and carrying amount with links to journals. |
| Budgets and commitments | Versioned sales, purchase, expense, and cash budgets. Scenarios, budget checks when creating commitments, and actual versus budget comparisons with explainable variances by branch, project, and cost center. |

### Procurement, sales, and inventory

| Area | Required capability |
| --- | --- |
| Counterparties and contracts | Customer and supplier records, multiple roles for one party, contacts and addresses, payment terms, credit limits, price groups, contracts, guarantees, and commitment dates. Account activity, open items, and transaction and settlement history. |
| Purchase to payment | Separate goods and service invoice registers (D52–D53), direct goods invoice entry and inline attributable purchase cost drafts with linked inventory workflows (D56), service catalog and account selection, service supplier credits under D54, including foreign-currency invoices, assessed VAT, returns, claim settlement and revaluation under D55, requisitions, supplier quotes and comparison, purchase orders and approval, partial and full receipt, purchase invoices, and matching orders, receipts, and invoices. Cash and credit purchase, supplier advances, returns, supplier credits, purchase contracts, and payment schedules. Handle receipt before invoice and invoice before receipt. |
| Sales to collection | Pre-invoices (quotes), direct invoice entry with linked dispatch and independent approval (D56), invoice and return registers with direct return review, orders, stock reservation, credit checks, dispatch, partial and full delivery, and invoicing before or after delivery. Cash, credit, and mixed settlement, line and invoice discounts, promotional items, customer advances, partial and full returns, credits, and refunds. |
| Pricing and sales channels | Effective-dated retail, wholesale, and contract prices, tiered discounts, minimum margins, discount approval, and commissions. Connect branch sales, retail POS, and online orders to stock and channel settlements. |
| Item and warehouse operations | Items and services, groups, codes, barcodes, base and alternate units, and fractional quantities for goods sold by weight or length. Multiple warehouses and storage locations, receipt history and contextual receipt workflows within inventory (D56), issues, transfers, in-transit stock, counting, shortages, surpluses, write-offs, quarantine, and consignment. Lot, serial, and expiry tracking where applicable. Quantity and value cardex and negative-stock control. Each invoice is issued from one warehouse. One order can be fulfilled from several warehouses (D19). |
| Replenishment and stock control | Reorder points, stock minimums and maximums, lead times, suggested purchase or transfer, and shortage, slow-moving, and near-expiry reports. Distinguish on-hand, reserved, in-transit, and available stock. |
| Costing and profitability | Approved valuation methods, attributable costs, landed-cost allocation, and adjustments when final costs arrive. Posted cost of goods sold, returns at the applicable cost, inventory write-down and reversal, and margins after discounts and returns. |
| Import and export trade | Foreign orders, shipments and goods in transit, customs records, freight, insurance, clearance, landed cost, advances, letters of credit, settlement, and trading profit. Record foreign-currency documents, rate sources and versions, settlement differences, and period-end revaluation under [Foreign currency and revaluation](financial-rules.md#foreign-currency-and-revaluation). |

### Treasury, payroll, and statutory workflows

Under D65 and D68, Receipts and Payments (دریافت و پرداخت) opens authorized balances and documents in two direct lists. In «مطالبات و بدهی‌های باز», review upcoming and overdue invoices together, see separate receivable and payable totals, and start a receipt or payment from a row. In «اسناد دریافت و پرداخت», review receipts and payments chronologically, filter by direction and use the transfer tab for internal transfers. Select the document type when creating a draft. Invoice and counterparty links provide access to the underlying commercial evidence.

For rial bank transactions, enter the optional bank fee alongside the amount. Review the net deposit or total withdrawal before saving. For transfers from a bank account, open the linked fee document from the transfer details for separate approval.

In «شمارش صندوق», record the counted cash and compare it with the authorized book balance. Review the difference and prepare an adjustment when needed. Historical petty cash and standalone bank fee records retain their evidence and access controls.

| Area | Required capability |
| --- | --- |
| Receivables and payables | Separate invoice and ledger balances, aging, due dates, partial settlement, many-to-many allocation, advances, refunds, approved offsets, doubtful receivables, and collection follow-up with promises and next actions. |
| Cash and banking | Receipts and payments through bank, cash, terminals, gateways, and checks. Internal transfers, transaction bank fees, historical petty cash evidence, cash counts, channel settlement reconciliation, and statements of cash movements and available funds. |
| Checks, loans, and guarantees | Checkbooks, incoming and outgoing checks, due dates, endorsement, onward payment, clearing, return, replacement, cancellation, and supporting evidence. Loans, installment schedules, principal, interest, penalties, guarantees, and commitment reports. External services such as Sayad require suitable access and a supported integration contract. |
| Reconciliation | Bank to ledger, counterparty statement to ledger, invoices to settlements, POS and gateway sales to bank deposits, inventory valuation to the general ledger, and Moadian records to internal invoices. Detect duplicates, open items, amount and date differences, and many-to-many matches. Preserve evidence, decisions, corrective history, and case status. |
| Cash management | Period cash reports, check and commitment calendars, dated receipts and disbursements, daily balance forecasting, shortfall alerts, independent scenarios, and forecast-versus-actual review. See [Liquidity management](#liquidity-management). |
| Payroll | Personnel, employment contracts and amendments, attendance, overtime, leave, benefits, deductions, insurance, payroll tax, advances and loan installments, bonuses, severance, and final settlement. Preview, payslips, approval, accrual and payment journals, and bank payment files. Prepare the monthly insurance list and payroll tax list, preview and approve each list, export it in the applicable Iranian format, and retain the submission receipt and acceptance status when submitted. Enforce confidential payroll access. |
| Tax and electronic invoicing | Company fiscal identities and memory, effective-dated tax and exemptions, invoice validation, submission directly or through an authorized intermediary, and response tracking. Correction, cancellation, and returns, Moadian reconciliation, input tax credits and output tax liabilities, VAT outputs, electronic commercial books, and supporting records for filing and review. Validate external workflows, formats, and applicable requirements for the release period. |

### Reports, AI, and automation

| Area | Required capability |
| --- | --- |
| Standard reports | Balance sheet, income statement, cash flow statement, changes in equity, and supporting schedules. Reports for sales, purchasing, discounts, returns, item margins, stock valuation and movement, receivables and payables, checks, payroll, assets, tax, budgets, and branch performance. Period comparisons and drill-down to underlying entries. |
| Custom reporting | Select sources, filters, columns, grouping, formulas, measures, pivot tables, and charts. Preview and save personal or shared templates, use parameters, version and approve outputs, and export exact values in PDF, Excel, and CSV with Persian print layouts. |
| Report-to-dashboard | Turn a report and its components into a configurable dashboard. Arrange cards and charts, share period and branch filters, set visibility and access defaults, choose a fixed or live view, and show the data basis and timestamp. |
| Report delivery | Manual and scheduled delivery by email and supported messaging platforms. Select authorized recipients, send a secure link or approved attachment, and track delivery, failures, and retry outcomes. |
| AI-assisted reconciliation | Discover discrepancies, explain each likely cause with evidence, and suggest a corrective action. For example, identify an unmatched debit as a possible bank fee and prepare an expense draft for human review and approval. The first demonstration must show all three steps. |
| Intelligent intake | Extract and review data from invoices, receipts, PDF files, images, and spreadsheets. Suggest counterparties and accounts, identify likely duplicates, verify totals, and prepare drafts. Preserve field-level provenance and ask about ambiguous values. |
| AI-assisted analysis | Support daily financial management with separate commercial and manufacturing objectives and a shared priority on liquidity. See [AI-assisted financial management](#ai-assisted-financial-management). |
| Assistant and messaging bots | Provide a personal operational assistant in the application, Telegram, and Bale. Use text, voice, or files to answer questions and perform authorized operations. See [Personal operational assistant](#personal-operational-assistant). |
| Workflow automation | Recurring templates and posting suggestions, collection and payment reminders, discrepancy assignment, approval routing by designated authorized member and amount, scheduled report distribution, and rule execution history. Financial effects still follow the controlled posting and approval process. |

### Personal operational assistant

Approved December 12, 2026, in D15. Each user has a personal assistant in the application and can link their own Telegram and Bale accounts to use it privately. Conversation history, the active company, and in-progress actions are scoped to that user. Show the active company and let users switch among their authorized companies.

- In the application and both bots, support questions and operational requests from text, voice messages, and supported files. Provide evidence-backed answers, reports, and access to the operations the current user can perform in the application. Examples include creating or correcting invoices, recording receipts and payments, reconciliation, approval, and report delivery.
- Ask about ambiguous inputs such as a customer or warehouse. Where the underlying workflow requires review or confirmation, display the material details and obtain the required confirmation, including exact-version human approval for journal posting.
- Return the outcome and the record reference or an authorized application link. Use the same business workflows and permission checks across the web, Telegram, and Bale. A retry or repeated delivery of the same request produces one operation effect.

#### Multi-step assistant workflows

Approved December 12, 2026, in D16. Support these workflows in the application, Telegram, and Bale.

- **Batch action review.** Present each item as ready, potentially duplicate, or awaiting information. Let the user select which ready items to execute. Apply the normal permission and approval controls to every selected item.
- **Resume between a bot and the application.** Preserve unfinished work, files, answers, and the latest status in the same case. Let the authorized user resume it from an application link without repeating earlier steps.
- **Pending work.** Answer questions about items awaiting the user's action or approval using the existing finance work queue. For each authorized item, show its amount where applicable, the reason it is pending, and a link to review it.
- **Traceable receipts.** After execution, report which items were recorded, rejected, or are awaiting input or approval, as applicable. Include the record reference and authorized detail link for each available result.

### AI-assisted financial management

Approved in D12. Support the finance manager's workflow from data collection and reconciliation to issue detection, explanation, scenario comparison, action preparation, and follow-up. **Liquidity is a primary analytical objective for both commercial and manufacturing companies.** Each profile has its own drivers and measures.

| Commercial objective | Analysis and actions |
| --- | --- |
| Explain changes in gross profit | Separate the effects of sale prices, volumes, sales mix, discounts, returns, and purchase cost. Trace the result to invoice lines and the applicable inventory cost. |
| Evaluate margins by item, customer, and channel | Show margins after evidenced discounts, returns, fees, and allocated costs. Identify items with high sales and low margins and customers with strong sales and slow collections. Show costs still awaiting allocation separately. |
| Improve collections and credit review | Prioritize open invoices using balances, due dates, promised payment, collection history, and cash impact. Prepare follow-up actions and evidence for a credit-limit review. |
| Protect liquidity and release working capital | Explain forecast shortfalls using collections, checks, payroll, purchases, and payment schedules. Compare delayed receipts and revised payment timing. Identify cash tied up in slow-moving stock and receivables, and compare stock transfers, replenishment pauses, controlled discounts, and collection priorities. |
| Reconcile commercial cash flows | Detect discrepancies between bank, sales, terminals, and gateways. Explain potential fees, delays, aggregated deposits, and missing receipts with evidence. Prepare a corrective action or draft for review. |

| Manufacturing objective | Analysis and actions |
| --- | --- |
| Explain actual versus expected production costs | Break down material price and usage, labor rate and time, overhead, scrap, and subcontracting variances. Link the explanation to the order, stage, lot, and accounting evidence. |
| Control work in progress, waste, and rework | Identify aged orders, unusual work-in-progress balances, late costs, and completed orders with unresolved balances. Show normal and abnormal scrap, downtime, and rework by quantity and value. Identify missing evidence and prepare follow-up checks. |
| Explain overhead and capacity | Show utilized capacity, absorbed and unabsorbed overhead, and the effect of output volume on unit cost. Distinguish provisional and final costs. |
| Support production decisions and protect liquidity | Explain profitability by product and order. Compare make-or-buy, outsourcing, lot size, and input-price scenarios with stated assumptions and effects on margin and cash. Connect material purchases, payroll, and subcontractor payments to production, delivery, and collection schedules. Explain the cash impact of a delayed production order. |

- **Automatic work.** Refresh indicators, perform exact reconciliation under approved rules, surface exceptions and variances, run forecasts, and prepare draft periodic reports.
- **Evidence-backed suggestions.** Explain likely causes, prioritize cases, compare scenarios, and propose actions. Keep measured values, estimates, and assumptions distinct. Expose data gaps and unexplained variances.
- **Preparation for approval.** Prepare correction drafts, close checklists, draft budgets, management reports, and follow-up actions. Authorized users approve financial decisions and external actions through the applicable workflow.
- **Day-to-day outputs.** Provide a daily exceptions list with amount, urgency, evidence, and suggested action. Provide a weekly cash forecast and action list and a monthly review of actuals against budget, drivers of profit and cash movements, and unresolved close items. Support on-demand questions in Persian and saving the result as a report or dashboard.
- **Acceptance.** A reviewer can identify what happened, quantify the effect, trace the supporting evidence, and evaluate the proposed action. Reconcile variance components to the reported amount and preserve unknown or unexplained portions. The financial engine produces the amounts and the assistant explains them. Verify liquidity scenarios for both profiles using the [approved forecast rules](financial-rules.md#forecasts-and-reporting).

### Liquidity management

Approved December 12, 2026, in D13. Give the finance manager a daily view of **cash available today, the first projected shortfall, and actions ranked by their effect on the shortfall**. Keep the actual cash report for a financial period and the forward forecast as separately addressable destinations.

| Decision | Required capability |
| --- | --- |
| How much cash is usable today? | Show bank and cash balances, restricted funds, and usable cash separately. For each account, show the date of the latest verified balance and reconciliation status. Include uncleared incoming checks as expected receipts in the forecast. |
| When and by how much might cash fall short? | Provide a daily 30-day forecast with the first shortfall date and amount and the lowest projected balance and its date. Distinguish confirmed movements, expected collections, and scheduled payments. If coverage is incomplete, show known dated flows and leave the full projected balance unavailable. |
| Will cash fall below the operating floor? | Let the finance manager set an operating cash floor. Warn if projected available cash falls below that floor, even when it stays positive. Show the shortfall to the floor separately from any negative balance. |
| What causes the shortfall? | Drill from a forecast day into receipts and payments such as payroll, supplier obligations, and checks. Show the evidence and assumptions behind each amount and date. |
| Which action has the greatest effect? | Compare actions such as following up specific invoices, negotiating a payment date, or shifting a purchase. Show how each scenario changes the timing and size of the shortfall, and which assumptions and obligations limit the action. The manager approves any actual change through the applicable workflow. |

- **Commercial.** Explain cash tied up in inventory and receivables and identify which purchase, payment, or collection needs attention first.
- **Manufacturing.** Link material purchases, payroll, and subcontractor payments to production, delivery, and collection. Show whether a production delay shifts the expected receipt and whether payments due before delivery remain covered.

### Launch operations and usability

- **Migration.** Import the chart, counterparties, items, stock balances, account balances, open invoices, checks in progress, and fixed assets. Preview and validate the import, prevent duplicate effects, and reconcile opening balances to the prior system.
- **Everyday experience.** Fast Persian RTL interfaces, permission-scoped search, filters and saved views, keyboard shortcuts, bulk actions, printable invoices and reports, consistent forms, and preserved entry after errors. Keep the active company and period visible.
- **Access and audit.** Company and branch access, user-level module and action permissions, independent posting and report approval, payroll confidentiality, audit history for fields and journals, auditor access, and retention of original documents, report versions, and earlier approvals. See [Permissions and spreadsheet exchange](#permissions-and-spreadsheet-exchange).
- **Integrations.** APIs and batch imports and exports. Supported shop, POS, gateway, banking, email, messaging, and fiscal connections under authorized contracts. Keep synchronization state, duplicate prevention, failure recovery, and conflict resolution visible.
- **Operations.** Private organizational deployment, company isolation, tested backup and restore, data-preserving upgrades, queue and error monitoring, protection of financial data, AI cost and usage controls, and administrator activity records.
- **Onboarding and support.** Sample company in an isolated onboarding installation, migration guidance, access-based walkthroughs, printing and export documentation, and issue reporting that can reference the related entry or operation.

### Commercial production interface

Approved December 20, 2026, in D50.

- Production company creation offers the commercial profile until the manufacturing release is approved. Existing company records and authorized access remain available. Use a separate onboarding or test installation for sample companies and synthetic financial records.
- The company workspace opens the authorized dashboard and finance work. Under D53, the reconciliation workspace includes Moadian and VAT controls, accounting settings include VAT rules, and the report catalog groups accounting and analytical reports. Inventory contains availability, cardex, monitoring, and replenishment. The gear menu contains settings and the user's assigned accesses and branch scope. Installation administrators manage users and service diagnostics through installation administration. Company-wide AI usage requires installation administration, company settings view permission and all-branch access.
- Personnel management, employee contracts and payroll share one personnel register. Payroll retains its statutory workflows and confidential access rules. Group account configuration and company configuration in the gear menu, and standard reports, financial analysis and custom reports and dashboards within the reports workspace. Preserve dedicated workflow routes and document evidence.
- Enable new private messenger pairing only when its gateway is configured. Allow authorized users to revoke existing connections. Complete the authorized external verification required for release before offering live service capabilities.

### Permissions and spreadsheet exchange

Approved December 12, 2026, in D11. The access model was approved December 21, 2026, in D58 and updated December 22, 2026, in D59. These requirements apply across the active commercial and manufacturing profiles.

- **Exact access by user.** In company settings, an authorized administrator creates and edits named accesses, including the provided default accesses. Configure each business entity and its supported operations independently, including view, create, edit, delete, Excel import, export, approval, and posting where applicable. Assign any number of accesses to a company member using a multi-select field. Effective permissions are the union of their grants. Show effective permissions and contributing access names. Retain branch scope, independent financial and confidential payroll permissions, and server enforcement. Use assigned accesses as the only source of financial permissions. Additional record-level and field-level permission controls are outside D58. Preserve existing users’ effective permissions during migration.
- **Excel import for every main module.** Provide a downloadable standard Excel template for supported inputs in each main module. Also accept external workbooks with a different layout. Use AI to propose how sheets, headers, and columns map to the target data, then let the user review and correct the mapping. The standard template is an option for the user. Both paths start from the shared import control in the relevant table toolbar and include file selection, preview, row errors, duplicate checks, and confirmation. Apply financial entries through the approved draft and posting workflow.
- **Excel and PDF export for every data table.** Provide both formats for the authorized filtered result, including rows beyond the visible page. Preserve exact values and identifiers in Excel and provide a printable Persian RTL layout in PDF. Enforce export permission and company and confidential data controls on the server.

### Finance work queue, data readiness, and close package

Approved in D14. Apply these capabilities to the commercial and manufacturing profiles.

| Capability | Required behavior |
| --- | --- |
| Finance work queue | Turn a liquidity alert, discrepancy, draft awaiting approval, or close blocker into a trackable case in the affected workspace. Record its financial impact, evidence, owner, due date, action, and outcome. When a finance manager accepts a suggested action, track whether it was completed and compare the expected impact with the measured result when evidence becomes available. The related financial action remains subject to its own permission and approval. |
| Data readiness at the point of decision | Show the data cutoff and what is missing or unverified beside the affected result. For example, identify an unreconciled account or an invoice without a due date in the cash forecast, explain which result it affects, and provide access to the authorized correction or clarification workflow. Preserve the distinction between an unavailable amount and a true zero. |
| Period-close package for management and audit | Produce a versioned package for the closed period containing financial statements, resolved and open discrepancies, significant adjustments, approvals, and supporting evidence. Reopen the exact package later and trace each figure to its source. Use the existing permissions for the contents, sharing, and export. |

### Release acceptance

Run a representative full accounting period from migration and opening balances through closing. Cover purchase, sale, returns, settlement and checks, stock and costs, payroll, tax, reconciliation, and financial statements as connected workflows. Also exercise corrections after posting, external service outages, duplicate input, permission revocation, and backup recovery. The invoice, inventory movement, ledger, settlement, and report must reconcile to their source evidence. Separately verify applicable profile-specific workflows and authorized external integrations. **Launch requires acceptance of the full commercial scope described above.**

Use the [acceptance and traceability matrix](backlog.md#acceptance-and-traceability-matrix) to connect each release requirement to a test case, expected result, and verification evidence. Link regulated cases to the applicable Iranian reference and version.

## Company profiles beyond the first release

Approved December 12, 2026, in D05. Use one shared accounting core across company types, including the general ledger, treasury, payroll, fixed assets, taxation, report builder, and AI assistant. Add the workflows required by each activity profile. Companies with several activities can use those workflows in a shared company ledger with reporting by activity.

| Profile | Areas to define in detail |
| --- | --- |
| Manufacturing | The workflow scope and acceptance scenario are approved in D06. See [Manufacturing profile](#manufacturing-profile). |
| Services | D08 approves the [services profile](#services-profile), financial rules, and acceptance scenario. Further planning and delivery are deferred under D09. |
| Contracting and project-based operations | Deferred under D09. Topics for later definition include estimates and budgets, progress billing, advances and recovery, retention and guarantees, subcontractors, and project profitability. |
| Mixed activity | Deferred as a separate profile under D09. The longer-term design combines specialized workflows within one ledger with separate evidence and reporting by activity. |

Keep the full commercial first-release scope and its acceptance gate in D02. Manufacturing is the other active profile, with its approved scope and financial rules in D06 and D07. Under D17, dependent manufacturing implementation can proceed once the shared dependencies are verified. Manufacturing releases after the complete commercial profile and passes its own acceptance scenario. See [Execution decisions for acceptance](backlog.md#execution-decisions-for-acceptance). The long-term shared-core vision and approved services documentation are retained for later work.

### Manufacturing profile

Approved December 12, 2026, in D06. The profile covers the production cycle from planning through sale and period close. For each finished product, users can trace the materials consumed, usable output, production costs, and related ledger entries. It uses the shared accounting core and the same posting, company access, and evidence controls.

| Area | Approved capability |
| --- | --- |
| Bills of materials and routings | Versioned multi-level bills of materials for raw materials, components, and subassemblies. Define substitutes, standard quantities and permitted scrap, operations, work and machine centers, and standard times. Bind each production order to the applicable bill and routing versions. |
| Planning and supply | Support production for stock and against a customer order. Calculate material requirements using stock, open orders, and lead times. Show material and capacity shortages and suggest purchasing, inventory transfers, or production orders. |
| Production orders and execution | Approve and release production orders. Reserve and issue materials, record actual consumption and return excess, record labor and machine time and stoppages, support partial completions, and receive finished output. Record quantity and time variances with a reason and responsible person. |
| Manufacturing inventory and traceability | Track raw materials, work in progress, subassemblies, and finished goods separately. Trace lots and serial numbers from component to shipped product and from shipped product back to component for investigation and recall. |
| Quality and scrap | Record checks on incoming materials, during operations, and before releasing finished goods. Track inspection results, quarantine, repair and rework, normal and abnormal scrap, rejected goods, and by-products. Record disposition and its quantity and cost effects with supporting evidence. |
| Subcontracted production | Send materials to a subcontractor, track stock held there, verify consumption and surplus returns, receive output, match the subcontractor's service invoice, and assign its cost to the production order. |
| Production costing and posting | Collect direct material, labor, subcontracted service, and manufacturing overhead costs using an approved allocation basis. Transfer the cost of completed units from work in progress to finished goods and then to cost of goods sold on sale. Report actual cost against estimate and explain material, time, and overhead variances. |
| Manufacturing period close | Account for the progress and balance of open orders. Reconcile work in progress with the general ledger. Resolve or explain late costs and variances, and process adjustments within period controls. Trace production costs and cost of goods sold back to the order and supporting costs. |
| Reports, assistant, and automation | Report costs by product, order, and lot, alongside scrap, material shortages, capacity, and sales profitability. The assistant explains why a lot exceeded its estimate by linking the explanation to recorded material consumption, time, rates, or other costs. |

#### Manufacturing acceptance scenario

Run one order across two production stages with material issue and return, partial completion, scrap, and a subcontracted operation. Leave part of the order open at month-end and sell part of the completed output. Reconcile material quantities, work in progress, the cost of finished goods, cost of goods sold, and sales margin to source evidence. Confirm traceability through the order and ledger. D07 defines the [detailed manufacturing financial rules](financial-rules.md#manufacturing-financial-rules) and numeric acceptance case. The separate manufacturing release follows the complete commercial release under D17.

### Services profile

Approved December 12, 2026, in D08. Manage the lifecycle from contracting and service delivery through billing, collection, and contract profitability. Keep the contract amount, work performed, recognized revenue, amounts invoiced, and cash collected separately visible and reconcilable.

| Area | Approved capability |
| --- | --- |
| Service catalog and pricing | Define services and packages, hourly and unit rates, fixed and contract prices, and billing caps. Record rate effective dates and discount approval authority. |
| Contracts and service orders | Support one-time, time-based, milestone, recurring, and usage-based agreements. Record obligations, delivery and acceptance criteria, agreed prices, advances, payment terms, and versioned amendments. Track renewals, suspension, and termination. |
| Work and delivery | Record activities, time, service quantities, and delivery evidence against the contract, customer, responsible person, project, and cost center. Separate billable time, internal time, and rework. Approve timesheets and partial or full delivery. |
| Costs and resources | Attribute staff time, travel, consumables, subcontracted services, and reimbursable costs to the contract. Retain the budget, actual costs, commitments, and estimate to complete. |
| Billing and collection | Create fixed-price, time-based, milestone, recurring, or usage invoices as provided by the contract. Prevent duplicate billing. Apply advances, accept partial settlement, track customer credits and refunds, and follow up on open amounts through the shared receivables workflow. |
| Reporting, assistant, and automation | Report contract and customer profitability, worked and unbilled time, budget variance, deferred revenue, and collection risk. Remind users about renewals and prepare drafts for recurring billing. The assistant explains differences between revenue, invoices, receipts, and costs with source evidence. |

#### Services acceptance scenario

Verify a prepaid annual support contract alongside separate hourly work delivered before invoicing. Include a service credit, partial collection, and period close. Reconcile revenue, billing, collection, contract balances, and costs to source evidence using the [services financial acceptance case](financial-rules.md#services-financial-acceptance). Release timing remains a separate decision.
