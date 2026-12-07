from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.tools import date_utils, format_amount

from ..models.consolidation_group import (
    DIFFERENCES,
    ELIMINATION_TYPES,
    PROFIT_TYPES,
    TRANSIT,
)


class ConsolidationWizard(models.TransientModel):
    _name = "account.consolidation.wizard"
    _description = "Monthly Financial Consolidation"

    group_id = fields.Many2one(
        "account.consolidation.group", required=True, ondelete="cascade"
    )
    month = fields.Date(
        required=True,
        default=fields.Date.context_today,
        help="Pick any date in the reporting month.",
    )
    report_html = fields.Html(string="Financial statements", readonly=True)

    @api.onchange("group_id", "month")
    def _clear_report(self):
        """Clear figures calculated for a different group or month."""
        self.report_html = False

    def action_close(self):
        """Post the required adjustments and reopen the wizard with the monthly statements."""
        self.ensure_one()
        start = date_utils.start_of(self.month, "month")
        end = date_utils.end_of(self.month, "month")
        self.group_id._post_eliminations(end)
        local, consolidated = self.group_id._statement(start, end)
        self.report_html = self._format_report(local, consolidated)
        action = self.env["ir.actions.actions"]._for_xml_id(
            "account_group_consolidation.consolidation_wizard_action"
        )
        action.update(
            name=_("Monthly consolidation – %s") % start.strftime("%Y-%m"),
            res_id=self.id,
        )
        return action

    def action_eliminations(self):
        """Open the group's elimination entries through the selected month end."""
        self.ensure_one()
        group = self.group_id._with_group_companies()
        return {
            "type": "ir.actions.act_window",
            "name": _("Consolidation eliminations"),
            "res_model": "account.move",
            "view_mode": "list,form",
            "domain": [
                ("consolidation_group_id", "=", group.id),
                ("date", "<=", date_utils.end_of(self.month, "month")),
            ],
            "context": {
                "allowed_company_ids": group.env.companies.ids,
                "create": False,
            },
        }

    def _format_report(self, local, consolidated):
        """Render the local and consolidated statement columns for the wizard."""
        labels = dict(
            self.env["account.account"]
            ._fields["account_type"]
            ._description_selection(self.env)
        )
        labels.update(
            {
                TRANSIT: _("Cash in transit"),
                DIFFERENCES: _("Consolidation rounding differences"),
                "retained_earnings": _("Cumulative earnings"),
            }
        )
        columns = [
            (company.name, company.currency_id, local[company.id])
            for company in self.group_id.member_company_ids
        ] + [(_("Group"), self.env.ref("base.USD"), consolidated)]
        pnl = [bucket for bucket in ELIMINATION_TYPES if bucket in PROFIT_TYPES]
        assets = [
            bucket for bucket in ELIMINATION_TYPES if bucket.startswith("asset_")
        ] + [TRANSIT, DIFFERENCES]
        liabilities_and_equity = [
            bucket
            for bucket in ELIMINATION_TYPES
            if bucket.startswith(("liability_", "equity"))
        ] + ["retained_earnings"]

        def line_group(buckets, sign):
            return [
                (
                    labels[bucket],
                    [sign * totals.get(bucket, 0) for _, _, totals in columns],
                )
                for bucket in buckets
                if any(
                    not currency.is_zero(totals.get(bucket, 0))
                    for _, currency, totals in columns
                )
            ]

        def total(buckets, sign):
            return [
                sign * sum(totals.get(bucket, 0) for bucket in buckets)
                for _, _, totals in columns
            ]

        def table(title, rows):
            headers = Markup("").join(
                Markup("<th class='text-end'>%s (%s)</th>") % (name, currency.name)
                for name, currency, _totals in columns
            )
            body = Markup("").join(
                Markup("<tr><th>%s</th>%s</tr>")
                % (
                    label,
                    Markup("").join(
                        Markup("<td class='text-end'>%s</td>")
                        % format_amount(self.env, amount, column[1])
                        for amount, column in zip(amounts, columns)
                    ),
                )
                for label, amounts in rows
            )
            return Markup(
                "<h3>%s</h3><table class='table table-sm'><thead><tr><th scope='col'>%s</th>%s</tr></thead><tbody>%s</tbody></table>"
            ) % (
                title,
                _("Account category"),
                headers,
                body,
            )

        return table(
            _("Profit and loss for the month"),
            [
                *line_group(
                    [bucket for bucket in pnl if bucket.startswith("income")], -1
                ),
                *line_group(
                    [bucket for bucket in pnl if bucket.startswith("expense")], 1
                ),
                (_("Net result"), total(pnl, -1)),
            ],
        ) + table(
            _("Balance sheet at month end"),
            [
                *line_group(assets, 1),
                (_("Total assets"), total(assets, 1)),
                *line_group(liabilities_and_equity, -1),
                (_("Total liabilities and equity"), total(liabilities_and_equity, -1)),
            ],
        )
