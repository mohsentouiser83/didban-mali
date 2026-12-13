> Documentation review on November 13, 2026. This file remains the approved design reference for the rebuild. See [Current Status](docs/current-status.md) for the product baseline and implementation scope and [Backlog](docs/backlog.md) for upcoming work. The review reaffirmed the existing color, font, sizing, navigation, and design decisions.

# Didban Mali Design Specification

The user approved the revised prototype, including its type sizes and weights, on October 25, 2026. This specification governs the user interface in this repository. See [Product and Scope](docs/product.md) for product scope and behavior. The historical theme review is available at `docs/reference/ui-theme-review.fa.md` in Git revision `84ceef15`.

## Approved Reference and Scope

The approved reference is the revised interactive [didban-luminous prototype](docs/design-reference/didban-luminous.html). The repository keeps a fixed snapshot with embedded fonts so the rebuild can rely on a local reference. Open the HTML fragment in a preview host and use it as a design reference.

Approval covers the palette, composition, surfaces, spacing, revised typography, and motion. Apply the same baseline to new pages according to their purpose. Seek the user's direction before changing the visual style, increasing heading sizes or weights, or restoring the previous palette. The existing approval authorizes use of this baseline.

Build shared product components with actual data and behavior. Treat the prototype's data, financial formulas, simulated states, and timing as illustrative. Verify the Luna integration, unimplemented states, and reduced-motion behavior separately.

## Color Tokens

| Role                     | Value     |
| ------------------------ | --------- |
| Canvas                   | `#F6F7FC` |
| Primary surface          | `#FFFFFF` |
| Primary text             | `#20243F` |
| Supporting text          | `#68718A` |
| Border                   | `#E9ECF5` |
| Brand and primary action | `#5556DE` |
| Primary action hover     | `#4345BF` |
| Soft brand surface       | `#EEEDFF` |
| Analytical teal          | `#368C98` |
| Soft teal surface        | `#EDF6F7` |
| Muted lilac              | `#C9BCE8` |
| Soft muted lilac surface | `#F5F1FB` |
| Success                  | `#237B64` |
| Warning                  | `#93631B` |
| Error                    | `#B34B59` |

Use the approved indigo theme. The preview tool also contains an exploratory jade option. Keep primary surfaces light and matte, borders subtle, and shadows reserved for distinguishing layers and actions. Reserve the prototype's subtle gradient for the financial summary. Define these values as semantic tokens and consume them through Tailwind.

The user approved the accent colors on December 12, 2026. Use indigo for primary actions and selections, teal for selected analytical series such as the cash chart, and muted lilac for soft summary surfaces and subtle borders. On lilac surfaces, use the primary text token or indigo. Keep success, warning, and error colors consistent. Use the 70/20/10 ratio as a guide to relative emphasis among the brand colors.

## Typography

| Role                                 | Font               | Size  | Weight                        |
| ------------------------------------ | ------------------ | ----- | ----------------------------- |
| Page title                           | IRANYekanX Medium  | 24 px | 500                           |
| Dialog and empty-state title         | IRANYekanX Medium  | 20 px | 500                           |
| Large section, case, or report title | IRANYekanX Medium  | 18 px | 500                           |
| Product name in navigation           | IRANYekanX Medium  | 16 px | 500                           |
| Standard section and chart title     | IRANYekanX Medium  | 14 px | 500                           |
| Primary cash summary figure          | IRANYekanX Medium  | 48 px | 500                           |
| Featured liquidity figure            | IRANYekanX Medium  | 36 px | 500                           |
| Period metric figure                 | IRANYekanX Medium  | 28 px | 500                           |
| Body text                            | IRANYekanX Regular | 14 px | 400                           |
| Standard control and action          | IRANYekanX Medium  | 14 px | 500                           |
| Compact control and supporting text  | IRANYekanX         | 12 px | 500 for actions, 400 for text |

Use the prototype's 11 px size for minor supporting details. Give validation, financial limitations, and essential copy a readable size. Use tabular numerals in tables and metrics. Let headings wrap on mobile at the approved sizes and weights, with room for their full text.

Use IRANYekanX for Persian text, Latin text, and numerals throughout the interface. Register the actual Regular, Medium, Bold, and ExtraBold files as weights 400, 500, 700, and 800. Use the matching file for each weight and disable synthetic bold and font substitution. Use weight 500 as the default interface heading weight. Follow the separate PDF font requirements.

## Geometry and Motion

- Use a 24 px radius for primary summary surfaces and dialogs, 20 px for standard panels, and 12 px for buttons and navigation selections.
- Use 20 px content padding on mobile and 28 px in larger layouts. Typical spacing is 20 px between sections and 8–12 px within small groups. Preserve right-side desktop navigation and compact mobile access.
- Standard controls are at least 44 px high. Unit choice cards are 48 px high. Shared read-only fields are 64 px high under the field rules below. Let long text and errors grow as needed.
- Use 200 ms control transitions. Use a 280 ms page reveal with 5 px of vertical travel and `cubic-bezier(.2,.7,.2,1)` easing. Use a 240 ms dialog entrance with 7 px of vertical travel. Define these values as shared motion tokens.
- Match the prototype's motion using real loading states, exact financial figures, and server-reported status. Use spinners during actual waits. Support reduced motion and provide equivalent static feedback.

## Art Direction

- Keep the interface modern, bright, refined, and fluid. Use purposeful feedback so automatic work feels continuous.
- Use the approved indigo palette and the tokens in this specification.
- The prototype has passed visual review. Apply the approved design to new pages and states and verify those pages and states in the product. Present the prototype as a design sample.
- Use IRANYekanX for headings, body text, code, Latin text, and numerals. The November 22, 2026 decision standardized the display font family.
- The earlier `design-system-v1` and `design-system-v2` documents, tokens, maritime palette, and motion rules are historical references. Preserve the requirements for readability, accessibility, and shared components.
- Use precise hierarchy, typography, spacing, surfaces, and feedback to achieve the intended visual quality. Use glow, color, and gradients only where they preserve readability, speed, and recognition of status.

## User Experience

- Provide a simple shared home summary for advisers, finance teams, and executives. Put specialized details in dedicated areas with role-based access.
- Start Excel imports from the table toolbar and receive documents through their specialized workflows. When inputs are unambiguous, prepare the document type and proposed mapping for the user to review in the preview.
- Show actual processing stages, files, missing data, questions, and results in the processing case. Restore the case state after refresh or navigation.
- Use a shared dialog for required questions, with supporting file evidence and clear choices. Ask one question at a time and combine questions that share a cause. Keep the entire batch paused until it receives an answer. Let users reopen a dismissed question from its persistent notification or case. Preserve typing and focus during repeated data updates.
- Distinguish limited, stale, paused, failed, and complete results. Show file transfer and analysis completion as separate statuses.
- Give automated reports the label «تولیدشدهٔ سامانه» and a separate financial approval status. Link in-app notifications to the item that needs attention. Deliver reports through the report delivery workflow using an authorized version and recipient.
- Keep essential information and the primary action available at narrow widths. Support touch and keyboard use for entry, correction, and approval. Keep horizontal scrolling inside wide tables and make row details readable in the selected detail surface.
- Default to rial, show the unit, and allow a switch to toman. Distinguish missing data from zero. Display Persian dates and numerals and use the appropriate reading direction for identifiers.

## Page Design Decisions

Approved on December 12, 2026.

- The implementing agent owns the page layout, grouping, information hierarchy, section order, and choice of shared components. Design each page around its primary user task and make the next action clear. Show the company, period, and reporting basis where they affect the decision. Use the reference workflows to review shared patterns.
- Use one primary data table per page by default. Use additional tables when the same task requires several data sets in view, such as comparing two sources during reconciliation. Give each table a clear purpose and account for its effect on navigation, readability, and mobile layout in the UX review.
- Choose a dedicated page, drawer, or another appropriate shared pattern for each entity's create, view, edit, and delete workflows. Base the choice on the fields and relationships, task complexity, space needed, and how much list or workspace context the user needs to retain. Different operations on the same entity may use different surfaces. Follow the established confirmation and approval rules for sensitive actions.
- Follow the approved theme, shared component contracts, and financial controls. Apply the current permissions, record status, and exact version requirements. Link financial figures and AI suggestions to available evidence. Ask the user before changing an approved rule, product scope, or financial, permission, or approval behavior.

## Motion and Automatic Feedback

- Give user interactions consistent animated feedback through shared motion tokens. Cover navigation, opening and closing components, button state changes, filter application, chart updates, and widget drag and resize. Start feedback when the interaction occurs and use the actual request state for pending and completed feedback.
- Keep page transitions, step changes, selections, overlays, and loading-to-data transitions continuous and free of layout shifts. Coordinate simultaneous motion and preserve state across unrelated renders.
- Implement the motion specification with shared tokens. Use the same motion language for metric card entrances and genuine value changes. Use this specification's timing for the rebuild.
- Derive progress from actual server events. Use measured progress, actual wait times, and accurate financial figures. Keep the final number readable.
- During reprocessing, keep the previous valid result visible and mark it as stale. Identify interim data as provisional.
- Design for reduced motion, keyboard navigation, focus, and touch from the start. Give users a static way to understand every state.

## UI Verification Coverage

- Review security and accessibility in every panel and overlay, including settings, dialogs, and drawers. Verify that each user sees only authorized data and actions. Verify keyboard operation, logical focus order and return, accessible names, readable contrast, and understandable error and status feedback.
Use the approved prototype as the visual baseline for the main summary, imports, processing cases, questions, evidence, reports, and specialized views.

- Review the UX of each changed page in the built-in Codex Browser at desktop and mobile widths. Follow the primary task from its normal entry point through completion. Check that the next action, labels, feedback, and recovery are clear. For CRUD flows, check that the chosen surface fits the task and preserves useful context. When a page has several tables, verify that the user can tell what each table is for and use them together.
- Exercise the relevant keyboard, focus, touch, RTL, and reduced-motion behavior. Verify loading, empty data, no filter matches, errors, and applicable limited, stale, or waiting-for-answer states in context. Keep drafts, posted records, estimates, actual zero, and unavailable values distinguishable wherever they appear.
- Record the viewports, states, and user tasks that were actually reviewed, plus any remaining UX issues.

## Shared Overlay and Form Rules

This section records the user's design requirements for drawers, dialogs, and modals. It complements `AGENTS.md`.

### Shared Component Specification — December 12, 2026

Shared components derive their appearance and behavior from the approved theme tokens. Apply IRANYekanX typography, RTL layout, and reduced-motion support across forms, tables, filters, and overlays.

#### Shared Button (`Button`)

| Variant     | Surface             | Use                               | UI example             |
| ----------- | ------------------- | --------------------------------- | ---------------------- |
| Primary     | Indigo              | Main action for a form or section | «ذخیرهٔ سند»            |
| Secondary   | White with a border | Peer or reversible action         | «انصراف», «خروجی اکسل» |
| Soft        | Soft indigo         | Supporting action                 | «پیش‌نمایش گزارش»      |
| Destructive | Soft red            | Deletion or sensitive reversal    | «حذف پیش‌نویس»         |

- Give each form or drawer one clear primary action. Put the drawer's submit button on a dedicated full-width row.
- Provide targets of at least 44 × 44 px. Give icon-only buttons, including close and row menu controls, accessible names. Provide distinct hover, focus, pressed, busy, and disabled feedback.
- Keep the button width stable during submission, show the actual state with a label such as «در حال ذخیره», and prevent duplicate submissions. On failure, keep the form open with the entered values and show the error in context.

#### Shared Field and Input (`Field` and `Input`)

- Give each field a persistent label. Show the red asterisk only for required fields and expose the required state to assistive technology. Give drawer fields relevant icons. Align read-only drawer fields using the approved 64 px height.
- Show a specific validation message below the affected control and associate the message with the control for assistive technology. For example, «تاریخ سررسید را وارد کنید». After an invalid submission, focus the first field with an error.
- Follow the [amount grouping rules](#amount-grouping), show the unit explicitly, and preserve the raw value at full precision. Keep empty values distinct from zero. Use the shared Jalali date picker and preserve the correct reading direction for identifiers.

#### Selection Controls (`Select`, `Checkbox`, and `Switch`)

| Control    | Use                                                                                | Approved behavior                                                                                                                                                                                         |
| ---------- | ---------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `Select`   | Select one value, such as an account, warehouse, financial period, or counterparty | Always show the current value. Provide search for long lists such as the chart of accounts. Allow clearing only on optional fields.                                                                       |
| `Checkbox` | Select several rows or options, including permissions                              | The header's «انتخاب همه» applies only to selectable rows on the current page. Use the indeterminate header state for partial selection and show the selected row count.                                  |
| `Switch`   | Toggle a binary setting                                                            | In forms, persist changes with «ذخیره». Use immediate updates only for standalone, reversible settings. On a failed immediate update, restore the last saved value and show the error next to the switch. |

Use the approved theme and support mouse, keyboard, and touch in RTL layouts. Provide a recognizable cue beyond color for selected, focused, disabled, and error states.

#### Status and Feedback

| Component                                      | Approved behavior                                                                                                                                                                                                      |
| ---------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `Badge`                                        | Show persistent record states with a Persian label and consistent semantic color. Examples include «پیش‌نویس», «در انتظار تأیید», «ثبت قطعی», and «برگشت‌خورده». Show «ثبت قطعی» only after server confirmation.       |
| `FieldError` and `FormMessage`                 | Keep a value error beside its field. Show a form-wide error, such as a journal version conflict, inside the form near the submit action.                                                                               |
| `Toast` | Use the shared [server action notifications](#server-action-notifications) for user-initiated server operations. |
| `LoadingState`, `EmptyState`, and `ErrorState` | Use a skeleton that matches the table or panel during loading. Give an empty list, filters with no matches, and a fetch failure distinct messages.                                                                     |
| Financial result status                        | Identify limited, estimated, or unavailable results next to the metric and make the reason available there. For example, show «ناموجود» when an unknown collection date prevents calculation of the projected balance. |

#### Overlays

| Component                    | Approved behavior                                                                                                                                                                          |
| ---------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `Dialog` and `ConfirmDialog` | Use a shared dialog for required questions and sensitive confirmations. Name the action in the title and confirmation button. Set initial focus to the safe option for a sensitive action. |
| `Drawer`                     | When a drawer is the chosen surface, show details or a focused edit form for one record. Keep Save available while scrolling. When a user closes a form with unsaved changes, offer «ادامهٔ ویرایش» and «کنار گذاشتن تغییرات». |
| `Popover`                    | Show a short selection, such as a column filter, next to its trigger. Keep the popover inside the viewport on mobile.                                                                      |

Use shared behavior for opening, closing, focus, and scrolling. On `Escape`, close only the topmost overlay and return focus to its trigger. Dismissing a required question preserves the question and its waiting state so the user can resume the workflow.

### Server Action Notifications

- Use one shared toast pattern for user-initiated server actions such as saving, posting, deleting, sending, exporting, and running batch actions. Keep appearance, placement, feedback states, and copy consistent. A short Persian message identifies the action and its result.
- Announce success after server confirmation. For a long-running operation, show that it has started and then show the final outcome when available. For batch actions, report successful, skipped, and failed counts as applicable.
- Keep field and row errors visible in context alongside the toast. Show the state of automatic data reads in the affected part of the page.

## Amount Grouping

- In forms, filters, tables, drawers, and dialogs, group the integer part of monetary and price values into sets of three digits from the right, using a thousands separator such as `۱۲۳٬۴۵۶٬۷۸۹`. Use the same rule for rial and toman and display the unit explicitly.
- Format the value while users type, edit, or paste. Preserve caret position, text selection, and normal digit deletion and replacement. Accept Persian and Latin digits and display Persian digits consistently.
- Use the exact raw value without separators for validation, calculations, storage, and server requests. Preserve the sign and fractional precision allowed by the domain. Require explicit rounding or unit conversion. Keep empty values distinct from zero.
- Centralize this behavior in the shared amount control. Apply it only to monetary amounts and prices, with dedicated formatting for percentages, quantities, dates, account numbers, and identifiers.

## Drawer Experience and Appearance

- Give every drawer a polished visual treatment and a clear, practical interaction flow.
- Use precise hierarchy, typography, spacing, consistent icons, subtle surfaces, and purposeful motion. Keep financial information readable and tasks fast.
- Apply the approved font and tokens in this specification. Use weight 500 for headings. Earlier themes remain historical references.

## Drawer Layout and Interaction

- Put the submit or save action on a dedicated row spanning the form or drawer footer.
- Expose content directly in clearly grouped sections with a consistent hierarchy. Keep required information and fields visible. Use static sections in drawers.
- When a task's volume or complexity exceeds a drawer's capacity, reassess the workflow and move it to an appropriate surface.

## Fields and Icons

- The November 23, 2026 decision requires a red `*` using the `danger` token beside each required field label. Update conditional requirements with the actual form state. Reserve the asterisk for required fields and announce the requirement to assistive technology.
- Align read-only fields in every drawer at the shared 64 px height. Keep corresponding fields in the same order and position in side-by-side comparisons. Keep subsequent rows aligned when display values are long.
- Give controls of the same type a consistent height. Keep editable multiline text, validation errors, and limitations that affect financial results fully readable.
- Truncate long display values, including journal descriptions, with an ellipsis. Offer the full text through the shared tooltip on mouse, keyboard, and touch when the value is visibly truncated.
- Give every drawer field a meaningful icon from the existing icon library, including editable inputs and read-only details. Use consistent size, stroke, placement, and color in RTL layouts.
- Keep visible field labels and hide decorative icons from assistive technology when they duplicate the label. Implement the pattern in shared components for every drawer.

## Drawer Review Scope

- The user identified the existing bank transaction drawer as a design problem. Review it explicitly during the redesign using this specification as the baseline.
- Apply these principles to every drawer. The user's preference superseded the earlier proposal for expandable drawer sections.
- Implement and test each drawer. The opening section records the separate visual approval of the prototype.

## Dialogs and Modals

- Apply the same shared icon, alignment, and tooltip patterns in dialogs and modals. Reuse `DetailField`, `ControlLabel`, `DetailGroup`, and `DetailSection` across these surfaces.
- Use 64 px read-only fields and 44 px single-line controls of the same type. Keep editable multiline text, error messages, and sensitive confirmation copy fully readable.
- Use the shared dialog behavior for titles, closing, focus, Escape, scrolling, and viewport constraints. Let users scroll through long content within the mobile viewport.
- Expose sections directly. Make the full value of truncated text accessible with mouse, keyboard, and touch.

## In-Page Forms

- Apply the shared icon, alignment, and tooltip patterns to standalone forms, search, and in-page filters.
- Reuse the components in `components/ui/field-layout.tsx`. Use `ControlLabel` for labels with icons and `DetailField` or `DetailGroup` for read-only values. Use `SearchInput` for single-line search. A selector with no visible label may use a meaningful icon inside `SelectTrigger`.
- Use 44 px for single-line controls, 24 px for short labels, and 64 px for read-only values. Let error messages grow and keep editable multiline text fully available.
- Make long file names and read-only values accessible through the shared tooltip on touch and keyboard. Keep the tooltip trigger free of nested interactive controls.
- Company creation, sign-in or registration, and reconciliation forms must fit at mobile widths and maintain proper label associations.

### Financial Forms and Page Patterns — December 12, 2026

- Use shared page patterns for lists, record details, operations, reports, and dashboards. Apply the [page design decisions](#page-design-decisions) when choosing the surface for focused record tasks and dense workflows such as multi-line journal entry and reconciliation.
- Give journals, invoices, and receipts a shared layout for key details, line items, live totals, and submission actions. In multi-step workflows, show errors on the affected row and offer draft saving as a separate action from final approval.
- On a version conflict, show the current version and differences. Preserve entered values for review. Apply approval to the reviewed version.
- Use the appropriate text direction when forms and tables mix Persian with account numbers and identifiers. Verify touch, keyboard, focus, and reduced motion in the actual example.

## Shared Table Specification — December 12, 2026

- Use a shared table component throughout the project, with consistent headers, filtering, sorting, pagination, selection, and row actions. Each module defines the columns and controls relevant to the table's task and data.
- Use headings and column order appropriate to the task. Display amounts with explicit units and aligned numerals. Distinguish zero from unavailable values. Sort amounts, numbers, and dates by their underlying values.
- Use the shared selection and batch-action controls in tables that support a common operation across multiple rows. Put actions for an individual record in its row menu.
- Start Excel import from the relevant table's toolbar. Offer Excel and PDF export for every table within the user's permissions. Export all results matching the active filters across all pages.
- Prioritize the essential columns at mobile widths. In a financial table, prioritize the identifier, amount, and status. Keep other columns available through horizontal scrolling within the table and open full details from the row in the chosen detail surface.

### Batch Actions

- Let users select individual rows with the shared checkbox. The header checkbox selects or clears selectable rows on the current page and shows the indeterminate state when only some are selected.
- When rows are selected, show their count, a clear-selection control, and the applicable batch actions in the shared table toolbar. Keep the selection controls accessible by touch and keyboard. Each table defines its supported batch actions according to its workflow.
- Apply the chosen action to the explicitly selected records. Clear the selection when the page, filters, or company changes. When a table offers export of selected rows, label it distinctly from export of all filtered results.
- Validate the current permission, eligibility, and required record version for each selected row on the server. For sensitive actions, present the action and affected count for confirmation and apply the existing approval rules to every record that requires them.
- Show progress while the action runs and prevent duplicate submissions. Report how many records succeeded, were skipped, or failed, as applicable. Identify affected rows and give a concise reason for skipped or failed records. Preserve the selection of unsuccessful rows when they remain visible so the user can review them.

### Column Filters

- Give each data column an independent filter in its header. Keep filtering, searching within a column, and clearing a filter at the column level. Reserve filter controls for data columns and omit them from actions, selection, and display row numbers.
- Place the shared filter control next to the column name. Give it an accessible name, a visible active state, and a local clear action. Apply multiple active column filters using AND. When Escape closes the filter, return focus to the column header button.
- Choose the filter control and operators according to the column's data type.
- Apply filters to all authorized table data before pagination. For server-paginated tables, execute column filters on the server so results and exports share the same scope. Preview filtering changes only what the preview displays.
- Select financial basis, valuation date, and report parameters within the report workflow. Place save and export actions in their designated positions in that workflow.

| Column type        | Filter control                                                | Example                                                  |
| ------------------ | ------------------------------------------------------------- | -------------------------------------------------------- |
| Amount or number   | Exact value, minimum, maximum, or numeric range               | 10 to 50 million rial                                    |
| Date               | Exact date or range using the shared Jalali picker            | Due dates within one month                               |
| Options            | One or more options from the values allowed for that column   | «پیش‌نویس» or «در انتظار تأیید»                          |
| Text or identifier | Text search or exact match, according to the column's purpose | Part of a journal description or an exact invoice number |

## Excel Imports and Data Synchronization — November 28, 2026

- Start every Excel and CSV import, including chart of accounts and Moadian workspace imports, through the shared «ورود اطلاعات از اکسل» control in the relevant table toolbar. Keep file selection, specialized settings, preview, and confirmation in that workflow. Use this toolbar as the import entry point.
- Let users download the standard template or select their own workbook. Make the AI-proposed mapping for a custom workbook editable and subject to confirmation. Identify ready, invalid, and duplicate rows in the preview for review. When receiving documents through a specialized workflow, show extracted values next to the relevant portion of the image or PDF.
- Synchronize data automatically and show errors in context. Omit manual refresh, reload, and fetch retry controls. When a version conflict occurs, require review of the current version before confirmation. Label Moadian inquiries and processing reruns with their specific business actions.

## Table Row Actions — November 26, 2026

- Use the [row actions reference image](docs/design-reference/table-row-actions.png) for layout. Put a row's actions in one horizontal ellipsis menu in the actions column, including when a single action is available. Show the trigger only on rows with an available action.
- Give the shared button a 44 px touch target and an accessible name. Anchor the menu to the button in RTL and reposition it at viewport edges. Use concise Persian labels and right-aligned icons. Keep the trigger and menu independent of data column widths and composition.
- Use the approved white surface, `border`, panel radius, `shadow-overlay`, and IRANYekanX text. Use indigo icons on `primary-soft` and the semantic danger token for destructive actions. Follow shared motion and reduced-motion preferences.
- Open the menu by click, touch, or keyboard. Arrow keys move between items. Escape closes the menu and returns focus. Apply permissions, disabled states, destructive confirmation, and the chosen action surface within the row action workflow.
- Place Add in the page header. Keep filters in column headers and whole-table import and export in the toolbar. Preserve the separate roles of data links, row selection controls, and branch expansion controls.

## Metrics and Financial Charts — December 12, 2026

- Use shared metric card and chart components and approved theme tokens across dashboards and reports.
- Show the metric name, value, unit, and period. Show percentage change when the comparison period is identified and comparable.
- Use line charts for trends and bar charts for comparisons across categories. Make exact values available by mouse, touch, and keyboard.
- Show unavailable values as gaps in time series and show actual zeros as zero. Use a dashed line and the label «پیش‌بینی» for forecast series.
- When a metric or chart supports drill-down, open the relevant report or table with its period and active filters preserved.

In the liquidity view, show cards for usable cash, the lowest projected balance, and the first projected shortfall. In the chart, identify the actual balance, projected series, and operating cash floor. Selecting a shortfall day opens the receipts and payments that affect that day.

## Report Builder and Dashboard Design

Approved on December 12, 2026. Provide the 32 selectable widget types below, including 30 visualization types, one reusable metric card type, and one reusable table type. Users can add multiple instances of a type. Each widget has its own data source, meaningful filters, entity scope, and display settings. Turning a report into a dashboard retains its widget configuration and layout.

### Widget Catalog

| No. | Widget type | Example use and widget-specific filters |
|---|---|---|
| 1 | Line chart | Sales or cash balance over time. Select the measure and daily, weekly, or monthly intervals. |
| 2 | Stacked area chart | Revenue composition over time. Select sales channels and product groups. |
| 3 | Range band chart | Base forecast and the range across scenarios. Select cash accounts, forecast horizon, and scenarios. |
| 4 | Line and column combination chart | Sales and profit margin in the same period. Select the measures for the line and columns and the period. |
| 5 | Column chart | Compare monthly amounts. Select the accounting basis, display unit, and periods. |
| 6 | Ranked horizontal bar chart | Rank top-selling items or customers by outstanding balance. Select the ranking measure and number of results. |
| 7 | Grouped column chart | Compare actuals and budget by branch or cost center. Select the budget version and comparison dimension. |
| 8 | Stacked bar chart | Show receivables composition by customer or branch. Select the aging buckets. |
| 9 | 100% stacked chart | Compare the percentage mix of payment methods or channels. Select comparable groups. |
| 10 | Waterfall chart | Explain changes in profit or cash balance. Select the starting point, endpoint, and change drivers. |
| 11 | Pareto chart | Show cumulative contribution by item or customer to sales, cost, or receivables. Select the measure and cumulative share threshold. |
| 12 | Bump chart | Compare ranks across periods. Select the entity dimension, ranking measure, and number of ranks. |
| 13 | Small multiples | Compare sales patterns across branches. Select the entities and a common scale. |
| 14 | Matrix heatmap | Compare profit margins by product group and channel. Select row and column dimensions and the color measure. |
| 15 | Calendar heatmap | Show concentrations of checks or incoming payments due by date. Select obligation type and status. |
| 16 | Scatter plot | Compare profit margin and collection delays by customer. Select two measures and a minimum transaction count. |
| 17 | Bubble chart | Compare sales and margin by item. Select the axes and a bubble-size measure such as inventory value or sales. |
| 18 | Histogram | Show the distribution of invoice amounts or days overdue. Select the bins and document type. |
| 19 | Box plot | Compare collection or delivery time distributions across branches. Select the grouping and minimum sample size. |
| 20 | Dumbbell chart | Compare a measure at two dates or in two scenarios. Select the two comparison points. |
| 21 | Bullet chart | Compare actuals against a target, budget, or operating floor. Select the benchmark and performance ranges. |
| 22 | Treemap | Show how item groups and subgroups contribute to inventory value or sales. Select the hierarchy depth and size measure. |
| 23 | Sunburst chart | Explore costs from cost center to account. Select the hierarchy root, depth, and amount basis. |
| 24 | Sankey diagram | Trace sales from channel to settlement method, or material to production order. Select the flow stages and minimum visible amount. |
| 25 | Funnel chart | Follow quotes through orders, delivery, and collection. Select the stages and whether to measure count or value. |
| 26 | Donut chart | Show a short list of categories such as payment methods. Select the categories and threshold for grouping them under Other. |
| 27 | Timeline or Gantt chart | Show production orders or commitments on a schedule. Select status, time horizon, and event type. |
| 28 | Geographic map | Show sales or receivables by province. Select the customer or branch geography and the financial measure. |
| 29 | Diverging bar chart | Show positive and negative budget variances. Select the comparison basis, reporting dimension, and threshold. |
| 30 | Radar chart | Compare normalized metrics across branches or production lines. Select comparable measures and the normalization basis. |
| 31 | Metric card | Show a value, unit, period, change, and optional target. Use the same card type for each instance. |
| 32 | Data table | Configure columns, grouping, totals, column filters, sorting, and export. Offer pivoting as a mode of this same table type. |

### Filters, Entity Scope, and Drill-Down

- Apply report-level filters such as period, branch, and display unit to compatible widgets. Indicate which report-level filters each widget uses. Derive widget-specific filters from the visualization type and data source.
- For each applicable entity dimension, let the user include all authorized records, include selected records, or break out selected records separately. For example, one sales widget can show three selected branches separately while another shows the total across all authorized branches. Offer only entity dimensions and choices that are relevant to the data source and authorized for the user.
- Let widget-specific filters narrow the report scope. Use the same effective scope and calculation basis for preview, display, drill-down, and export.
- Let users open the details behind a point or bar. Offer an explicit option to apply that selection as a filter to compatible widgets.

### Section Layout and Direct Manipulation

- Build reports from sections that can sit side by side or span the full width. A section can contain one or more widgets. Users can reorder and resize both sections and widgets and move widgets between sections.
- Provide meaningful width fractions, including `1/5`, `1/4`, `1/3`, `1/2`, `2/3`, `3/4`, and full width. Offer automatic height and fractional heights relative to a defined height for the layout row. Give each chart enough space for its data and labels.
- Preview the drop location and resulting layout during drag and resize. Provide undo and keyboard equivalents for moving and resizing. Use shared motion feedback during these interactions.
- Provide desktop and mobile previews. Stack narrow sections in reading order on mobile and preserve the space each visualization needs to remain readable.

## Navigation — November 1, 2026

- Use the gear menu as the settings entry point. It contains a header, instant search over authorized settings, category cards, results, and a footer.
- Use Didban Mali's `primary`, `primary-hover`, and `primary-soft` tokens and approved typography for the gear menu.
- Place source management in the «فایل‌ها و منابع» category of this menu: data sources, import templates, and evidence retention. Keep connection management in its own section of the gear menu. Show each record's source evidence with the record itself. There is no standalone document or processing-run list. Offer company settings, members, periods, cost, and model settings through the same permission-scoped catalog. Preserve dedicated routes and authorization checks.
- Place the assistant at the lower left, 16 px from the edge on mobile and 24 px on desktop. Use a floating non-modal chat. Keep the conversation across pages in the same company and clear it on company change or session end. Enter sends, Shift+Enter inserts a new line, and Escape closes the chat and restores focus.
- Use actual, versioned messages and metrics through the API. Show the active company and material action details for confirmation when required. Report the outcome and provide the record reference or authorized link for operations performed through the assistant.

### Navigation Update — December 12, 2026

- Keep the active company and period visible in a fixed header. Global search returns only authorized routes and records. Column filters stay in the relevant table headers.
- Restore columns, filters, and sort order in saved views. Restore the user's list position after returning from record details. Use shared keyboard shortcut patterns.

## Icons and Interaction — November 1, 2026

- Give metric cards icons relevant to their measures and shared motion for card entrances, genuine value or unit changes, and loading. Keep amounts exact.
- Use indigo `primary` as the default icon color. Use semantic status colors and white on colored surfaces where required for readability. Continue using the secondary text token for supporting text.
- Give buttons, navigation items, and options brief, consistent hover and pressed feedback. Reserve the pointer cursor for interactive surfaces. Exclude inactive conditional fields from the DOM and validation. Preserve the selector's focus when a conditional field appears.

### Page Title Update — November 1, 2026

Show a 24 px topic icon and 24 px title text on every page. Use IRANYekanX Medium at weight 500. The approved 24 px size replaces the earlier 26 px size.

## Adding and Editing Records

Choose the add and edit surface for each entity using the [page design decisions](#page-design-decisions). When using a drawer, use the shared side drawer anchored to the edge of the viewport. Keep errors and required previews with the form. Keep column filters in their headers. Use dedicated workflows for standalone operations and sensitive confirmations.

The December 9, 2026 decision places the primary add action opposite the title in the shared page header, including in an empty list. Start Excel or CSV import from the table toolbar and row-specific actions from the row.

Keep table imports in the shared import drawer. Use `Dialog` or `ConfirmDialog` for required questions and sensitive confirmations.

## Button Surfaces — December 9, 2026

- Give every button and button-styled link (`Button` and `ButtonLink`) a visible surface across page headers, panels, notices, drawers, tables, and supporting controls. Use `primary`, `surface` with a `border`, `primary-soft`, or `danger-soft`.
- Keep `TruncatedText` as clickable inline text with its text styling.

## Print and PDF — December 12, 2026

Use shared RTL print layouts for Persian invoices, journals, and reports. Identify the company, period, page number, and report version. Repeat table headers on subsequent pages and use landscape orientation for wide documents.

## Shared Financial Workflows — December 12, 2026

| Workflow                          | Approved design                                                                                                                                                                                                                                                                                                           |
| --------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Posting, approval, and correction | Show the exact version, amount, lines, and evidence together for review. Require another review when the version changes. Open posted journals read-only and make authorized reversal and replacement actions available from the record. Show the versions and links between the original and corrections in the history. |
| Permissions and audit             | Give each user a grid of modules and actions. Show whether each effective permission comes from their role or an individual setting. Use independent controls for posting, report approval, and viewing payroll. Show who made each change and when.                                                                      |
| Reconciliation                    | Present both sources side by side in one workspace. Update each side's total and the remaining difference as rows are selected. Support one-to-many and many-to-many matching in the same view. Show the likely cause, evidence, and proposed action for review.                                                          |
| Work queue and period close       | Show the amount, priority, owner, and due date of each case with a link to the relevant workflow. Show blockers, open discrepancies, and evidence alongside the closing checklist. Let users reopen the exact version of the final package.                                                                               |
| Report builder and dashboard      | Put the preview in the center. Configure sources, columns, filters, grouping, and formulas in a settings panel. Let users save the view and arrange report components on a dashboard. Identify whether the dashboard is fixed or live and which components share its filters.                                             |
| Report delivery and notifications | Show the report version, channel, recipient, and scheduled time before confirmation. Show each delivery's status in the report's history. Link notifications to the item that needs action and manage messaging connections in settings.                                                                                  |
| Assistant and AI analysis         | Show the result, evidence, assumptions, and proposed action. Link figures and claims to the underlying report or record. Let users turn a result into a report or carry out a permitted operation through its authorized workflow. Show the required review or confirmation and the resulting record reference. Switch conversation context when the company changes.                                                   |
| Setup and support                 | Guide users through company setup, the period, chart of accounts, data import, and opening balance checks. Provide a sample company for practice. Open support requests from the relevant task and show the information that will be attached before submission.                                                          |

Follow [Financial Rules and Approved Decisions](docs/financial-rules.md) for each workflow's access, approval, versioning, and financial effects.

## Specialized Pages and Workflows — December 12, 2026

| Area                             | Approved design                                                                                                                                                                                                                                                                                                                                              |
| -------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Accounting core                  | Give the chart of accounts a tree view and account details. Use a line-item editor for journal entries. Link ledger balances to account activity and journals. Provide dedicated views for fixed assets and budgets with traceable changes by version or period.                                                                                             |
| Purchasing, sales, and inventory | Show links between orders, receipts or deliveries, invoices, returns, and settlements in record details. Show ordered, delivered, and remaining quantities for each line. Let users trace inventory quantity and cost from the stock ledger to movements and source evidence.                                                                                |
| Treasury and liquidity           | Keep actual cash reporting and the 30-day forecast at separate destinations. Show the first shortfall and cash floor at the top of the forecast. Let users open each day's receipts, payments, and assumptions. Compare scenarios with the baseline using the date and amount of their impact.                                                               |
| Payroll                          | Give each payroll period a workspace for time and attendance, calculations, preview, error correction, approval, and payment. Give payslips, insurance lists, and payroll tax lists their own preview, status, and version. Show personal details according to permissions.                                                                                  |
| Tax and Moadian                  | Show internal invoice status separately from Moadian transmission or response status. Associate each validation error with the affected field or row. Show the transmission, inquiry, correction, and cancellation history in the invoice details.                                                                                                           |
| Manufacturing                    | Center the workspace on the production order. Track the bill of materials version, planned and consumed materials, partial output, quality control, scrap, and subcontractor costs in the same case. Trace the difference between actual and estimated cost to materials, time, and overhead. Make the lot traceable from raw materials to the sold product. |

## Reference Workflows for Design Review — December 12, 2026

Review the shared patterns in these three representative workflows.

1. Enter and approve a multi-line journal, including line entry, validation, and draft saving.
2. Reconcile bank records by comparing two sources, selecting rows, reviewing evidence, and evaluating the proposed action.
3. Investigate a cash shortfall from the metric and chart through the shortfall date, evidence, and related action.

When running these examples, record accessibility, keyboard, touch, narrow-width, and reduced-motion results. Apply the shared patterns to commercial and manufacturing workflows.
