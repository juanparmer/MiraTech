# Developer guide for Group Financial Consolidation

## What the assignment asks for

Delta Group operates three companies with separate books and local charts of accounts. Delta US reports in USD, Delta Ukraine in UAH, and Delta Poland in PLN. Finance needs a monthly profit and loss statement and balance sheet for the group in USD, alongside the results for each operating company in its own currency. The group figures must exclude internal invoices, credit notes, and balances. The exercise also asks for journal entries an auditor can open and numerical tests that verify the results.

The `account_group_consolidation` addon implements that close in Odoo 20 Enterprise. It uses standard Odoo journal items, exchange rates, fiscal localizations, and Intercompany invoicing. It adds the consolidation group, links from eliminations to source entries, a monthly wizard, and the logic that calculates and posts eliminations.

## Where to start in the code

| File | Responsibility |
|---|---|
| [Group model and calculation](account_group_consolidation/models/consolidation_group.py) | Defines the company scope, translates balances, calculates monthly adjustments, posts journal entries, and computes statement totals. |
| [Account move extension](account_group_consolidation/models/account_move.py) | Links elimination entries to their group and source moves for audit. |
| [Monthly wizard](account_group_consolidation/wizard/consolidation_wizard.py) and [views](account_group_consolidation/views/consolidation_views.xml) | Runs the close from **Accounting → Group Consolidation → Monthly Consolidation**, renders the statements, and opens the elimination entries. |
| [Access rules](account_group_consolidation/security/ir.access.csv) | Limits the group and wizard to accounting administrators, applies company scoping, and restricts wizard records to their owners. |
| [Demo loader](account_group_consolidation/demo_data.py), [demo XML](account_group_consolidation/demo/), and [tests](account_group_consolidation/tests/test_consolidation.py) | Load reproducible source transactions and check the accounting results against expected amounts. |

## How the close works

1. The wizard resolves the selected calendar month and checks the user's access to all companies in the group. The calculator reads posted journal items from the operating companies through month end.
2. The calculator keeps each company's local figures and translates its balances to USD using Odoo exchange rates available on or before each item's accounting date. It groups amounts by Odoo account type so accounts from different local charts can contribute to the same report line.
3. The addon uses the commercial partner and document type to identify internal invoices and credit notes. It classifies general entries using a single commercial partner and the combination of cash, trade, or financing accounts on their journal items. It reverses each eligible posting in its own accounting month, eliminates the internal loan principal, and accounts for bank timing differences as cash in transit.
4. The close locks the group record, compares the required adjustments with what is already posted, and posts only the difference to the **Group eliminations** journal (`GCEL`) in the dedicated **Delta Group Eliminations** company. Each new entry links to its source moves. Rerunning the close with unchanged data reuses existing entries.
5. The wizard shows the period's revenue and expenses and the balance sheet through month end. The group column includes posted eliminations. The individual columns use the operating-company ledgers, which also feed Odoo's standard financial reports.

## Design and scope

A dedicated elimination company gives auditors dated journal entries to open and keeps group adjustments in a separate ledger. Posting in an operating company would make its individual reports depend on journal filters. Calculating adjustments only in the report would leave the auditor without a journal entry. Odoo's invoice-mirroring rule handles the source document workflow and leaves month-end elimination to this addon.

The exercise uses USD as its reporting currency, historical rates by accounting date, untaxed intercompany services, and loan principal. Period-end FX revaluation and cumulative translation adjustments are outside this implementation. Adjustments require an open accounting period in the elimination company.

## Verify a change

Use the [module README](account_group_consolidation/README.md#installation-and-demo-data) to configure Odoo 20 and load the demo. Install `l10n_us_account` first on a fresh demo database. The README's Odoo shell loader uses the manifest's XML files and can be rerun to load missing fixture sets.

| Case | Expected result in the Delta demo |
|---|---|
| March and April cutoff | Ukraine posts a 50,000 USD invoice on March 31 and Delta US posts the bill on April 2. March consolidated net income is 91,000 USD. |
| Payment timing | A 7,000 USD transfer remains in cash in transit at the end of March and clears in April. |
| May mirrored invoices | The close eliminates 32,000 USD of internal revenue and 32,000 USD of internal expense, leaving 54,000 USD of external revenue. |
| Rerun and correction | An unchanged rerun creates no new entries. A change to a source posting creates an adjustment for the difference. |

Run the numerical tests against a test database with the addon installed.

```bash
odoo -d DB -u account_group_consolidation --test-tags /account_group_consolidation --stop-after-init
```
