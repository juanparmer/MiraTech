# Group Financial Consolidation

This Odoo 20 Enterprise addon closes the group's books for the month in USD. The wizard shows the group profit and loss statement and balance sheet alongside each company's figures in its accounting currency. The addon posts group adjustments as journal entries that auditors can open in Odoo.

## Installation and demo data

Add the directory containing `account_group_consolidation` to `addons_path`. The addon uses Accounting, Accounting Reports, Payroll Accounting, and Intercompany invoicing rules. Before loading the demo, install `l10n_us_account` to make the `us` chart of accounts available for Delta US.

```bash
odoo -d DB -i l10n_us_account --without-demo=False --stop-after-init
odoo -d DB -i account_group_consolidation --without-demo=False --stop-after-init
```

On an existing installation, use the same XML loader to add any missing demo records.

```bash
printf '%s\n' 'from odoo.addons.account_group_consolidation.demo_data import load_demo; load_demo(env); env.cr.commit()' | odoo shell -d DB --no-http
```

Use the Odoo CLI command to see the available options or load the same demo data. Replace ADDONS_PATH with your comma-separated Odoo addon paths, including the directory containing this addon.

```bash
odoo --addons-path=ADDONS_PATH consolidation_demo --help
odoo --addons-path=ADDONS_PATH consolidation_demo -c odoo.conf -d DB
```

The demo creates Delta US (USD), Delta Ukraine (UAH), and Delta Poland (PLN) with their local charts of accounts. It also creates **Delta Group Eliminations**, a dedicated USD elimination company with its own journal. The data includes invoices, a partial credit note, a loan, a payment in transit, payroll, and external sales. In May, Odoo's standard Intercompany rules create two vendor bills in Delta US and link each bill to its source customer invoice.

## Run a monthly close

1. Sign in as an Accounting Administrator and select the group companies, including the elimination company.
2. In **Accounting → Group Consolidation → Groups**, configure at least two operating companies and a USD elimination company. The demo already includes **Delta Group (demo)**.
3. Use the other company's contact as the partner on intercompany documents. Verify the posting dates and post the vendor bill when it is ready. The wizard identifies the invoices and credit notes automatically.
4. Open **Accounting → Group Consolidation → Monthly Consolidation**. Select the group and any date in the reporting month, then click **Close and show statements**. The wizard displays the results.
5. Click **Open elimination entries** to view group adjustments through the selected month. Open an elimination entry and use **Source entries** above the journal items to review its supporting documents.

## How elimination entries work

The close reads the operating companies' posted journal items through month end. It converts their balances to USD using the source company's Odoo exchange rates or global rates applicable on the accounting date. The demo uses 1 USD = 40 UAH = 4 PLN. If a rate on or before the accounting date is missing, the wizard identifies the currency and company that need a rate.

| Transaction | Group treatment |
|---|---|
| Intercompany invoice or credit note | Reverses the document's revenue, expenses, and trade receivables or payables. Each side affects the month in which its company posted the document. |
| Intercompany loan | Eliminates the loan asset and liability. |
| Intercompany payment recorded in different months | Offsets trade balances and records the difference in bank timing as cash in transit until the other company posts its side of the payment. |

The addon groups adjustments by month and account type and posts the difference in the elimination company's **Group eliminations** journal (`GCEL`), dated at month end. Running the close again with the same data reuses the existing entries. If source amounts change, the next close posts only the difference and preserves the audit trail. The affected period must be open for posting in Odoo.

The wizard identifies invoices and credit notes by document type and the other operating company's commercial partner. It recognizes a payment from an entry that pairs a cash account with receivables or payables, and a loan from an entry that pairs cash with current or non-current asset or liability accounts. Each such entry needs a single intercompany counterparty, taken from the entry or its journal items. Intercompany invoices with posted tax lines are outside the supported scope.

The profit and loss statement shows revenue and expenses for the month. The balance sheet shows cumulative balances through month end. Each company column uses that company's books, and the group column includes the elimination entries. Odoo's standard financial report is available through its own action.

## Verification

Run the addon test suite against a test database where the addon is installed.

```bash
odoo -d DB -u account_group_consolidation --test-tags /account_group_consolidation --stop-after-init
```

If the web server is running in the local container, use a separate port for the test process.

```bash
docker exec odoo20-web-1 /entrypoint.sh odoo -d mira -u account_group_consolidation --skip-auto-install --test-tags /account_group_consolidation --http-interface=127.0.0.1 --http-port=8097 --stop-after-init
```

| Demo close | Group revenue | Group expenses | Group net income | Cash in transit |
|---|---:|---:|---:|---:|
| March 2026 | 117,000 USD | 26,000 USD | 91,000 USD | 7,000 USD |
| April 2026 | 112,000 USD | 16,000 USD | 96,000 USD | 0 USD |
| May 2026 | 54,000 USD | 0 USD | 54,000 USD | 0 USD |

The March group balance sheet balances at **641,000 USD** after eliminating the **200,000 USD** intercompany loan. In May, the two external sales total **54,000 USD**, and the close eliminates **32,000 USD** in intercompany revenue and **32,000 USD** in intercompany expenses. The tests also verify that rerunning the close with unchanged data reuses the existing entries, that changes to source documents generate an adjustment for the difference, and that Odoo creates the mirror vendor bill in draft.

See the [developer guide](../DEVELOPER_GUIDE.md) for the assignment, code map, and design decisions.
