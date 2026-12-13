# Financial Rules and Approved Decisions

## Iranian accounting and statutory basis

**All accounting rules in Didban Mali must follow Iranian accounting standards and applicable domestic Iranian laws and regulations for the entity, transaction, and effective period.** The user approved this requirement on December 12, 2026, in D10. It applies to commercial and manufacturing and governs any additional profile when resumed.

- Use the applicable Iranian accounting standards issued by the Iranian Audit Organization for recognition, measurement, posting, presentation, disclosure, and period close. For existing stock, production, and revenue examples, verify the local requirements for inventories and revenue from customer contracts, including the applicable versions of Iranian Accounting Standards 8 and 43. Use international standards and vendor documentation as explanatory references only. Where they differ, apply the governing Iranian requirement. [Published Iranian accounting standards index](https://hesabgaranpishtaz.ir/accounting-standards-of-iran/) · [Iranian Accounting Standard 43, published text](https://hesabgaranpishtaz.ir/wp-content/uploads/2023/12/43.pdf)
- Use the applicable Iranian law, regulations, and official instructions for each statutory workflow. This includes the commercial books and filing requirements, direct and value-added tax, Moadian and electronic invoices, and payroll, labor, and social insurance obligations. For fiscal submissions, confirm the official form or interface version that applies to the entity and period. [Enacted Iranian Store Terminals and Taxpayers System Law](https://law-ir.ir/law/cat/1769/)
- Before accepting a rule or statutory output, record the issuing authority, reference and relevant provision, version or publication date, effective period, scope and exceptions, and the expected outcome in a test. Apply rates, thresholds, exemptions, filing formats, and deadlines from the correct effective period. Where Iranian rules allow a policy choice, record the selected policy separately. Recheck earlier product rules and examples against the applicable domestic references before acceptance.
- Preserve the rule and source version used by each posting, report, and filing. Apply changes through an effective-dated version and an approved transition. Review the applicable Iranian basis and evidence with a qualified local accountant or the authorized statutory test process as appropriate. Record that verification separately from product approval.

## Money, dates, and evidence

- Use exact decimal arithmetic and canonical IRR. The approved input units are rial and toman. Convert one toman to ten rial and preserve the original amount, unit, and conversion provenance. Record foreign-currency amounts under [Foreign currency and revaluation](#foreign-currency-and-revaluation). Treat unknown units as unsupported input and preserve the source evidence. Never silently round source values. Return API amounts as decimal strings.
- Preserve the source calendar and distinguish order, delivery, invoice, due, bank, settlement, and report dates. Recognize accounting effects in the period of the underlying event. Financial dates are dates, processing timestamps are UTC, and the default company timezone is Asia/Tehran. Use an explicit as-of date and inclusive financial period boundaries.
- Use explicit, reproducible rules for rounding and allocating discounts and costs. Preserve the allocated amount and its basis on each affected line.
- Preserve original files, source rows, interpretation revisions, decisions, financial events, and report evidence. Scope source identity and deduplication to the company and applicable source. Similar names or amounts alone cannot identify the same transaction.
- Archive a source while historical financial, report, or approval dependencies remain. Permanent deletion requires explicit authorization and resolution of dependencies. Preserve historical reports and approvals when new data or corrections arrive.

## Company isolation and approval

Keep the rule provenance for previously approved provisional posting policies. Independent financial review remains part of acceptance.

| Action | Required controls |
| --- | --- |
| Access company data | Verify current company membership and the applicable company-scoped permission on the server. An explicit member override takes precedence over role defaults. Financial authorities are checked independently. |
| Configure user-level access | An authorized administrator manages effective access by individual member, module, and supported operation. View, create, edit, delete, Excel import, export, approval, and posting are independently controllable where applicable. Show the effective permission and its source. Recheck server-side at use and retain the independent posting, report approval, and confidential payroll rules. |
| Post a journal | Prepare a balanced, versioned draft. An authorized person explicitly approves the exact version and digest. Verify current authority, the posting period, and the version when committing. Ownership alone grants no posting authority. Apply the journal and dependent stock or settlement effects atomically. Repeated requests create one effect. |
| Correct a posted journal | Preserve the original and link the reversal and replacement. Validate dependent allocations and stock history. |
| Close or reopen a period | Keep closing journals and the period lock distinct. Block backdated posting in a closed period. Reopen through an authorized action with a reason and audit record. |
| Approve a financial report | A finance manager may approve. An owner or advisor/accountant requires the explicit permission for that company. The current owner grants or revokes the permission with an audit record. Record the actor, permission provenance, time, and exact report version. A revised report requires its own approval. |
| Work with confidential payroll data | Enforce the dedicated company-scoped `view_payroll` permission. Finance managers have this authority. Owners and advisors require an explicit audited grant. The viewer role cannot receive this grant. |
| Clarify or reconcile | Allow an authorized advisor/accountant to answer financial questions, accept reconciliation proposals, and record or reverse supported allocations. Verify the current version and capacity. These actions change internal financial records and do not initiate bank transfers. |

### Assistant-initiated operations

Apply the same company scope, current permissions, validation, review, approvals, and audit requirements to operations initiated through the application assistant, Telegram, or Bale. Use the linked user's identity and the selected company at execution. Present the material details where the normal workflow requires confirmation. Verify exact-version human approval and the period lock for journal posting. Record the actor, company, channel, request, applicable approval, and result. Retries and repeated delivery of the same request produce one financial effect.

## Data coverage and calculations

- Classify accounts automatically only when supported by evidence and independent controls. Record the policy version, provenance, and control results. Preserve valid earlier human decisions. Model confidence alone is insufficient.
- An essential clarification pauses the applicable processing session on the server until an authorized, valid answer arrives. Resume without repeating any committed effect. Missing source coverage alone permits independently valid results. Mark dependent unavailable values as `null` with the reason. Keep measured, limited, estimated, and unavailable values distinct.
- Derive ledger income and expenses from valid account roles and the applicable period. Separate invoice sales, bank receipts, and recognized revenue. Preserve closing and opening entries as distinct from operating flows. Report definitive net profit only when the necessary components are supported.
- Calculate cash by account from a verified balance anchor and movements after its cutoff. Separate bank, cash, and ledger comparison bases. Verified internal transfers net to zero in company-wide cash movement. Keep service fees in the appropriate outflows. Preserve negative balances and missing opening balances.
- Show ledger and invoice balances for receivables and payables separately. Calculate differences only for comparable commercial scopes, counterparties, dates, units, and coverage. Exclude loans, tax, and payroll from an invoice-based purchase comparison. Historical balances require dated settlements or a suitable historical snapshot. Missing due dates stay unknown.
- Require company, account, direction, version, capacity, and strong identity evidence for automatic allocation. Uncertain matches remain proposals. Reversals restore capacity and preserve audit evidence.
- Validate both template-based Excel inputs and AI-proposed mappings of external workbooks before commit. Retain the source file, mapping and row evidence, show errors and duplicates in preview, and require confirmation. Financial rows use the applicable draft and posting workflow.
- Table exports apply current server-side export permissions and the same authorized filters and data scope across all pages. Preserve exact amounts and identifiers in Excel and honor confidential information restrictions in both Excel and PDF.
- For AI-assisted reconciliation, identify the discrepancy, explain its likely cause with evidence, and suggest an action. For example, an unmatched debit can be flagged as a possible bank fee and offered as an expense draft. An authorized person reviews and explicitly approves the exact draft version before posting.

## Commercial rules

- Recognize sales revenue on delivery or transfer of control under the applicable contract. Record customer collections as separate settlement events.
- Allocate invoice-level discounts in proportion to each line's amount after line-level discounts. Allocate the remaining whole rials by descending fractional remainder and then invoice line order. Persist the exact allocation so the invoice, margin, and returns agree.
- Apply sales or purchase returns against the open balance of the same invoice first. Keep the excess as customer credit or a supplier claim. A return itself does not move cash.
- Use perpetual FIFO as the default inventory valuation method for commercial companies. Apply the approved valuation policy consistently with a recorded effective date. Link each issue to its consumed cost layers.
- Preserve the original cost of sellable goods returned to stock and quarantine damaged goods until resolution. Issue each invoice from one warehouse (D19). Quantities follow the item's approved unit precision, including exact fractional quantities where applicable. Each line is traceable to its movement. Journal and inventory effects post in the same transaction.
- Measure inventory write-downs and reversals through a contra-asset allowance. Preserve the historical FIFO layers and cap the reversal at original cost. Post only through an approved journal draft.
- Compute commercial VAT per line using the selected rate and the net amount after discounts. Round to whole rial under the approved rule. Maintain separate purchase and sales VAT accounts. Payroll tax and external submission have their own rules.
- Keep check receipt, endorsement, clearance, and return as distinct events with their own evidence and accounting effects. Apply the relevant settlement capacity checks when a check is allocated to open items.
- Record payroll accrual and payment separately. Begin depreciation when the asset is placed in service and use its approved method and useful life. Version statutory rates and rules by effective date. Track internal accounting, external submission, receipt, and confirmed acceptance separately.

## Purchase to payment

The following rules apply to the commercial release under D03. Post each financial effect only after the applicable checks and explicit approval of the exact journal draft version.

| Event | Accounting effect and controls |
| --- | --- |
| Requisition and order | An approved purchase order records the commitment and, where applicable, consumes available budget. Recognize inventory and a payable when the underlying transfer of control or obligation is established. |
| Receipt before invoice | When receipt is approved and ownership or control has passed, record inventory at a supported provisional cost against a goods received not invoiced clearing account. Include unmatched receipts in the period-end reconciliation. |
| Invoice after receipt | Match line quantities to receipts and prices to orders. Match multiple receipts and invoices against the same order within the remaining quantities. At posting, clear the matching received-not-invoiced balance and record the supplier payable. Route line-level discrepancies for review with the reason and authorizing decision. |
| Invoice before receipt | Hold the invoice for matching. When evidence establishes both transfer of control and the purchase obligation, record inventory in transit and the corresponding payable. Transfer the goods to available warehouse inventory after approved delivery. |
| Landed costs and late adjustments | Allocate attributable freight, insurance, and other eligible costs using an approved basis such as value, quantity, or weight. Preserve the basis and amount on each line. If the final charge arrives later, split the adjustment between remaining inventory and the cost of goods already sold, subject to period locks. |
| Supplier advance and payment | Link the advance to the supplier and order. Record the amount applied, remaining invoice balance, and payment instrument at settlement. Preserve an excess payment separately as an advance or claim on the supplier. |
| Purchase return | Link the return to the original purchase line and stock movement. Apply the amount against the open balance of that invoice and retain excess as a supplier claim. Record a refund or later application to another purchase as a separate traceable event. |

### Purchase-to-payment acceptance

Exercise one order with two partial receipts, an invoice with a unit-price discrepancy, a late freight charge, a supplier advance, and a return after settlement. Verify the approved accounting effects and reconcile inventory, cost of goods sold, supplier balances, and the general ledger to the underlying events.

## Sales to collection

| Event | Accounting effect and controls |
| --- | --- |
| Quote and order | Quotes and orders do not post to the general ledger. A confirmed order may reserve inventory and consume available customer credit. Release the corresponding order commitment when invoicing so it is counted once. Require authorized approval for credit-limit exceptions or discounts beyond the user's authority. |
| Delivery | Recognize revenue and cost of goods sold for the delivered quantity when control passes under the contract. Give each partial delivery its own identifier, date, warehouse, and quantity. Keep the unfulfilled quantity open on the order. |
| Invoice before or after delivery | An invoice before delivery records the receivable and delivery obligation according to the contract. Record cash received before the sale is earned as a customer advance. For delivery before invoicing, track recognized revenue and the unbilled amount in a traceable interim account and clear it when invoiced. |
| Collection | Record each payment instrument with its own date and amount. Support many-to-many allocation. Check the unapplied receipt and invoice balances before allocating. Retain excess collection as customer credit or advance and leave unidentified receipts open for review. |
| Return and refund | Link the return to the original sale line, discount allocation, tax, and applicable cost of goods sold. Reduce that invoice's open balance first and retain any excess as customer credit. Record separate evidence for a refund, application of the credit to a different invoice, and correction of the fiscal invoice. |
| Branch, online, and point-of-sale transactions | Record sales, fees, and net deposits separately and retain the order and payment references through settlement. Track pre-delivery cancellation, post-delivery return, and refund separately. Compute commissions under the approved contract and retain the effect of returns. |

## Inventory and valuation

- Track physical, reserved, in-transit, quarantined, and sellable quantities separately. A reservation affects availability. Keep consigned stock held for another party distinct from owned stock.
- Support exact fractional quantities for the applicable product profiles. One order can be fulfilled from several warehouses. Each invoice is issued from one warehouse (D19).
- Preserve carrying cost during transfers. Link the issue, in-transit stock, and destination receipt. Record transit losses or quantity differences with a discrepancy reason and authorized adjustment. Transfers within one company create neither revenue nor cost of goods sold.
- Compare the system balance with count evidence at the stocktake cutoff. Record shortages, surpluses, waste, and other adjustments with their own reasons and entries. Support exact fractional quantities and unit conversion for applicable goods. Trace serial, lot, and expiry details where applicable.
- Keep perpetual FIFO as the default. Link every issue to consumed layers and block negative stock and issues with unsupported cost. Evaluate the effect of backdated entries, late costs, and any approved method changes on layers, profit, and locked periods.
- Restore sellable returns at the applicable original cost and keep damaged goods out of sellable stock while quarantined. Record write-downs and reversals through the separate allowance with recoverable-value evidence and exact-version approval under

## Treasury, credit, and reconciliation

- Maintain distinct activity and balances for bank accounts, cashboxes, petty cash, point-of-sale terminals, and payment gateways. Link both sides of internal transfers. Show fees, settlement differences, and funds in transit separately. Check party, instrument, amount, and remaining capacity to prevent misdirected or repeated allocation.
- Track issuance or receipt, endorsement, clearing, return, replacement, and cancellation for checks with separate evidence and event effects. On a returned check, restore the applicable allocation capacity and related obligation balance with an audit trail. Distinguish obligation settlement from check clearance in reports.
- Separate loan principal, interest, penalties, and actual payments. Use installment schedules in cash planning. Track guarantees by maturity and status and determine their accounting effect from the nature of the guarantee and the underlying event.
- Reconciliation checks amount, direction, reference, date, counterparty, and remaining capacity. Accept exact matches with sufficient evidence. Send competing candidates, unexplained differences, and uncertain combinations for review. Reversal restores capacity and preserves the decision history. The primary AI demonstration covers discrepancy discovery, explanation with evidence, and a proposed corrective action.
- Forecast usable cash from dated invoices, commitments, checks, and payment schedules. Count each obligation once and apply the approved receipt-date forecast rule. Show known flows separately from any aggregate balance that cannot be calculated. Scenarios have no accounting effects.

## Payroll, fixed assets, budgets, and adjustments

| Area | Approved rule |
| --- | --- |
| Payroll | Preserve the period version, employment contract and amendments, attendance, applicable rates, and payslip components. Track accrued payroll, deductions, insurance and tax liabilities, employee payments, and remittances separately. Link prior-month adjustments and termination settlements to their supporting slips and entries. Generate and review the monthly insurance and payroll tax lists using the applicable Iranian formats. Retain receipt and acceptance evidence if submitted. Enforce the dedicated payroll access rules for personal payroll data. |
| Fixed assets | Preserve acquisition cost, in-service date, method, useful life, and residual value. Reproduce each period's depreciation and reconcile it to the ledger. Track improvements, repairs, impairment, sales, and disposal with distinct effects and supporting evidence. |
| Budgets and commitments | Show the original budget, approved revisions, commitments, and actuals separately. Consume budget when an order creates an applicable commitment and release the corresponding commitment when the related expense is recognized. Version budget-overrun controls and approval authority. |
| Period adjustments | Recognize prepayments and advances over their applicable schedule. Support accrued expenses and income with source evidence. Record provisions with their basis and reason. Track overdue balances, doubtful-debt allowances, and write-offs separately. Require authorized approval of proposed allowances and write-offs. |

## Tax, Moadian, and statutory delivery

- Apply effective-dated purchase and sales tax rates and exemptions at line level. Track recoverable input tax, nonrecoverable tax, and the fiscal workspace review status separately. Preserve the basis used for tax reporting and inventory cost.
- Record reference invoices and reasons for correction, cancellation, and return. Preserve the fiscal identifier, request identifier, transmission status, and inquiry result. Investigate an unknown result through the original request before any repeat submission. Verify applicable rules and formats for the release period.
- Generate electronic commercial books, VAT, insurance, and payroll tax outputs from the appropriate period and data version. Separate generation, review, send approval, and acceptance. Reconcile the final output to the ledger and its underlying detail.

## Forecasts and reporting

- Treat liquidity as a primary analytical objective for both active company profiles under D12. Explain the expected shortfall date, amount, and underlying commitments when supported. In commercial analysis, emphasize collections, payments, cash tied up in inventory, checks, and payroll. In manufacturing, connect material and subcontractor payments and payroll with production, delivery, and collection dates. Compare scenarios using explicit assumptions and the same underlying cash basis.
- The 30-day forecast uses known opening cash and dated expected inflows and outflows. For expected receipt dates, use the amount-weighted median lag from the due date based on at least three independent dated receipts from the same customer in the prior 180 days. Exclude future evidence. Ask for the receipt date if due date or history is insufficient or the estimated date is in the past.
- Start from verified usable cash. Show bank balances, cash on hand, and restricted amounts separately, including the last verified date and reconciliation status per account. Treat uncleared incoming checks as expected receipts in the forecast.
- Under D13, let the finance manager set an operating cash floor. Detect when projected cash falls below that floor and when it falls below zero as separate conditions. For a supported forecast, report the first date and amount for each applicable shortfall and the lowest projected balance and its date. Link the breach to dated receipts and obligations. Compare scenarios on the same cash basis and show the effect and assumptions of each proposed action.
- An explicitly unknown date can produce a limited forecast. Keep known dated movements visible and leave the full closing and minimum balances unavailable when missing data prevents a complete estimate. Scenarios have no accounting effects. Avoid counting an obligation twice across schedules, invoices, and payments.
- Carry the exact source, period, and policy version into reports. Report generation and download can precede approval. A dashboard derived from a saved report is fixed by default. A live dashboard is an explicit choice and shows its current basis.
- Under D14, show the verified data cutoff and any missing or unverified source at the affected result. Identify the specific impact on coverage or calculation and link to a permitted correction, reconciliation, or clarification. Preserve unknown amounts and distinguish them from verified zero values.
- Reconcile the general ledger with the inventory, treasury, receivables, payables, and payroll subledgers before closing. Preserve the evidence and exact versions supporting closed-period totals and approved reports.
- Keep Moadian file comparison and direct transmission separate. A receipt proves submission activity. Acceptance requires a matching, verified inquiry result. Investigate an unknown submission using the original request identity. Fiscal file comparison never creates financial effects on its own.

## Period close and report distribution

- Before closing, reconcile inventory value, customers, suppliers, bank, cash, checks, payroll, assets, and tax to the general ledger. Include goods received before invoice, unbilled sales, incomplete transfers, and pending corrections in the checklist. Assign unresolved discrepancies an owner and a case identifier.
- Require independent authority, date, reason, and audit evidence for closing and reopening. Keep opening and closing draft journals distinct from the period lock. Preserve historical report approvals on their original versions after reopening or correction.
- Financial statements, custom reports, and dashboards identify the basis, period, cutoff, and version. New journals update the live view or a new report version. Fixed reports and approved values remain reproducible. Authorize recipients for email and messaging delivery, retain the delivered report version, and track delivery status.
- Preserve a versioned close package with the statements, open and resolved items, significant adjustments, approvals, and source evidence for the period. Retain the package and approval versions when the period is reopened or corrected. The authorized recipient can reopen the same version and trace its figures to the underlying records.
- Preserve case evidence and predicted versus observed financial impact for tracked actions where supported. Case assignment, acceptance, and completion are distinct from approval or posting of a financial action.
- Require exact-version human approval for posting throughout the product. Verify that retries, duplicate submissions, changes in authority, concurrent transactions, and service outages cannot create duplicate effects, inconsistent balances, or cross-company access.

## Foreign currency and revaluation

Approved December 13, 2026, in D20. Verify each rule against the applicable Iranian accounting standard on the effects of changes in foreign exchange rates (Iranian Accounting Standard 16) in the D10 mapping before acceptance.

- Record each foreign-currency document with its currency, exact original amount, exchange rate, rate date, rate source, rate version, and IRR equivalent. IRR remains the functional and reporting currency.
- Each company configures a default rate source per currency. An authorized user can enter a documented manual rate with its source evidence and reason. Rates are effective-dated and versioned. A recorded rate version never changes; a correction creates a new version.
- When the default source has no rate for a document's date, propose the latest earlier rate from that source. An authorized user confirms it or enters a documented manual rate before posting. Record the proposed rate's own date, the confirming user, and the confirmation time with the document. A document without a confirmed rate stays a draft.
- Recognize a transaction at the rate for its transaction date. Recognize settlement differences as exchange gains or losses, allocated to each partial settlement and measured against the item's carrying rate: the transaction rate, or the latest posted revaluation rate where one exists.
- At each reporting date, revalue all foreign-currency monetary items, assets and liabilities alike, at one closing rate per currency taken from the company's default rate source. Keep non-monetary items at their historical rate. Foreign-currency advances paid or received for goods or services are non-monetary: record them at the payment or receipt date rate and do not revalue them. On delivery, transfer the covered portion to the purchase, cost, or revenue at that historical rate, and recognize only the remaining amount at the delivery date rate. Create revaluation as a draft journal that posts only after exact-version approval, and keep it reproducible from the stored rate versions.
- Do not reverse revaluation in the next period. The revalued amount becomes the item's carrying amount, and each later revaluation records only the difference from the latest posted revaluation rate.
- Keep foreign-currency balances, open items, and settlement capacity in both the original currency and IRR.

## Decisions reserved for separate approval

| Matter | Boundary |
| --- | --- |
| Alternative inventory valuation methods | Keep perpetual FIFO as the default. Weighted average and specific identification require approval of the applicable scope, policy selection and change, and reconciliation rules before use. |

## Full commercial release acceptance

Run a complete period from opening-balance migration through close. Cover purchase and partial receipts, late landed costs, sale and partial deliveries, check collection and return, merchandise returns, payroll and attendance, tax, and stocktake. Reconcile the general ledger, subsidiary ledgers, statements, and exported reports to the same period's evidence. Verify exception handling and recovery. Use the complete scope in [Product and Scope](product.md#first-release-commitment) as the release gate.

## Manufacturing financial rules

Approved December 12, 2026, in D07 for the [manufacturing profile](product.md#manufacturing-profile). Accumulate actual production costs by production order. Use the bill of materials, routing, and standard costs for estimates and variance analysis. Preserve the trace from a finished lot to the material issues, labor records, subcontractor charges, and overhead allocations that make up its cost.

### Recognition and costing by event

| Event | Accounting effect and controls |
| --- | --- |
| Planning, release, and reservation | Planning, creation and approval of the order, and reservation of materials have no general ledger effect. Pin the applicable bill of materials and routing versions. Record the version and reason for changes to an open order. Preserve previously posted events. |
| Movement to the shop floor and material consumption | Movement to a shop-floor warehouse is a stock transfer. Approved consumption moves the cost from raw materials to the order's work in progress. Record quantity, unit, lot, and the FIFO layers consumed. |
| Return of unused materials | Reverse a stock transfer if the materials were only moved. If consumption was posted, link the return to the original consumption line and its cost and reduce the order's work in progress. Limit returns to the remaining returnable quantity. |
| Direct labor | Link approved time to the order and operation. Reconcile payroll accrual and the allocation of labor to production so the cost is counted once. Record the adjustment between estimated labor cost and final payroll. |
| Manufacturing overhead | Collect fixed and variable costs by work center. Allocate variable overhead on actual use of the approved driver, such as machine hours. Allocate fixed overhead based on normal capacity. In abnormally high production, cap the total absorbed amount at actual eligible fixed overhead. Expense unabsorbed overhead for the period. Retain the driver, rate, capacity basis, and allocation version. |
| Subcontracted production | Track company-owned materials at the subcontractor. Allocate approved service costs to the related operation and order. Reconcile materials sent, used, and returned, output received, and the subcontractor's invoice. |
| Partial completion and output | Transfer the cost attributable to completed units from the order's work in progress to finished goods or subassemblies. Keep the unfinished portion on the open order. Use directly attributable costs and the verified completion stage. A uniform process may use equivalent units to allocate shared costs. |
| Quality release and sale | Keep finished output pending inspection in quarantine with its recorded quantity and cost. Quality approval makes it available to sell. Move the cost of sold units to cost of goods sold when the sale is recognized under the approved sales rules. |

### Scrap, rework, and joint output

- Measure normal scrap against the approved product or operation allowance and absorb eligible normal loss in the cost of good output. Record abnormal scrap as a period expense with its quantity, reason, responsible person, and supporting entry.
- Link rework to the original lot and order or operation. Include normal rework required to make the product sellable in production cost. Track abnormal rework as a separate expense. Preserve quantities rejected, corrected, and written off.
- Allocate joint costs using an approved and consistent basis. Use relative sales values at the split-off point as the default when reliable values are available. For an immaterial by-product, deduct its net realizable value from the main product's cost. Retain quantities, valuation, and the allocation basis for reconstruction.

### Provisional cost, adjustment, and close

1. Assign a provisional cost to completed output when final subcontractor charges or overhead are unavailable and an evidenced estimate exists. Record the basis, assumptions, and version. Identify the provisional cost in margin reporting.
2. Allocate the difference between provisional and final cost along the affected lot's movements to remaining work in progress, finished inventory, and units already sold. Adjust cost of goods sold for the sold portion. Use a linked entry and enforce period locks.
3. Before closing a production order, reconcile consumption, returns, scrap, usable output, and subassemblies. Clear the work-in-progress balance of a completed order or document and authorize any remaining disposition. Show material, time, rate, and overhead variances separately.
4. At period close, retain quantity, completion stage, and cost components for each open order. Reconcile aggregate work in progress to its general ledger accounts. Reconcile finished goods and cost of goods sold to the underlying stock activity.
5. Prepare versioned drafts for manufacturing postings. Commit stock and accounting effects together after explicit approval of the exact draft version by an authorized person. Correct a posted consumption or output event through a linked reversal or adjustment. If its output has already been consumed or sold, show the downstream effects before approval.

### Manufacturing financial acceptance

Run a two-stage order with material issue and return, partial completion, normal and abnormal scrap, subcontracting, and a late charge. Leave part of the order open at month-end and sell part of the completed lot. Reconcile the input costs with work in progress, finished goods, and cost of goods sold. Reconcile abnormal scrap and unabsorbed overhead separately to period expenses. Trace each amount to its entry and source line.

For a numeric reference case, allocate IRR 120 million of eligible production cost to IRR 80 million in a homogeneous finished lot and IRR 40 million in work in progress. After selling one-quarter of the lot, the expected balances are IRR 20 million in cost of goods sold, IRR 60 million in finished goods, and IRR 40 million in work in progress.

## Services financial rules

Approved December 12, 2026, in D08 for the [services profile](product.md#services-profile). Keep contract terms, performance, revenue recognition, billing, and collection separately traceable.

| Event | Accounting effect and controls |
| --- | --- |
| Contract or renewal | Record obligations, agreed prices, the applicable recognition basis, and schedules for delivery, billing, and collection. Creating or renewing the contract alone has no revenue effect. |
| Service delivery and revenue | Recognize point-in-time obligations when they are satisfied and supported by delivery evidence. For an obligation eligible for over-time recognition, record the approved measure of progress, such as elapsed time, verified service units, or approved actual work. Billing milestones have their own schedule. |
| Billing or collection before service | Link a customer advance or invoice raised before performance to the relevant obligation. Recognize revenue as service is delivered and retain the unearned portion as a contract liability. |
| Service delivered before billing | Recognize earned revenue when the criteria are met and track the unbilled amount. Use a contract asset while the right to payment is conditional. Reclassify it to receivables when the right becomes unconditional. Subsequent invoicing must not duplicate revenue. |
| Contract costs | Attribute approved time, direct costs, and subcontracted services to the contract. Distinguish incurred expenses from costs eligible for deferral under approved policy. Reconcile labor allocation to payroll to avoid duplicate expense. |
| Amendments, discounts, and service penalties | Record the change against the contract version and obligation. Determine the effect on recognized and remaining revenue according to the nature of the change and approve any linked adjustment. Preserve the changed amount, basis, and reason. |
| Reimbursable costs and agency | Determine from the agreement and evidence whether the company acts as principal or agent for the applicable service. Record gross amounts or net commission accordingly. |
| Period and contract close | Reconcile recognized revenue, invoices, collections, contract assets or liabilities, and actual costs to the ledger. Track ownership and status of unbilled service, remaining obligations, and open adjustments. Enforce exact-version posting approval, period locks, and linked corrections. |

### Services financial acceptance

Run a twelve-month support contract with an advance, plus separate hourly work approved before month-end and invoiced the following month. Include a service credit, partial collection, and period close. Verify that contract balances and costs reconcile to the general ledger. Verify that the hourly service can be traced from approved time through revenue, billing, and collection, with one revenue effect.

For a numeric reference case, assume a total contract price of IRR 120 million, uniform service over twelve months, and an advance of IRR 30 million. After two months of service, with no other events for that support contract, expect IRR 20 million in recognized revenue and IRR 10 million in remaining contract liability.

## Approved decisions

Decision numbering for the day-zero program starts at **D01**. The previous working references `D39` through `D52` correspond in order to `D01` through `D14`. The legacy decision log is preserved in the Git documentation snapshot. The applicable financial controls are stated in this document.

| Decision | Approved subject |
| --- | --- |
| D01 | Didban Mali is complete accounting software for all company types, including manufacturing, with AI-assisted analysis, custom reports and dashboards, an intelligent assistant, and multi-platform bots. Approved December 12, 2026. Workflows are defined in these documents. Delivery order follows the [delivery roadmap](backlog.md#delivery-roadmap) and D17. |
| D02 | Approved December 12, 2026. Commercial companies are the first release profile. The first release requires the complete scope and end-to-end acceptance in [Product and Scope](product.md#first-release-commitment). There is no MVP release. The product includes full accounting, commercial operations, fixed assets, budgeting, treasury, payroll, tax workflows, reporting and dashboards, AI, automation, and launch operations. Preserve exact-version approval and company isolation. D20 sets the foreign-currency scope. |
| D03 | Approved December 12, 2026. Adopt the commercial financial controls documented above, including the default perpetual FIFO method, evidence-based AI reconciliation, and the [purchase-to-payment workflow and acceptance case](#purchase-to-payment). Apply the existing exact-version approval, company isolation, and period-lock rules to all posted effects. |
| D04 | Approved December 12, 2026. Adopt the documented commercial release rules for sales to collection, inventory, treasury and reconciliation, payroll, fixed assets, budgets and adjustments, statutory delivery, period close, and report distribution. The full-period acceptance scenario is a release gate under D02. Alternative valuation methods remain a separate decision. D19 sets the invoice warehouse rule and D20 the foreign-currency scope. |
| D05 | Approved December 12, 2026. Share the accounting core across commercial, manufacturing, service, contracting and project-based, and mixed-activity companies. The commercial release remains first. Define the manufacturing profile in detail after the commercial build plan, then determine dependencies and release order for the remaining profiles. Approve the specialized financial rules for each profile separately. See [Company profiles beyond the first release](product.md#company-profiles-beyond-the-first-release). |
| D06 | Approved December 12, 2026. Adopt the manufacturing product scope and acceptance scenario in [Manufacturing profile](product.md#manufacturing-profile). D07 records the detailed accounting policies. The commercial first-release commitment remains in D02. |
| D07 | Approved December 12, 2026. Adopt the [manufacturing financial rules](#manufacturing-financial-rules) for actual production cost by order, posting and returns, labor and overhead, partial output, quality, waste, rework and joint output, provisional and final costing, and order and period close. Use the [manufacturing financial acceptance](#manufacturing-financial-acceptance) case. See D17 for implementation dependencies and release order. |
| D08 | Approved December 12, 2026. Adopt the [services product scope](product.md#services-profile), [financial rules](#services-financial-rules), and [acceptance case](#services-financial-acceptance). Services uses the shared accounting core. The first release remains commercial under D02. Services implementation and release timing remain separate. |
| D09 | Approved December 12, 2026. Focus the current program on commercial and manufacturing companies. Commercial remains the first complete release under D02. Defer additional services, contracting, project-based, and mixed-activity profile work. Preserve approved services documentation and the long-term product vision. |
| D10 | Approved December 12, 2026. Apply the [Iranian accounting and statutory basis](#iranian-accounting-and-statutory-basis) to every accounting rule and applicable statutory output. Verify the domestic reference, effective period, and acceptance evidence. International material is explanatory only. |
| D11 | Approved December 12, 2026. Explicitly include employment contracts, monthly insurance lists and payroll tax lists, individual module and action permissions, both standard-template and AI-assisted Excel import in every main module, and Excel and PDF export from every data table. Preserve independent financial authorities, import review and approval, and confidentiality. See [Permissions and spreadsheet exchange](product.md#permissions-and-spreadsheet-exchange). |
| D12 | Approved December 12, 2026. Adopt separate commercial and manufacturing objectives for [AI-assisted financial management](product.md#ai-assisted-financial-management), with liquidity a primary objective for both. Automate deterministic checks, monitoring, and analysis preparation. Keep forecasts and proposals evidence-based, and retain authorized approval for financial and external actions. |
| D13 | Approved December 12, 2026. Adopt [liquidity management](product.md#liquidity-management) with verified available cash, a daily 30-day forecast, explainable shortfalls, comparison of corrective scenarios, and a finance-manager-configurable operating cash floor. Retain the approved receipt-date rule, partial-coverage controls, and separate actual cash reporting and forecasting. |
| D14 | Approved December 12, 2026. Adopt the [finance work queue, data readiness, and versioned close package](product.md#finance-work-queue-data-readiness-and-close-package). Use an [acceptance and traceability matrix](backlog.md#acceptance-and-traceability-matrix) for the approved release requirements, with applicable Iranian sources, effective versions, expected outcomes, and verification evidence. |
| D15 | Approved December 12, 2026. Provide the [personal operational assistant](product.md#personal-operational-assistant) in the application, Telegram, and Bale. Accept text, voice messages, and supported files for answers and user-authorized operations. Apply the [same financial controls across all channels](#assistant-initiated-operations). |
| D16 | Approved December 12, 2026. Add [multi-step assistant workflows](product.md#multi-step-assistant-workflows) for batch review, cross-channel continuation, pending work, and traceable receipts. Apply D15 controls to each operation. |
| D17 | Recorded December 13, 2026, under the user’s direction to close the remaining start decisions. Adopt the [execution decisions for acceptance](backlog.md#execution-decisions-for-acceptance) for Iranian rule verification, authorized Telegram, Bale, and Moadian verification, and the manufacturing dependency and release order. |
| D18 | Approved December 13, 2026. Rebuild Didban Mali from an empty repository. The previous implementation is recoverable from Git tag `pre-rebuild-2026-12-13`. The core documents are the build reference, and implementation is tracked from the day-zero baseline. |
| D19 | Approved December 13, 2026. Issuing each invoice from one warehouse is a permanent first-release rule, not a pilot constraint. Multiple warehouses, exact fractional quantities, and fulfillment of one order from several warehouses remain required. |
| D20 | Approved December 13, 2026. Include full foreign-currency accounting in the first release: foreign-currency documents, effective-dated and versioned exchange rates, settlement differences, and revaluation under [Foreign currency and revaluation](#foreign-currency-and-revaluation). Each company configures a default rate source, and each document records the rate source and version it used. Period-end revaluation uses one closing rate per currency from the default source for all monetary items. Revaluation is cumulative and is not reversed in the next period. When the default source has no rate for a date, an authorized user confirms the proposed latest earlier rate or enters a documented manual rate. Foreign-currency advances for goods or services stay at their historical rate and are not revalued. |
| D21 | Approved December 13, 2026. Use PostgreSQL for local development and all automated tests, started through Docker Compose. SQLite is not supported. RLS, database constraints, concurrency, and migrations are verified on the production database engine from day zero. See [Architecture and Development Guide](architecture.md#development-and-release-controls). |
| D22 | Approved December 13, 2026. Build the background worker in the `apps/api` package with its own entry point, sharing the API's container image, domain services, models, migrations, and outbox, and deploy it as a separate Compose service. Architecture tests enforce the boundary between the worker and the HTTP layer. See [Planned repository structure](architecture.md#planned-repository-structure). |
| D23 | Approved December 13, 2026. Creating a company does not make the installation administrator its member, so the company member list shows only explicit memberships. Without a membership, an installation administrator can see every active company and manage its members, branches, and company settings across all branches. That access grants no role, financial permission, posting, report approval, reconciliation, or confidential payroll authority. To work with a company's financial data, an administrator is added as a member with an explicit role, like any other user. |
