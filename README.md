# Group Financial Consolidation

Odoo 20 addon for monthly group financial statements in USD. Delta Group is fictional. This checkout also declares the Odoo Enterprise reporting and payroll accounting modules in its manifest.

## Install and load the demo

Put this repository and its Odoo dependencies on the addons path. Replace `DB` with the target database and use the database settings from your installation. Enable demonstration data during installation to load the Delta records automatically.

```sh
odoo -d DB -i account_group_consolidation --without-demo=False --stop-after-init
```

On an existing installation, load any missing Delta demo fixture sets with one command:

```sh
printf '%s\n' 'from odoo.addons.account_group_consolidation.demo_data import load_demo; load_demo(env); env.cr.commit()' | odoo shell -d DB --no-http
```

Use the Odoo CLI command to see the available options or load the same demo data. Replace ADDONS_PATH with your comma-separated Odoo addon paths, including the directory containing this addon.

```bash
odoo --addons-path=ADDONS_PATH consolidation_demo --help
odoo --addons-path=ADDONS_PATH consolidation_demo -c odoo.conf -d DB
```

The loader uses the same XML files as installation and can be rerun. The fixtures grant the database administrator access to the four Delta companies.

After copying the addon into a running Docker container, upgrade it with the Odoo CLI and restart the web container. The CLI and web server run in separate processes, so the web process needs a restart to see newly added addon files.

| Demo company | Fiscal country | Currency | Odoo chart template |
|---|---|---|---|
| Delta US Inc. | United States | USD | `us` from `l10n_us_account` |
| Delta Ukraine LLC | Ukraine | UAH | `ua_psbo` from `l10n_ua` |
| Delta Poland sp. z o.o. | Poland | PLN | `pl` from `l10n_pl` |
| Delta Group Eliminations | United States (technical company) | USD | `generic_coa` |

Odoo loads the official charts first. The invoices, credit notes and journal entries are XML records that reference the accounts and journals created by those charts.

The March payroll demo creates one employee, a salary structure and a payslip per operating company. Odoo calculates and validates the payslips and posts the linked salary entries in USD, UAH and PLN. The demo also posts three local PLN sales to Polish customers in Warsaw, Krakow and Wroclaw.

## May intercompany sales examples

| US external customer | US sales invoice | Subcontractor | Intercompany invoice and US vendor bill |
|---|---:|---|---:|
| Riverbend Systems | 30,000 USD | Delta Ukraine, engineering | 18,000 USD |
| Maple Harbor Labs | 24,000 USD | Delta Poland, product design | 14,000 USD |

The demo enables **Generate Bills and Refunds** on all three operating companies and selects their purchase journals. When Ukraine or Poland posts a customer invoice addressed to Delta US, Odoo creates a draft vendor bill in Delta US and links it to the source invoice. The demo then posts those two drafts to complete the examples. The group report for May shows **54,000 USD** of external revenue and eliminates **32,000 USD** of internal revenue and expense.

Run the numerical tests against an installed module with:

```sh
odoo -d DB -u account_group_consolidation --test-tags /account_group_consolidation --stop-after-init
```

## Verify the results in five steps

1. Sign in as an Accounting Administrator with access to the four Delta companies. In **Accounting → Group Consolidation → Monthly Consolidation**, select **Delta Group (demo)** and a date in March 2026.
2. Click **Close and show statements**. The March USD group column should show revenue of **117,000**, expenses of **26,000** and net income of **91,000**. The three operating-company columns use USD, UAH and PLN.
3. Check the March group balance sheet. Total assets and total liabilities and equity are both **641,000 USD**. Cash in transit is **7,000 USD**. The intercompany loan is eliminated.
4. Click **Open elimination entries**. Open the March journal entry and check that debit equals credit. Its **Consolidation** tab links to the source records, including the Ukrainian invoice of **50,000 USD** dated March 31.
5. Run April 2026. Cash in transit is zero and group net income is **96,000 USD**. The US individual expenses include the Ukrainian bill of **50,000 USD** booked on April 2. Rerunning the same month with the same inputs produces the same results and journal entries.

## Standard Odoo features used

The addon uses standard companies, currencies and exchange rates, journals, posted invoices, credit notes and entries. It adds a group configuration and a monthly wizard. The wizard identifies intercompany movements from their counterparty and accounting data, then posts elimination entries to a dedicated USD company. See the [developer guide](DEVELOPER_GUIDE.md) for the assignment, code map, and design decisions.
