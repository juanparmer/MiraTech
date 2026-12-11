from odoo import fields, models


class AccountMove(models.Model):
    _inherit = "account.move"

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
