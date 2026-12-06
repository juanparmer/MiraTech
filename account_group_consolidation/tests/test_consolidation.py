from datetime import date

from odoo.tests import TransactionCase, tagged

from ..demo_data import load_demo
from ..models.consolidation_group import TRANSIT


@tagged("post_install", "-at_install")
class TestConsolidation(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.group = load_demo(cls.env)._with_group_companies()
        cls.us, cls.ua, cls.pl = cls.env["res.company"].browse(
            [
                cls.group.member_company_ids.filtered(
                    lambda company: company.currency_id.name == symbol
                ).id
                for symbol in ("USD", "UAH", "PLN")
            ]
        )

    def test_localization_charts_and_native_records(self):
        for suffix, template, country, currency, account_key, invoice_key in [
            (
                "us",
                "us",
                "US",
                "USD",
                "account_account_us_income",
                "invoice_us_external_03",
            ),
            ("ua", "ua_psbo", "UA", "UAH", "ua_psbp_703", "invoice_ua_us_03"),
            ("pl", "pl", "PL", "PLN", "chart70000400", "invoice_pl_us_03"),
        ]:
            with self.subTest(country=country):
                company = self.env.ref(
                    f"account_group_consolidation.company_delta_{suffix}"
                )
                self.assertEqual(company.country_id.code, country)
                self.assertEqual(company.account_fiscal_country_id.code, country)
                self.assertEqual(company.currency_id.name, currency)
                self.assertEqual(company.chart_template, template)
                invoice = self.env.ref(f"account_group_consolidation.{invoice_key}")
                self.assertEqual(invoice.state, "posted")
                self.assertEqual(invoice.company_id, company)
                self.assertEqual(
                    invoice.invoice_line_ids.account_id,
                    self.env.ref(f"account.{company.id}_{account_key}"),
                )
        self.assertEqual(
            self.group.elimination_company_id.chart_template, "generic_coa"
        )

    @staticmethod
    def _expenses(totals):
        return sum(
            amount for bucket, amount in totals.items() if bucket.startswith("expense")
        )

    def test_march_statements_and_audit_entry(self):
        start, end = date(2026, 3, 1), date(2026, 3, 31)
        admin_group = self.group.with_user(self.env.ref("base.user_admin"))
        wizard = admin_group.env["account.consolidation.wizard"].create(
            {
                "group_id": self.group.id,
                "month": start,
            }
        )
        menu = self.env.ref("account_group_consolidation.consolidation_wizard_menu")
        self.assertEqual(menu.action.target, "new")
        self.assertEqual(
            menu.action.view_id,
            self.env.ref("account_group_consolidation.consolidation_wizard_view"),
        )
        action = wizard.action_close()
        self.assertEqual(action["id"], menu.action.id)
        self.assertEqual(action["target"], "new")
        self.assertEqual(action["res_id"], wizard.id)
        self.assertIn("Profit and loss for the month", wizard.report_html)
        self.assertIn("Balance sheet at month end", wizard.report_html)
        self.assertEqual(wizard.action_eliminations()["res_model"], "account.move")
        local, group = self.group._statement(start, end)

        self.assertEqual(local[self.us.id]["expense"], 33_000)
        self.assertEqual(local[self.ua.id]["income"], -2_080_000)
        self.assertEqual(local[self.pl.id]["income"], -132_000)
        self.assertEqual(group["income"], -117_000)
        self.assertEqual(self._expenses(group), 26_000)
        self.assertEqual(-group["income"] - self._expenses(group), 91_000)
        self.assertEqual(group["asset_receivable"], 341_000)
        self.assertEqual(group["liability_payable"], -50_000)
        self.assertEqual(group["asset_non_current"], 0)
        self.assertEqual(group["liability_non_current"], 0)
        self.assertEqual(group["asset_cash"], 293_000)
        self.assertEqual(group[TRANSIT], 7_000)
        self.assertEqual(group["retained_earnings"], -283_000)
        assets = (
            sum(value for bucket, value in group.items() if bucket.startswith("asset_"))
            + group[TRANSIT]
        )
        liabilities_and_equity = (
            sum(
                value
                for bucket, value in group.items()
                if bucket.startswith(("liability_", "equity"))
            )
            + group["retained_earnings"]
        )
        self.assertEqual(assets, 641_000)
        self.assertEqual(liabilities_and_equity, -641_000)

        march_move = self.group._elimination_entries(end).filtered(
            lambda move: move.date == end
        )
        self.assertEqual(len(march_move), 1)
        self.assertEqual(march_move.state, "posted")
        self.assertEqual(march_move.company_id, self.group.elimination_company_id)
        self.assertEqual(sum(march_move.line_ids.mapped("balance")), 0)
        march_ukraine = march_move.consolidation_source_move_ids.filtered(
            lambda move: move.consolidation_reference == "UA-US-03"
        )
        self.assertEqual(march_ukraine.company_id, self.ua)
        self.assertEqual(march_ukraine.amount_total, 50_000)
        self.assertEqual(march_ukraine.date, end)
        ids = self.group._elimination_entries(end).ids
        wizard.action_close()
        self.assertEqual(self.group._elimination_entries(end).ids, ids)

    def test_credit_note_eliminates_net_amount(self):
        end = date(2026, 2, 28)
        self.group._post_eliminations(end)
        technical = self.group.with_company(self.group.elimination_company_id)
        entries = technical._elimination_entries(end).filtered(
            lambda move: move.date == end
        )
        income = entries.line_ids.filtered(
            lambda line: line.account_id.account_type == "income"
        )
        cost = entries.line_ids.filtered(
            lambda line: line.account_id.account_type.startswith("expense")
        )
        self.assertEqual(sum(income.mapped("balance")), 42_000)
        self.assertEqual(sum(cost.mapped("balance")), -42_000)
        credit_notes = entries.consolidation_source_move_ids.filtered(
            lambda move: move.consolidation_reference == "PL-US-02-CREDIT"
        )
        self.assertEqual(len(credit_notes), 2)
        self.assertEqual(set(credit_notes.mapped("amount_total")), {4000})
        self.assertEqual(len(credit_notes.reversed_entry_id), 2)

    def test_april_releases_transit_and_eliminates_late_bill(self):
        start, end = date(2026, 4, 1), date(2026, 4, 30)
        self.group._post_eliminations(end)
        local, group = self.group._statement(start, end)
        self.assertEqual(local[self.us.id]["expense"], 60_000)
        self.assertEqual(self._expenses(group), 16_000)
        self.assertEqual(group["income"], -112_000)
        self.assertEqual(group["asset_cash"], 300_000)
        self.assertEqual(group[TRANSIT], 0)
        bills = self.group._source_lines(end).move_id.filtered(
            lambda move: move.consolidation_reference == "UA-US-03"
            and move.company_id == self.us
        )
        self.assertEqual(bills.invoice_date, date(2026, 3, 31))
        self.assertEqual(bills.date, date(2026, 4, 2))
        self.assertEqual(bills.amount_total, 50_000)

    def test_changed_source_posts_a_delta(self):
        start, end = date(2026, 3, 1), date(2026, 3, 31)
        self.group._post_eliminations(end)
        ua_invoice = self.group._source_lines(end).move_id.filtered(
            lambda move: move.consolidation_reference == "UA-US-03"
        )
        previous = self.group._elimination_entries(end)
        ua_invoice.button_draft()
        after = self.group._post_eliminations(end)
        delta = after - previous
        self.assertEqual(len(delta), 1)
        self.assertEqual(delta.state, "posted")
        income = delta.line_ids.filtered(
            lambda line: line.account_id.account_type == "income"
        )
        self.assertEqual(sum(income.mapped("balance")), -50_000)
        _local, group = self.group._statement(start, end)
        self.assertEqual(group["income"], -117_000)
        self.assertEqual(self.group._post_eliminations(end).ids, after.ids)

    def test_payroll_posts_to_local_salary_accounts(self):
        for suffix, company, wage, expense_key, payable_key in [
            (
                "us",
                self.us,
                5_000,
                "account_account_us_salaries",
                "account_account_us_salary_payable",
            ),
            ("ua", self.ua, 80_000, "ua_psbp_811", "ua_psbp_661"),
            ("pl", self.pl, 12_000, "chart40040100", "chart23000100"),
        ]:
            with self.subTest(company=company.name):
                slip = self.env.ref(
                    f"account_group_consolidation.payslip_delta_{suffix}_march"
                )
                move = slip.move_id
                self.assertEqual(slip.state, "validated")
                self.assertEqual(slip.employee_id.company_id, company)
                self.assertEqual(slip.net_wage, wage)
                self.assertEqual(move.state, "posted")
                self.assertEqual(move.date, date(2026, 3, 31))
                self.assertEqual(move.company_id, company)
                self.assertEqual(move.currency_id, company.currency_id)
                self.assertFalse(move.consolidation_kind)
                expense = self.env.ref(f"account.{company.id}_{expense_key}")
                payable = self.env.ref(f"account.{company.id}_{payable_key}")
                self.assertEqual(
                    move.line_ids.filtered(
                        lambda line: line.account_id == expense
                    ).balance,
                    wage,
                )
                self.assertEqual(
                    move.line_ids.filtered(
                        lambda line: line.account_id == payable
                    ).balance,
                    -wage,
                )

    def test_polish_customers_are_external_and_invoiced_in_pln(self):
        invoices = self.env["account.move"]
        for city, amount in [("warsaw", 4_000), ("krakow", 6_000), ("wroclaw", 10_000)]:
            invoice = self.env.ref(
                f"account_group_consolidation.invoice_pl_{city}_march"
            )
            self.assertEqual(invoice.company_id, self.pl)
            self.assertEqual(invoice.partner_id.country_id.code, "PL")
            self.assertEqual(invoice.currency_id.name, "PLN")
            self.assertEqual(invoice.state, "posted")
            self.assertEqual(invoice.amount_total, amount)
            self.assertFalse(invoice.consolidation_kind)
            invoices |= invoice
        self.assertEqual(len(invoices.partner_id), 3)
        self.assertEqual(sum(invoices.mapped("amount_total")), 20_000)

    def test_intercompany_sale_examples(self):
        context = self.group.env
        companies = self.group.member_company_ids
        self.assertTrue(all(companies.mapped("intercompany_generate_bills_refund")))
        self.assertEqual(
            set(companies.mapped("intercompany_document_state")), {"draft"}
        )
        for suffix, seller, service, sale_amount, cost in [
            ("ua", self.ua, "engineering", 30_000, 18_000),
            ("pl", self.pl, "design", 24_000, 14_000),
        ]:
            with self.subTest(seller=seller.name):
                sale = context.ref(
                    f"account_group_consolidation.invoice_us_client_{service}_may"
                )
                source = context.ref(
                    f"account_group_consolidation.invoice_{suffix}_us_{service}_may"
                )
                self.assertEqual(sale.company_id, self.us)
                self.assertEqual(sale.partner_id.country_id.code, "US")
                self.assertEqual(sale.state, "posted")
                self.assertEqual(sale.amount_total, sale_amount)
                self.assertEqual(sale.invoice_origin, source.invoice_origin)
                self.assertFalse(
                    context["account.move"].search_count(
                        [("auto_invoice_id", "=", sale.id)]
                    )
                )
                mirror = context["account.move"].search(
                    [("auto_invoice_id", "=", source.id)]
                )
                self.assertEqual(source.company_id, seller)
                self.assertEqual(source.partner_id, self.us.partner_id)
                self.assertEqual(source.amount_total, cost)
                self.assertEqual(mirror.company_id, self.us)
                self.assertEqual(mirror.partner_id, seller.partner_id)
                self.assertEqual(mirror.move_type, "in_invoice")
                self.assertEqual(mirror.state, "posted")
                self.assertEqual(
                    mirror.journal_id, self.us.intercompany_purchase_journal_id
                )
                self.assertEqual(mirror.currency_id.name, "USD")
                self.assertEqual(mirror.amount_total, cost)
                self.assertEqual(mirror.consolidation_kind, "document")
                self.assertEqual(
                    mirror.consolidation_reference, source.consolidation_reference
                )

        start, end = date(2026, 5, 1), date(2026, 5, 31)
        self.group._post_eliminations(end)
        local, totals = self.group._statement(start, end)
        self.assertEqual(self._expenses(local[self.us.id]), 32_000)
        self.assertEqual(totals["income"], -54_000)
        self.assertEqual(self._expenses(totals), 0)

    def test_intercompany_posts_only_the_source_initially(self):
        original = self.group.env.ref(
            "account_group_consolidation.invoice_ua_us_engineering_may"
        )
        day = date(2026, 5, 26)
        source = original.with_company(self.ua).copy(
            {
                "date": day,
                "invoice_date": day,
                "consolidation_kind": "document",
                "consolidation_reference": "DRAFT-MIRROR-TEST",
            }
        )
        mirrors = self.group.env["account.move"]
        domain = [("auto_invoice_id", "=", source.id)]
        self.assertFalse(mirrors.search_count(domain))
        source.action_post()
        mirror = mirrors.search(domain)
        self.assertEqual(len(mirror), 1)
        self.assertEqual(mirror.state, "draft")
        self.assertEqual(mirror.company_id, self.us)
        self.assertEqual(mirror.consolidation_reference, "DRAFT-MIRROR-TEST")
