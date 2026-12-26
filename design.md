# Didban Mali Design Specification

This specification is the sole design reference for the Didban Mali user interface. It governs every page, component, and state in this repository. See [Product and Scope](docs/product.md) for product scope and behavior and [Financial Rules and Approved Decisions](docs/financial-rules.md) for access, approval, versioning, and financial effects. Approval dates are recorded in the [design decision history](#design-decision-history). Earlier design documents and the retired prototype are recoverable from Git.

## Reference and Scope

### Approved Baseline

- The visual baseline covers palette, composition, surfaces, spacing, typography, and motion in this specification. Apply the same baseline to new pages according to their purpose. Seek the user's direction before changing the visual style, increasing heading sizes or weights, or restoring a previous palette.
- Build shared product components with actual data and behavior. Examples, sample figures, and labels in this specification are illustrative. Verify the model provider integration, unimplemented states, and reduced-motion behavior separately.
- This specification complements [repository instructions](AGENTS.md).

### Art Direction

- The December 19, 2026 visual baseline draws on the local KhoshHesab admin interface specification (`KhoshHesab/design.md`) and its shared interaction patterns. Apply its calm, compact workspace structure throughout Didban Mali using the warm light palette approved on December 26, 2026.
- Create hierarchy through typography, spacing, indentation, and quiet surface changes. Place page headings directly on the canvas. Use borderless ivory sections, tinted controls, and fine separators only where they communicate structure. Reserve shadows for floating menus, dialogs, drawers, and toasts.
- Keep routine accounting screens dense and readable, with clear actions, restrained charts, and concise Persian labels. Group related information using spacing and softly tinted surfaces. Use shared primitives for both ready and loading states.
- Apply the visual baseline to Didban Mali's own financial workflows, navigation, permissions, and evidence requirements throughout this specification.

## Visual Foundation

### Color Tokens

| Role                     | Value     |
| ------------------------ | --------- |
| Canvas                   | `#FAF6ED` |
| Primary surface          | `#FFFEFA` |
| Input background         | `#FFFFFF` |
| Input border             | `#74988E` |
| Light mint feedback      | `#EDFAF3` |
| Mint hover               | `#DDF5E9` |
| Scrollbar thumb          | `#518D82` |
| Primary text             | `#213934` |
| Dialog and drawer backdrop | `#302C27` at 16% opacity |
| Supporting text          | `#56665F` |
| Border                   | `#E8E1D1` |
| Primary action and text  | `#087569` |
| Primary action hover     | `#066B60` |
| Soft brand surface       | `#E0F3EC` |
| Primary chart series     | `#087E70` |
| Analytical green         | `#285C54` |
| Soft analytical surface  | `#E9F2EE` |
| Terracotta accent        | `#B55236` |
| Soft accent surface      | `#FBE9DC` |
| Success                  | `#2E714D` |
| Warning                  | `#855710` |
| Error                    | `#A33944` |

- Use the warm light theme across the web application. Place ivory navigation and content surfaces on a cream canvas. Use dark green text, quiet borders, and matte surfaces. Define colors as semantic tokens and consume them through Tailwind and the shared chart renderer.
- Use ivory for component surfaces, white for editable fields, and light mint for row feedback. Use teal for actions and focus, with mint for selected surfaces. Use the darker action color for small text on tinted backgrounds. Mix 10% of each status color with the primary surface for its soft background.
- Start charts with teal. Use analytical green and terracotta for additional series. Use a single teal-to-green scale for ordered values in heatmaps and maps. Use thin lines and light fills for trends.

### Typography

| Role | Font | Size | Weight |
| --- | --- | --- | --- |
| Page title | IRANYekanX | 24 px | 600 |
| Dialog and empty-state title | IRANYekanX | 20 px | 600 |
| Major section or report title | IRANYekanX | 20 px | 500 |
| Standard section and chart title | IRANYekanX | 16 px | 500 |
| Product name in navigation | IRANYekanX | 16 px | 500 |
| Default dashboard summary | IRANYekanX | 16 px on mobile, 18 px on wider screens | 600 |
| Other dashboard and period metrics | IRANYekanX | 28 px | 600 |
| Body text | IRANYekanX | 14 px | 400 |
| Standard control and action | IRANYekanX | 14 px | 500 |
| Secondary metadata | IRANYekanX | 12 px | 400 |

- Preserve the Didban Mali IRANYekanX font family for Persian and Latin text, identifiers, and numerals. Register actual Regular, Medium, DemiBold, Bold, and ExtraBold weights at 400, 500, 600, 700, and 800, using available project font files and disabling synthetic bold. Use tabular numerals for comparable amounts. Preserve readable mixed-direction text and let headings wrap on narrow screens.
- Keep validation errors and information that affects a financial decision at body size. Follow the separate [PDF requirements](#print-and-pdf).

### Geometry and Motion

- Use 8 px corners for content and summary surfaces, dialogs, controls, and navigation selections, and pill-shaped status badges. Keep the standard control height and touch targets at least 44 px. Unit choice cards use a minimum height of 48 px.
- Center the content frame with a maximum width of 1600 px. Use horizontal gutters of 16 px below 640 px, 24 px from 640 through 1535 px, and 32 px at 1536 px and above. Use 16 px vertical padding on narrow screens and 20 px on larger screens, with 16 px between stacked sections and 8–12 px within related groups.
- Use 150 ms control feedback, 180 ms simple content fades, and a 220 ms route entrance with 8 px vertical travel. Use 150 ms menu entrances and 120 ms exits, 210 ms dialog fade and scale entrances and 180 ms exits, and 220 ms drawer entrances and 180 ms exits. Animate sidebar changes over 200 ms. Centralize these timings in shared motion tokens.
- Drive motion from real loading states, exact financial figures, and server-reported status. Honor reduced motion while preserving equivalent static feedback.
- Start press feedback in 75 ms and return to rest over the standard control duration. Let tab indicators travel between selections, including wrapped RTL rows. Reverse overlay transitions from their current position. Use a short vertical entrance for changed metric values and keep the exact value visible.
- Follow the pointer during widget moves and snap resizing to the supported grid. In a single-series line chart, move the marker and exact value label between recorded points. Preserve gaps, distinguish zero from missing data, and open available evidence on tap or keyboard activation. Keep motion free of halos and moving light.

### Icons and Interaction

- Use Solar icons by 480 Design. Use Bold Duotone for primary navigation and section identities, Line Duotone for field and detail indicators, and Linear for compact actions and directional controls. Use a 1.75 px stroke for line icons, 18 px for standard indicators, and 20 px for prominent controls.
- Use the primary color for active controls and relevant icons, the supporting text color for secondary indicators, semantic status colors for feedback, and ivory on solid primary surfaces where needed.
- Give buttons, navigation items, and options brief, consistent hover and pressed feedback. Reserve the pointer cursor for interactive surfaces. Exclude inactive conditional fields from the DOM and validation. Preserve the selector's focus when a conditional field appears.

## Experience Principles

### User Experience

- Provide a simple shared home summary for advisers, finance teams, and executives. Put specialized details in dedicated areas with assigned access.
- Start Excel imports from the table toolbar and receive documents through their specialized workflows. When inputs are unambiguous, prepare the document type and proposed mapping for the user to review in the preview.
- Show actual processing stages, files, missing data, questions, and results in the processing case. Restore the case state after refresh or navigation.
- Use a shared dialog for required questions, with supporting file evidence and clear choices. Ask one question at a time and combine questions that share a cause. Keep the entire batch paused until it receives an answer. Let users reopen a dismissed question from its persistent notification or case. Preserve typing and focus during repeated data updates.
- Distinguish limited, stale, paused, failed, and complete results. Show file transfer and analysis completion as separate statuses.
- Give automated reports the label «تولیدشدهٔ سامانه» and a separate financial approval status. Link in-app notifications to the item that needs attention. Deliver reports through the report delivery workflow using an authorized version and recipient.
- Keep essential information and the primary action available at narrow widths. Support touch and keyboard use for entry, correction, and approval. Keep horizontal scrolling inside wide tables and make row details readable in the selected detail surface.
- Default to rial, show the unit, and allow a switch to toman. Distinguish missing data from zero. Display Persian dates and numerals and use the appropriate reading direction for identifiers.

### Page Design Decisions

- The implementing agent owns the page layout, grouping, information hierarchy, section order, and choice of shared components. Design each page around its primary user task and make the next action clear. Show the company, period, and reporting basis where they affect the decision. Use the [reference workflows](#reference-workflows-for-design-review) to review shared patterns.
- Use one primary data table per page by default. Use additional tables when the same task requires several data sets in view, such as comparing two sources during reconciliation. Give each table a clear purpose and account for its effect on navigation, readability, and mobile layout in the UX review.
- Choose a dedicated page, drawer, or another appropriate shared pattern for each entity's create, view, edit, and delete workflows. Base the choice on the fields and relationships, task complexity, space needed, and how much list or workspace context the user needs to retain. Different operations on the same entity may use different surfaces. Table imports always use the shared import drawer. Follow the established confirmation and approval rules for sensitive actions.
- Follow the approved theme, shared component contracts, and financial controls. Apply the current permissions, record status, and exact version requirements. Link financial figures and AI suggestions to available evidence. Ask the user before changing an approved rule, product scope, or financial, permission, or approval behavior.

### Motion and Automatic Feedback

- Give user interactions consistent animated feedback through shared motion tokens. Cover navigation, opening and closing components, button state changes, filter application, chart updates, and widget drag and resize. Start feedback when the interaction occurs and use the actual request state for pending and completed feedback.
- Use the same press feedback for links, buttons, and menu options. Highlight the pending link and show a loading status at the bottom of the viewport when navigation is still pending after 180 ms. Reveal the destination when it commits. Keep the active tab indicator aligned with its previous selection when a route replaces the strip.
- Move anchored menus from the trigger side, drawers from their opening edge, and centered dialogs around their center. Synchronize the backdrop with the dialog. Keep an exiting overlay inert until its transition finishes, then restore focus to the opener or its fallback.
- Keep page transitions, step changes, selections, overlays, and loading-to-data transitions continuous and free of layout shifts. Coordinate simultaneous motion and preserve state across unrelated renders.
- Keep the workspace at least as tall as the area below its header. During pending navigation, gently dim the current content after 75 ms and keep it readable. Reveal the destination in place and preserve tab focus when changing registers.
- Use the same motion language for metric card entrances and genuine value changes.
- Derive progress from actual server events. Use measured progress, actual wait times, and accurate financial figures. Keep the final number readable.
- During reprocessing, keep the previous valid result visible and mark it as stale. Identify interim data as provisional.
- Match skeletons to the ready layout at the same viewport width, including table toolbars, known column headers, and action positions. Keep decorative placeholders outside the accessibility tree and announce loading through the shared status component.
- Design for reduced motion, keyboard navigation, focus, and touch from the start. Give users a static way to understand every state.

## Shared Components

Shared components derive their appearance and behavior from the approved theme tokens. Apply IRANYekanX typography, RTL layout, and reduced-motion support across forms, tables, filters, and overlays.

### Button (`Button` and `ButtonLink`)

| Variant     | Surface             | Use                               | UI example             |
| ----------- | ------------------- | --------------------------------- | ---------------------- |
| Primary     | Teal                | Main action for a form or section | «ذخیرهٔ سند»            |
| Secondary   | Soft brand surface  | Peer or reversible action         | «انصراف», «خروجی اکسل» |
| Soft        | Soft mint           | Supporting action                 | «پیش‌نمایش گزارش»      |
| Destructive | Danger outline      | Deletion or sensitive reversal    | «حذف پیش‌نویس»         |

- Use solid primary buttons for main actions, soft brand surfaces for secondary actions, and a danger outline for destructive actions. Use transparent primary-text ghost controls for compact contextual actions such as close, search, and navigation, with visible hover and focus feedback. Keep `TruncatedText` as clickable inline text with its text styling.
- Give each form or drawer one clear primary action. Put the submit or save action on a dedicated row spanning the form or drawer footer.
- Provide targets of at least 44 × 44 px. Give icon-only buttons, including close and row menu controls, accessible names. Provide distinct hover, focus, pressed, busy, and disabled feedback.
- Keep the button width stable during submission, show the actual state with a label such as «در حال ذخیره», and prevent duplicate submissions. On failure, keep the form open with the entered values and show the error in context.

### Field and Input (`Field` and `Input`)

- Use white fields with a thin green boundary. Emphasize the border in primary teal on hover, focus, and expanded selection. Keep the keyboard focus indicator, danger feedback for invalid values, and cream disabled surface. Give each field a persistent label. Mark required fields as described in [Fields and Icons](#fields-and-icons).
- Show a specific validation message below the affected control and associate the message with the control for assistive technology. For example, «تاریخ سررسید را وارد کنید». After an invalid submission, focus the first field with an error.
- Follow the [amount grouping rules](#amount-grouping), show the unit explicitly, and preserve the raw value at full precision. Keep empty values distinct from zero. Use the shared Jalali date picker and preserve the correct reading direction for identifiers.

### Selection Controls (`Select`, `Checkbox`, and `Switch`)

| Control    | Use                                                                                | Approved behavior                                                                                                                                                                                         |
| ---------- | ---------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `Select`   | Select one value, such as an account, warehouse, financial period, or counterparty | Always show the current value. Provide search for long lists such as the chart of accounts. Allow clearing only on optional fields.                                                                       |
| `MultiSelect` | Select any number of named accesses or values | Keep the selected values visible in a single labelled control and show checkable options in the dropdown. Support keyboard and touch, and search long lists. |
| `Checkbox` | Select several rows or options, including permissions                              | The header's «انتخاب همه» applies only to selectable rows on the current page. Use the indeterminate header state for partial selection and show the selected row count.                                  |
| `Switch`   | Toggle a binary setting                                                            | In forms, persist changes with «ذخیره». Use immediate updates only for standalone, reversible settings. On a failed immediate update, restore the last saved value and show the error next to the switch. |

Use the approved theme and support mouse, keyboard, and touch in RTL layouts. Provide a recognizable cue beyond color for selected, focused, disabled, and error states.

### Status and Feedback

| Component                                      | Approved behavior                                                                                                                                                                                                      |
| ---------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `Badge`                                        | Show persistent record states with a Persian label and consistent semantic color. Examples include «پیش‌نویس», «در انتظار تأیید», «ثبت قطعی», and «برگشت‌خورده». Show «ثبت قطعی» only after server confirmation.       |
| `FieldError` and `FormMessage`                 | Keep a value error beside its field. Show a form-wide error, such as a journal version conflict, inside the form near the submit action.                                                                               |
| `Toast`                                        | Use the shared [server action notifications](#server-action-notifications) for user-initiated server operations.                                                                                                     |
| `LoadingState`, `EmptyState`, and `ErrorState` | Use a skeleton that matches the table or panel during loading. Give an empty list, filters with no matches, and a fetch failure distinct messages.                                                                     |
| Financial result status                        | Identify limited, estimated, or unavailable results next to the metric and make the reason available there. For example, show «ناموجود» when an unknown collection date prevents calculation of the projected balance. |

### Overlays

| Component                    | Approved behavior                                                                                                                                                                          |
| ---------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `Dialog` and `ConfirmDialog` | Use a shared dialog for required questions and sensitive confirmations. Name the action in the title and confirmation button. Set initial focus to the safe option for a sensitive action. |
| `Drawer`                     | When a drawer is the chosen surface, show details or a focused edit form for one record. Keep Save available while scrolling. When a user closes a form with unsaved changes, offer «ادامهٔ ویرایش» and «کنار گذاشتن تغییرات». |
| `Popover`                    | Show a short selection, such as a column filter, next to its trigger. Keep the popover inside the viewport on mobile.                                                                      |

Use shared behavior for opening, closing, focus, and scrolling. On `Escape`, close only the topmost overlay and return focus to its trigger. Dismissing a required question preserves the question and its waiting state so the user can resume the workflow.

### Server Action Notifications

- Use one shared toast pattern for user-initiated server actions such as saving, posting, deleting, sending, exporting, and running batch actions. Place dismissible success toasts at the upper-right of the workspace, stack up to three, and expire them after six seconds. Keep appearance, placement, feedback states, and copy consistent. A short Persian message identifies the action and its result.
- Announce success after server confirmation. For a long-running operation, show that it has started and then show the final outcome when available. For batch actions, report successful, skipped, and failed counts as applicable.
- Keep field and row errors visible in context alongside the toast. Show the state of automatic data reads in the affected part of the page.

### Amount Grouping

- In forms, filters, tables, drawers, and dialogs, group the integer part of monetary and price values into sets of three digits from the right, using a thousands separator such as `۱۲۳٬۴۵۶٬۷۸۹`. Use the same rule for rial and toman and display the unit explicitly.
- Format the value while users type, edit, or paste. Preserve caret position, text selection, and normal digit deletion and replacement. Accept Persian and Latin digits and display Persian digits consistently.
- Use the exact raw value without separators for validation, calculations, storage, and server requests. Preserve the sign and fractional precision allowed by the domain. Require explicit rounding or unit conversion. Keep empty values distinct from zero.
- Centralize this behavior in the shared amount control. Apply it only to monetary amounts and prices, with dedicated formatting for percentages, quantities, dates, account numbers, and identifiers.

## Forms and Overlays

These rules cover drawers, dialogs, modals, and in-page forms.

### Drawers

- Give every drawer a polished visual treatment and a clear, practical interaction flow. Use precise hierarchy, typography, spacing, consistent icons, subtle surfaces, and purposeful motion. Keep financial information readable and tasks fast.
- Anchor record drawers to the inline end (left in RTL). Use full viewport width below 768 px, 640 px at tablet widths, and approximately 52% of the viewport constrained to 640–800 px on desktop. Use a fixed ivory header, scrollable body, and fixed action footer. Keep errors and required previews with the form.
- Expose content directly in clearly grouped, static sections with a consistent hierarchy. Keep required information and fields visible.
- When a task's volume or complexity exceeds a drawer's capacity, reassess the workflow and move it to an appropriate surface.
- Apply these principles to every drawer, and implement and test each drawer.

### Fields and Icons

- Show a red `*` using the `danger` token beside each required field label. Update conditional requirements with the actual form state. Reserve the asterisk for required fields and announce the requirement to assistive technology.
- Align read-only fields at the shared 64 px height in drawers, dialogs, and forms. Keep corresponding fields in the same order and position in side-by-side comparisons. Keep subsequent rows aligned when display values are long.
- Give controls of the same type a consistent height: 44 px for single-line controls and 24 px for short labels. Keep editable multiline text, validation errors, sensitive confirmation copy, and limitations that affect financial results fully readable.
- Truncate long display values, including journal descriptions and file names, with an ellipsis. Offer the full text through the shared tooltip on mouse, keyboard, and touch when the value is visibly truncated. Keep the tooltip trigger free of nested interactive controls.
- Give every drawer field a meaningful Solar icon, including editable inputs and read-only details. Use consistent size, stroke, placement, and color in RTL layouts.
- Keep visible field labels and hide decorative icons from assistive technology when they duplicate the label. Implement the pattern in shared components.

### Dialogs and Modals

- Apply the shared icon, alignment, and tooltip patterns in dialogs and modals. Reuse `DetailField`, `ControlLabel`, `DetailGroup`, and `DetailSection` across these surfaces.
- Use the shared dialog behavior for titles, closing, focus, Escape, scrolling, and viewport constraints. Let users scroll through long content within the mobile viewport.
- Expose sections directly.

### In-Page Forms

- Apply the shared icon, alignment, and tooltip patterns to standalone forms, search, and in-page filters.
- Reuse the shared field layout components. Use `ControlLabel` for labels with icons and `DetailField` or `DetailGroup` for read-only values. Use `SearchInput` for single-line search. A selector with no visible label may use a meaningful icon inside `SelectTrigger`.
- Company creation, sign-in or registration, and reconciliation forms must fit at mobile widths and maintain proper label associations.

### Financial Forms and Page Patterns

- Use shared page patterns for lists, record details, operations, reports, and dashboards. Apply the [page design decisions](#page-design-decisions) when choosing the surface for focused record tasks and dense workflows such as multi-line journal entry and reconciliation.
- Give journals, invoices, and receipts a shared layout for key details, line items, live totals, and submission actions. In multi-step workflows, show errors on the affected row and offer draft saving as a separate action from final approval.
- On a version conflict, show the current version and differences. Preserve entered values for review. Apply approval to the reviewed version.
- Use the appropriate text direction when forms and tables mix Persian with account numbers and identifiers. Verify touch, keyboard, focus, and reduced motion in the actual example.

### Adding and Editing Records

- Choose the add and edit surface for each entity using the [page design decisions](#page-design-decisions). Use dedicated workflows for standalone operations and sensitive confirmations.
- Place the primary add or register action opposite the title in the shared page header on the canvas, including in an empty list. Follow the treasury page layout. Use a single visible page title and omit repeated or redundant headings above the primary table. Reserve section headings and contextual actions for distinct secondary sections or embedded workflows. Keep table import, export, filters, and batch actions in the table toolbar. Start row-specific actions from the row.
- Keep table imports in the shared import drawer. Use `Dialog` or `ConfirmDialog` for required questions and sensitive confirmations.

## Tables and Data Exchange

### Shared Tables

- Use an ivory 12 px-radius list surface, primary teal column headers with ivory text and icons, subtle horizontal row dividers, and light mint row hover and focus states. Show active header controls in teal on ivory. Keep the primary identifier column at the right edge in RTL and visible during horizontal scrolling. Preserve the toolbar, filters, pagination, and list position when opening and closing details.
- Use a shared table component throughout the project, with consistent headers, filtering, sorting, pagination, selection, and row actions. Each module defines the columns and controls relevant to the table's task and data.
- Use headings and column order appropriate to the task. Display amounts with explicit units and aligned numerals. Distinguish zero from unavailable values. Sort amounts, numbers, and dates by their underlying values.
- Use the shared selection and batch-action controls in tables that support a common operation across multiple rows. Put actions for an individual record in its row menu.
- Keep whole-table import and export in the toolbar. Offer Excel and PDF export for every table within the user's permissions. Export all results matching the active filters across all pages.
- Approved December 22, 2026. Place every table-specific export control inside the shared toolbar of its corresponding table, including embedded detail tables, reports, dialogs, drawers, and approval previews. Use the same grouped icon, accessible label, and format menu as other tables. When a screen contains multiple tables, attach each export to the table whose data it covers. A whole-report or dashboard export covering multiple widgets, a source-file download, and an export of a different resource retain their own workflow actions.
- Prioritize the essential columns at mobile widths. In a financial table, prioritize the identifier, amount, and status. Keep other columns available through horizontal scrolling within the table and open full details from the row in the chosen detail surface.
- Preserve the separate roles of data links, row selection controls, and branch expansion controls.
- Approved December 25, 2026 (D67). Make the full row clickable wherever a record has an authorized detail view. Clicking a value, badge or empty space opens the same record and version as its detail link or action. Show a pointer on these rows. Keep a keyboard-accessible link, button or menu action for details. Give embedded controls and other links their own targets. Selecting text must leave the list open.

### Batch Actions

- Let users select individual rows with the shared checkbox. The header checkbox selects or clears selectable rows on the current page and shows the indeterminate state when only some are selected.
- When rows are selected, show their count, a clear-selection control, and the applicable batch actions in the shared table toolbar. Keep the selection controls accessible by touch and keyboard. Each table defines its supported batch actions according to its workflow.
- Apply the chosen action to the explicitly selected records. Clear the selection when the page, filters, or company changes. When a table offers export of selected rows, label it distinctly from export of all filtered results.
- Validate the current permission, eligibility, and required record version for each selected row on the server. For sensitive actions, present the action and affected count for confirmation and apply the existing approval rules to every record that requires them.
- Show progress while the action runs and prevent duplicate submissions. Report how many records succeeded, were skipped, or failed, as applicable. Identify affected rows and give a concise reason for skipped or failed records. Preserve the selection of unsuccessful rows when they remain visible so the user can review them.

### Column Filters

- Open lists with all authorized records by default. Apply row-attribute filters exclusively through the column headers, including document type and status. Keep required workflow inputs and report calculation scope controls available. Approved December 20, 2026.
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

### Table Row Actions

- Put a row's actions in the shared horizontal ellipsis menu in a compact actions column, including when only one action such as Edit or View is available. Display individual action labels inside the menu. Show the trigger only on rows with an available action.
- Use the compact 28 px shared ellipsis trigger on desktop and a minimum 44 × 44 px touch target on mobile or coarse-pointer devices. Give the trigger an accessible name. Anchor the menu to the button in RTL and reposition it at viewport edges. Use concise Persian labels and right-aligned icons. Keep the trigger and menu independent of data column widths and composition.
- Use the approved ivory surface, `border`, panel radius, `shadow-overlay`, and IRANYekanX text. Use teal icons on `primary-soft` and the semantic danger token for destructive actions. Follow shared motion and reduced-motion preferences.
- Open the menu by click, touch, or keyboard. Arrow keys move between items. Escape closes the menu and returns focus. Apply permissions, disabled states, destructive confirmation, and the chosen action surface within the row action workflow.

### Excel Imports and Data Synchronization

- Start every Excel and CSV import, including chart of accounts and Moadian workspace imports, through the shared «ورود اطلاعات از اکسل» control in the relevant table toolbar. It opens the shared import drawer. Keep file selection, specialized settings, preview, and confirmation in that workflow.
- Let users download the standard template or select their own workbook. Make the AI-proposed mapping for a custom workbook editable and subject to confirmation. Identify ready, invalid, and duplicate rows in the preview for review. When receiving documents through a specialized workflow, show extracted values next to the relevant portion of the image or PDF.
- Synchronize data automatically and show errors in context. Omit manual refresh, reload, and fetch retry controls. When a version conflict occurs, require review of the current version before confirmation. Label Moadian inquiries and processing reruns with their specific business actions.

## Metrics, Charts, Reports, and Dashboards

### Metrics and Financial Charts

- Group related headline metrics in a single borderless ivory surface with an adaptive grid of at least 224 px per column where space permits. Stack on narrow mobile screens. Place date controls on the canvas beside the title and group material filters together. Use neighboring ivory chart panels on wide screens and stack them when needed. Use restrained gridlines, thin series lines, and light fills. Use shared metric card and chart components and approved theme tokens across dashboards and reports.
- Show the metric name, value, unit, and period. Show percentage change when the comparison period is identified and comparable.
- Use line charts for trends and bar charts for comparisons across categories. Make exact values available by mouse, touch, and keyboard.
- Show unavailable values as gaps in time series and show actual zeros as zero. Use a dashed line and the label «پیش‌بینی» for forecast series.
- When a metric or chart supports drill-down, open the relevant report or table with its period and active filters preserved.

In the liquidity view, show cards for usable cash, the lowest projected balance, and the first projected shortfall. In the chart, identify the actual balance, projected series, and operating cash floor. Selecting a shortfall day opens the receipts and payments that affect that day.

### Report Builder and Dashboard Design

Provide the 32 selectable widget types below, including 30 visualization types, one reusable metric card type, and one reusable table type. Users can add multiple instances of a type. Each widget has its own data source, meaningful filters, entity scope, and display settings. Turning a report into a dashboard retains its widget configuration and layout.

#### Widget Catalog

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

#### Filters, Entity Scope, and Drill-Down

- Apply report-level filters such as period, branch, and display unit to compatible widgets. Indicate which report-level filters each widget uses. Derive widget-specific filters from the visualization type and data source.
- For each applicable entity dimension, let the user include all authorized records, include selected records, or break out selected records separately. For example, one sales widget can show three selected branches separately while another shows the total across all authorized branches. Offer only entity dimensions and choices that are relevant to the data source and authorized for the user.
- Let widget-specific filters narrow the report scope. Use the same effective scope and calculation basis for preview, display, drill-down, and export.
- Let users open the details behind a point or bar. Offer an explicit option to apply that selection as a filter to compatible widgets.

#### Section Layout and Direct Manipulation

- Build reports from sections that can sit side by side or span the full width. A section can contain one or more widgets. Users can reorder and resize both sections and widgets and move widgets between sections.
- Provide meaningful width fractions, including `1/5`, `1/4`, `1/3`, `1/2`, `2/3`, `3/4`, and full width. Offer automatic height and fractional heights relative to a defined height for the layout row. Give each chart enough space for its data and labels.
- Preview the drop location and resulting layout during drag and resize. Provide undo and keyboard equivalents for moving and resizing. Use shared motion feedback during these interactions.
- Provide desktop and mobile previews. Stack narrow sections in reading order on mobile and preserve the space each visualization needs to remain readable.

### Print and PDF

Use shared RTL print layouts for Persian invoices, journals, and reports. Identify the company, period, page number, and report version. Repeat table headers on subsequent pages and use landscape orientation for wide documents. Follow the PDF font, digit, page size, and margin rules in [repository instructions](AGENTS.md).

## Navigation and Assistant

### Navigation and Settings

- Keep the active company and period visible in a sticky ivory header with a subtle lower divider. Use a single 64 px row from 768 px and a two-row 104 px header below it, with mobile navigation opening from the right. Use an ivory right-side sidebar beneath the header, with borderless groups, 220 px expanded width from 768 px, 236 px from 1024 px, and a 64 px compact mode with accessible names and tooltips. Highlight the current route using a rounded primary tint and medium-weight primary text. Global search returns only authorized routes and records.
- Open global search from the header in a centered, scrollable ivory dialog up to 672 px wide. Group authorized results by type, show relevant company and record context, autofocus the input, support arrow keys and Enter, and restore the trigger focus on Escape.
- Approved December 22, 2026. Use shared tabs for sibling views and content sections throughout the product, including settings, dialogs and drawers. Extend the horizontal divider beneath every tab strip across the full available width of its containing section, including nested tab strips, at all viewport sizes. Keep the primary active indicator directly beneath the selected tab. Use RTL keyboard navigation, focus feedback, and responsive layout. Keep Select for form values and report calculation inputs. Preserve dedicated authorized routes for independent workflows and avoid duplicating unrelated navigation as page action buttons.
- Approved December 22, 2026. Across all modules and settings, omit dedicated return-to-list buttons and links from record and report detail pages, including the page header and detail sections. This applies to labels such as «فهرست اسناد», «فهرست فاکتورها», «فهرست گزارش‌ها» and «بازگشت به فهرست», and to equivalent links named after the parent register. Use the existing sidebar, settings navigation or normal browser navigation to return to the list. Keep contextual actions and links to specific related records and evidence.
- Show the authorized treasury workflows under «دریافت و پرداخت». Keep authorized routes searchable and directly addressable.
- Under «دریافت و پرداخت», open the authorized lists directly.
  - «مطالبات و بدهی‌های باز» opens the combined balance list. Show separate rial totals above the table for each authorized direction. Order by due date with unknown dates last. Filter «طلب» and «بدهی» in the «نوع مانده» column. Keep the report date, invoice links, row actions and direction-specific exports.
  - «اسناد دریافت و پرداخت» opens the combined document list. Filter «دریافت» and «پرداخت» in the «نوع سند» column. Place «ثبت سند» opposite the title and offer the authorized directions in the form. When only one direction is authorized, use its specific list and action labels.
  - Approved December 25, 2026 (D68). Use the «انتقال وجه» tab for internal transfers. Show «کارمزد بانکی (ریال)» next to the amount for rial bank receipts, payments and transfers from a bank account. Show the net deposit or withdrawal for settlements and link the independent fee document from transfer details. Include a bank fee column in each list.
  - «گردش حساب‌ها» opens the account activity view.
  - «چک‌ها» opens the check register directly.
  - «شمارش صندوق» shows the counted amount, book balance and difference. Place «ثبت شمارش صندوق» opposite the page title. Open the cash count form directly.
  - «نقدینگی» groups «وضعیت نقدینگی» and «پیش‌بینی نقدینگی».
  - «ارز و تسهیلات» groups «ارز و تسعیر» and «تسهیلات و ضمانت‌نامه‌ها».
- Use the gear menu as the settings entry point. It contains a header, instant search over authorized settings, category cards, results, and a footer. Use Didban Mali's `primary`, `primary-hover`, and `primary-soft` tokens and approved typography for the gear menu.
- Group the gear menu's accounting settings under «حسابداری» (chart of accounts, default accounts, fiscal periods, and currencies and rate sources). Use «اطلاعات پایه» for counterparties, items, warehouses, bank accounts, and cashboxes. Use «ابعاد تحلیلی» for projects, cost centers, and sales channels. Keep company profile, document numbering, document templates, branch tax units, and branches under «شرکت». Use the separate «کاربران» category for access profiles, user management, and access audit history (approved December 22, 2026). Keep personnel in payroll.
- Place source management in the «فایل‌ها و منابع» category of this menu: data sources, import templates, and evidence retention. Keep connection management in its own section of the gear menu. Show each record's source evidence with the record itself. There is no standalone document or processing-run list. Offer company settings, members, periods, cost, and model settings through the same permission-scoped catalog. Preserve dedicated routes and authorization checks.
- Restore columns, filters, and sort order in saved views. Restore the user's list position after returning from record details. Use shared keyboard shortcut patterns.

### Assistant

- Place the assistant at the lower left, 16 px from the edge on mobile and 24 px on desktop. Use a floating non-modal chat. Keep the conversation across pages in the same company and clear it on company change or session end. Enter sends, Shift+Enter inserts a new line, and Escape closes the chat and restores focus.
- Use actual, versioned messages and metrics through the API. Show the active company and material action details for confirmation when required. Report the outcome and provide the record reference or authorized link for operations performed through the assistant.

## Workflows and Verification

### Shared Financial Workflows

| Workflow                          | Approved design                                                                                                                                                                                                                                                                                                           |
| --------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Posting, approval, and correction | Show the exact version, amount, lines, and evidence together for review. Require another review when the version changes. Open posted journals read-only and make authorized reversal and replacement actions available from the record. Show the versions and links between the original and corrections in the history. |
| Permissions and audit             | Give each user a grid of entities and actions. Show the named assigned accesses contributing each effective permission. Select any number of accesses in a shared multi-select field. Use independent controls for posting, report approval, and viewing payroll. Show who made each change and when.                                                                      |
| Reconciliation                    | Present both sources side by side in one workspace. Update each side's total and the remaining difference as rows are selected. Support one-to-many and many-to-many matching in the same view. Show the likely cause, evidence, and proposed action for review.                                                          |
| Work queue and period close       | Show the amount, priority, owner, and due date of each case with a link to the relevant workflow. Show blockers, open discrepancies, and evidence alongside the closing checklist. Let users reopen the exact version of the final package.                                                                               |
| Report builder and dashboard      | Put the preview in the center. Configure sources, columns, filters, grouping, and formulas in a settings panel. Let users save the view and arrange report components on a dashboard. Identify whether the dashboard is fixed or live and which components share its filters.                                             |
| Report delivery and notifications | Show the report version, channel, recipient, and scheduled time before confirmation. Show each delivery's status in the report's history. Link notifications to the item that needs action and manage messaging connections in settings.                                                                                  |
| Assistant and AI analysis         | Show the result, evidence, assumptions, and proposed action. Link figures and claims to the underlying report or record. Let users turn a result into a report or carry out a permitted operation through its authorized workflow. Show the required review or confirmation and the resulting record reference. Switch conversation context when the company changes. |
| Setup and support                 | Guide users through company setup, the period, chart of accounts, data import, and opening balance checks. Provide a sample company for practice. Open support requests from the relevant task and show the information that will be attached before submission.                                                          |

Follow [Financial Rules and Approved Decisions](docs/financial-rules.md) for each workflow's access, approval, versioning, and financial effects.

### Specialized Pages and Workflows

| Area                             | Approved design                                                                                                                                                                                                                                                                                                                                              |
| -------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Accounting core                  | Give the chart of accounts a tree view and account details. Use a line-item editor for journal entries. Link ledger balances to account activity and journals. Provide dedicated views for fixed assets and budgets with traceable changes by version or period.                                                                                             |
| Purchasing, sales, and inventory | Show links between orders, receipts or deliveries, invoices, returns, and settlements in record details. Show ordered, delivered, and remaining quantities for each line. Let users trace inventory quantity and cost from the stock ledger to movements and source evidence.                                                                                |
| Treasury and liquidity           | Keep actual cash reporting and the 30-day forecast at separate destinations. Show the first shortfall and cash floor at the top of the forecast. Let users open each day's receipts, payments, and assumptions. Compare scenarios with the baseline using the date and amount of their impact.                                                               |
| Payroll                          | Give each payroll period a workspace for time and attendance, calculations, preview, error correction, approval, and payment. Give payslips, insurance lists, and payroll tax lists their own preview, status, and version. Show personal details according to permissions.                                                                                  |
| Tax and Moadian                  | Show internal invoice status separately from Moadian transmission or response status. Associate each validation error with the affected field or row. Show the transmission, inquiry, correction, and cancellation history in the invoice details.                                                                                                           |
| Manufacturing                    | Center the workspace on the production order. Track the bill of materials version, planned and consumed materials, partial output, quality control, scrap, and subcontractor costs in the same case. Trace the difference between actual and estimated cost to materials, time, and overhead. Make the lot traceable from raw materials to the sold product. |

### Reference Workflows for Design Review

Review the shared patterns in these representative workflows.

1. Enter and approve a multi-line journal, including line entry, validation, and draft saving.
2. Reconcile bank records by comparing two sources, selecting rows, reviewing evidence, and evaluating the proposed action. Review the bank transaction drawer as part of this workflow against this specification.
3. Investigate a cash shortfall from the metric and chart through the shortfall date, evidence, and related action.

When running these examples, record accessibility, keyboard, touch, narrow-width, and reduced-motion results. Apply the shared patterns to commercial and manufacturing workflows.

### UI Verification Coverage

- Review security and accessibility in every panel and overlay, including settings, dialogs, and drawers. Verify that each user sees only authorized data and actions. Verify keyboard operation, logical focus order and return, accessible names, readable contrast, and understandable error and status feedback.
- Use this specification as the visual baseline for the main summary, imports, processing cases, questions, evidence, reports, and specialized views.
- Review the UX of each changed page in the built-in Codex Browser at desktop and mobile widths. Follow the primary task from its normal entry point through completion. Check that the next action, labels, feedback, and recovery are clear. For CRUD flows, check that the chosen surface fits the task and preserves useful context. When a page has several tables, verify that the user can tell what each table is for and use them together.
- Exercise the relevant keyboard, focus, touch, RTL, and reduced-motion behavior. Verify loading, empty data, no filter matches, errors, and applicable limited, stale, or waiting-for-answer states in context. Keep drafts, posted records, estimates, actual zero, and unavailable values distinguishable wherever they appear.
- Record the viewports, states, and user tasks that were actually reviewed, plus any remaining UX issues.

## Design Decision History

| Date | Decision |
| --- | --- |
| October 25, 2026 | Approved the revised visual design, including type sizes and weights. |
| November 1, 2026 | Approved the gear menu, assistant placement, icon and interaction rules, and the 24 px page title, which replaced the earlier 26 px size. |
| November 13, 2026 | Documentation review reaffirmed the color, font, sizing, navigation, and design decisions. |
| November 22, 2026 | Standardized IRANYekanX as the only interface font family. Earlier design-system themes, tokens, maritime palette, and motion rules became historical. |
| November 23, 2026 | Required the red asterisk for required fields. |
| November 26, 2026 | Approved the shared table row action menu. |
| November 28, 2026 | Approved toolbar-based Excel imports and automatic data synchronization. |
| December 9, 2026 | Placed the primary add action in the page header and required a visible surface on every button. |
| December 12, 2026 | Approved the accent colors, page design decisions, shared component specification, financial forms, shared tables, metrics and charts, the report builder and widget catalog, the navigation update, print and PDF, shared and specialized workflows, and the reference workflows. Static drawer sections replaced the earlier proposal for expandable sections. |
| December 13, 2026 | Made this specification the sole design reference and retired the prototype and reference image. Moved source management into «فایل‌ها و منابع». Made the shared import drawer the fixed surface for table imports. Made the bank transaction drawer a review case within bank reconciliation. Reorganized this document by topic without changing approved rules. |
| December 19, 2026 | Updated the visual baseline and shared admin interaction patterns using the local KhoshHesab design specification and theme tokens at the user's request. Retained Didban Mali's IRANYekanX family and financial workflow requirements. The original Didban Mali color palette remains the approved visual baseline. Runtime implementation and browser verification remain separate. |
| December 20, 2026 | Approved the Modern Navy theme, with navy primary actions and headings, white surfaces, neutral gray canvas, restrained blue and teal chart accents, and 8 px corners throughout. |
| December 20, 2026 | Approved separate master-data and analytical-dimension categories in the gear menu, reducing accounting to chart of accounts, default accounts, fiscal periods, and currencies and rate sources. Existing workflow routes and permissions remain in effect. |
| December 21, 2026 | Standardized list page headings and primary add actions on the treasury layout, removing redundant titles above the primary table. |
| December 21, 2026 | Prohibited tabbed navigation and content throughout the product. Use dedicated authorized routes, existing navigation and shared select fields for view modes and calculation scopes. |
| December 21, 2026 | Approved eight permission-scoped sidebar entries for Receipts and Payments, with grouped register navigation and retained direct workflows. |
| December 22, 2026 | Superseded the tab prohibition. Use shared tabs for sibling views and remove unrelated workflow navigation buttons. |
| December 22, 2026 | Approved a full-width horizontal divider beneath every tab strip throughout the product, including nested tabs, with the primary active indicator beneath the selected tab. |
| December 22, 2026 | Retired organizational roles and approved named accesses with a shared multi-select control for user assignments. |
| December 22, 2026 | Reaffirmed that every table row uses the compact shared ellipsis menu for record actions, including a single Edit or View action. |
| December 22, 2026 | Removed redundant return-to-list buttons and links throughout record and report detail pages. Preserve the authorized list routes and contextual actions. |
| December 24, 2026 | Approved four sidebar entries for Receipts and Payments in place of the December 21 layout. Superseded for the settlement group by D65. |
| December 24, 2026 | D65 replaces the four settlement tabs with two direct lists for open balances and settlement documents. Keep the three other treasury entries. |
| December 24, 2026 | D66 separates Banking from Receipts and Payments. Replace the five cash operation views with a filterable list and use two tabs per remaining banking group. |
| December 26, 2026 | Approved the first warm light dashboard palette for the web theme. Use cream, ivory, dark green, teal, mint, and terracotta across the application, with a plain teal chart line. This decision covers theme colors and their semantic roles. |
| December 26, 2026 | Approved the first light dashboard's tactile motion across the web application. Use short, responsive transitions for controls, navigation, overlays, results, metrics, and charts, without halos or moving light. |
| December 26, 2026 | Extended the shared motion pattern across navigation and user interactions, including route changes, nested overlays, anchored menus, drawers, and focus restoration. |
| December 26, 2026 | Approved replacing the web icon library. Use Solar across the application with two-tone section icons and linear controls. |
| December 26, 2026 | Refined web component backgrounds to reduce gray tones. Use warm cream for summaries and mint for controls and table feedback. |
| December 26, 2026 | Use ivory for statistics and report metrics, with mint behind metric icons and a light mint hover state on cards. |
| December 26, 2026 | Extended ivory surfaces to web components and applied the primary teal to table column headers, including pinned columns. |
| December 26, 2026 | Unified motion across shared components. Fade newly inserted surfaces in over 180 ms, use the shared press timing for controls, and reveal changed selections and amounts in place. Keep static feedback for reduced motion. |
| December 26, 2026 | Refined editable fields across the web application. Use a white background and a green boundary, with primary teal feedback on interaction. |
| December 26, 2026 | Use a warm neutral backdrop at 16% opacity behind dialogs and drawers to soften the page while keeping its colors readable. |
| December 26, 2026 | Use a compact, chart-led default workspace when no assigned dashboard is available. Show cash, upcoming balances and work in a single summary row. Plot actual cash movements, check maturities and monthly performance from authorized data, with details on demand. |
| December 26, 2026 | Compact the default dashboard summary and use a smooth teal line with a fading fill, dashed grid, right value axis and a date and amount marker for daily trends. |
| December 26, 2026 | Apply the shared daily trend style to line charts across dashboards, reports and previews. Use distinct series colors, show the selected series with its date and exact amount, and keep gaps and isolated points visible. Use horizontal arrows for dates and vertical arrows for series. |
| December 26, 2026 | Apply the warm light chart style across the visualization catalog. Use the same teal palette, mint value labels, compact Persian legends, dashed grids and right-side axes where applicable. Round exposed bar ends and preserve the geometry of stacks, intervals and comparisons. |
