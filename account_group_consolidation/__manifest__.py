{
    "name": "Group Financial Consolidation",
    "version": "20.0.1.4.0",
    "category": "Accounting/Accounting",
    "summary": "Monthly USD consolidation with auditable intercompany eliminations",
    "author": "Juan P",
    "license": "LGPL-3",
    "depends": [
        "l10n_ua", "l10n_us", "l10n_pl",
        "accountant", "account_reports", "hr_payroll_account", "account_inter_company_rules",
    ],
    "data": [
        "security/ir.access.csv",
        "views/consolidation_views.xml",
        "views/account_move_views.xml",
    ],
    "demo": [
        "demo/delta_companies.xml",
        "demo/delta_moves.xml",
        "demo/delta_payroll.xml",
        "demo/delta_pl_sales.xml",
        "demo/delta_intercompany_sales.xml",
    ],
    "installable": True,
}
