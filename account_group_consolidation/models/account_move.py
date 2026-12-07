from odoo import fields, models


class AccountMove(models.Model):
    _inherit = "account.move"

    consolidation_kind = fields.Selection(
        [
            ("document", "Invoice or credit note"),
            ("loan", "Loan"),
            ("payment", "Payment in transit"),
        ],
        string="Intercompany treatment",
        copy=False,
        tracking=True,
    )
    consolidation_reference = fields.Char(
        string="Intercompany reference",
        copy=False,
        tracking=True,
        help="Use the same reference on both companies' documents for this operation.",
    )
    consolidation_group_id = fields.Many2one(
        "account.consolidation.group",
        string="Elimination group",
        copy=False,
        readonly=True,
        index=True,
        ondelete="restrict",
        groups="account.group_account_manager",
    )
    consolidation_source_move_ids = fields.Many2many(
        "account.move",
        "account_consolidation_source_move_rel",
        "elimination_move_id",
        "source_move_id",
        string="Source entries",
        copy=False,
        readonly=True,
        groups="account.group_account_manager",
    )

    def _inter_company_prepare_invoice_data(self, invoice_type):
        """Propagate the consolidation treatment and reference to a mirror document."""
        values = super()._inter_company_prepare_invoice_data(invoice_type)
        if self.consolidation_kind == "document":
            values.update(
                consolidation_kind=self.consolidation_kind,
                consolidation_reference=self.consolidation_reference,
            )
        return values
