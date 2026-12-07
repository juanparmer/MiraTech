from collections import defaultdict
from functools import lru_cache

from odoo import _, api, Command, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import SQL, date_utils

PROFIT_TYPES = {
    "income",
    "income_other",
    "expense",
    "expense_depreciation",
    "expense_direct_cost",
    "expense_other",
}
TRADE_TYPES = {"asset_receivable", "liability_payable"}
TRANSIT = "cash_in_transit"
DIFFERENCES = "consolidation_difference"
SPECIAL_ACCOUNTS = {
    TRANSIT: ("asset_current", "989901", "Cash in transit"),
    DIFFERENCES: ("asset_current", "989902", "Consolidation differences"),
}
ELIMINATION_TYPES = (
    "asset_receivable",
    "asset_cash",
    "asset_current",
    "asset_non_current",
    "asset_prepayments",
    "asset_fixed",
    "liability_payable",
    "liability_current",
    "liability_non_current",
    "liability_credit_card",
    "equity",
    "equity_unaffected",
    "income",
    "income_other",
    "expense",
    "expense_depreciation",
    "expense_direct_cost",
    "expense_other",
    "equity_retained",
)


class ConsolidationGroup(models.Model):
    _name = "account.consolidation.group"
    _description = "Financial Consolidation Group"

    name = fields.Char(required=True)
    member_company_ids = fields.Many2many(
        "res.company", string="Operating companies", required=True
    )
    elimination_company_id = fields.Many2one(
        "res.company",
        string="USD elimination company",
        required=True,
        ondelete="restrict",
    )
    journal_id = fields.Many2one(
        "account.journal", string="Elimination journal", copy=False, readonly=True
    )

    _unique_elimination_company = models.Constraint(
        "UNIQUE(elimination_company_id)",
        "An elimination company can only be used by one consolidation group.",
    )

    @api.constrains("member_company_ids", "elimination_company_id")
    def _check_companies(self):
        """Require two operating companies and a separate USD elimination company."""
        for group in self:
            if len(group.member_company_ids) < 2:
                raise ValidationError(_("Select at least two operating companies."))
            if group.elimination_company_id in group.member_company_ids:
                raise ValidationError(
                    _(
                        "The elimination company must be separate from the operating companies."
                    )
                )
            if group.elimination_company_id.currency_id != self.env.ref("base.USD"):
                raise ValidationError(_("The elimination company must use USD."))

    def write(self, vals):
        """Keep the original company scope once elimination entries exist."""
        if {"member_company_ids", "elimination_company_id"} & vals.keys():
            if self.env["account.move"].search_count(
                [("consolidation_group_id", "in", self.ids)], limit=1
            ):
                raise UserError(
                    _(
                        "The company scope is fixed after the first elimination is posted."
                    )
                )
        return super().write(vals)

    def _with_group_companies(self):
        """Set the company scope for the close after checking the user's access."""
        self.ensure_one()
        companies = self.member_company_ids | self.elimination_company_id
        if not companies <= self.env.user.company_ids and not self.env.su:
            raise AccessError(
                _("You need access to all the companies in this consolidation group.")
            )
        return self.with_context(allowed_company_ids=companies.ids)

    def _source_lines(self, end):
        """Return posted operating-company journal items through the cutoff date."""
        return self.env["account.move.line"].search(
            [
                ("company_id", "in", self.member_company_ids.ids),
                ("parent_state", "=", "posted"),
                ("date", "<=", end),
                ("account_id", "!=", False),
                ("account_id.account_type", "!=", "off_balance"),
                ("display_type", "not in", ["line_section", "line_note"]),
            ]
        )

    def _usd_converter(self):
        """Return a converter that caches dated source-company exchange rates."""
        usd = self.env.ref("base.USD")

        @lru_cache(maxsize=None)
        def rate(company, day):
            currency = company.currency_id
            if currency == usd:
                return 1.0
            for record in (currency, usd):
                if (
                    not self.env["res.currency.rate"]
                    .sudo()
                    .search_count(
                        [
                            ("currency_id", "=", record.id),
                            ("name", "<=", day),
                            ("company_id", "in", [False, company.root_id.id]),
                        ],
                        limit=1,
                    )
                ):
                    raise UserError(
                        _("Set a %s exchange rate on or before %s for %s.")
                        % (
                            record.name,
                            day,
                            company.display_name,
                        )
                    )
            return currency._get_conversion_rate(currency, usd, company, day)

        def convert(line):
            return usd.round(line.balance * rate(line.company_id, line.date))

        return convert

    def _adjustment_amounts(self, source, convert):
        """Calculate monthly eliminations by account type and track their sources."""
        by_month = defaultdict(lambda: defaultdict(float))
        sources = defaultdict(lambda: self.env["account.move"])
        missing = []
        counterparties = self.member_company_ids.mapped(
            "partner_id.commercial_partner_id"
        )
        for move, lines in source.grouped("move_id").items():
            partner = move.partner_id.commercial_partner_id
            internal_document = (
                move.is_invoice()
                and partner in counterparties
                and partner != move.company_id.partner_id.commercial_partner_id
            )
            if not move.consolidation_kind and not internal_document:
                continue
            if (
                not move.consolidation_kind
                or not (move.consolidation_reference or "").strip()
            ):
                missing.append(move.display_name)
                continue
            if (
                partner not in counterparties
                or partner == move.company_id.partner_id.commercial_partner_id
            ):
                raise UserError(
                    _("Select another operating company as the partner on %s.")
                    % move.display_name
                )
            kind = move.consolidation_kind
            if (kind == "document") != bool(move.is_invoice()):
                raise UserError(
                    _("The intercompany treatment does not match the entry type on %s.")
                    % move.display_name
                )
            if kind == "document" and any(lines.mapped("tax_line_id")):
                raise UserError(
                    _("Tagged invoices with tax are outside the supported scope: %s.")
                    % move.display_name
                )
            month = date_utils.end_of(move.date, "month")
            sources[month] |= move
            adjustment = defaultdict(float)
            for line in lines:
                account_type = line.account_id.account_type
                if (
                    kind == "document"
                    and account_type not in PROFIT_TYPES | TRADE_TYPES
                ):
                    raise UserError(
                        _("Unsupported account type on intercompany document %s.")
                        % move.display_name
                    )
                if kind != "document":
                    if account_type == "asset_cash":
                        account_type = TRANSIT
                    elif kind == "payment" and account_type not in TRADE_TYPES:
                        raise UserError(
                            _(
                                "Use cash and a receivable or payable on tagged payment %s."
                            )
                            % move.display_name
                        )
                    elif kind == "loan" and not account_type.startswith(
                        ("asset_", "liability_")
                    ):
                        raise UserError(
                            _("Use cash, a loan asset or a loan liability on %s.")
                            % move.display_name
                        )
                adjustment[account_type] -= convert(line)
            adjustment[DIFFERENCES] -= sum(adjustment.values())
            for account_type, amount in adjustment.items():
                by_month[month][account_type] += amount
        if missing:
            raise UserError(
                _("Set the intercompany treatment and reference on: %s")
                % ", ".join(sorted(set(missing)))
            )
        return by_month, sources

    def _elimination_entries(self, end):
        """Return the group's elimination entries through the cutoff date."""
        return self.env["account.move"].search(
            [
                ("company_id", "=", self.elimination_company_id.id),
                ("consolidation_group_id", "=", self.id),
                ("date", "<=", end),
            ],
            order="date desc, id desc",
        )

    def _elimination_account(self, bucket):
        """Find or create the elimination-company account for a reporting category."""
        company = self.elimination_company_id
        label = dict(
            self.env["account.account"]
            ._fields["account_type"]
            ._description_selection(self.env)
        )
        if bucket in SPECIAL_ACCOUNTS:
            account_type, code, name = SPECIAL_ACCOUNTS[bucket]
        else:
            account_type = bucket
            code = str(989910 + ELIMINATION_TYPES.index(bucket))
            name = _("Elimination: %s") % label[bucket]
        accounts = (
            self.env["account.account"]
            .with_company(company)
            .with_context(skip_auto_account_journal_creation=True)
        )
        account = accounts.search(
            [("code", "=", code), ("company_ids", "in", company.ids)], limit=1
        )
        if account:
            if account.account_type != account_type or account.company_ids != company:
                raise UserError(
                    _("Account %s is reserved for consolidation in %s.")
                    % (code, company.name)
                )
            return account
        return accounts.create(
            {
                "name": name,
                "code": code,
                "account_type": account_type,
                "company_ids": [Command.set(company.ids)],
                "reconcile": account_type in TRADE_TYPES,
            }
        )

    def _entry_bucket(self, line):
        """Map an elimination journal item to its report category."""
        return next(
            (
                bucket
                for bucket, config in SPECIAL_ACCOUNTS.items()
                if line.account_id.code == config[1]
            ),
            line.account_id.account_type,
        )

    def _post_eliminations(self, end):
        """Post the difference between required and existing monthly eliminations."""
        self = self._with_group_companies()
        self._check_companies()
        self.env.cr.execute(
            SQL(
                "SELECT id FROM %s WHERE id = %s FOR UPDATE",
                SQL.identifier(self._table),
                self.id,
            )
        )
        self.invalidate_recordset(
            ["journal_id", "member_company_ids", "elimination_company_id"]
        )
        desired, sources = self._adjustment_amounts(
            self._source_lines(end), self._usd_converter()
        )
        company = self.elimination_company_id
        technical = self.with_company(company)
        moves = technical._elimination_entries(end)
        existing = defaultdict(lambda: defaultdict(float))
        for move in moves:
            if move.state != "posted":
                raise UserError(
                    _("Post or restore elimination entry %s before running the close.")
                    % move.display_name
                )
            for line in move.line_ids:
                existing[move.date][technical._entry_bucket(line)] += line.balance
        for day in sorted(desired.keys() | existing.keys()):
            target = desired[day]
            previous = existing[day]
            difference = {
                bucket: company.currency_id.round(target[bucket] - previous[bucket])
                for bucket in sorted(target.keys() | previous.keys())
            }
            difference[DIFFERENCES] = company.currency_id.round(
                difference.get(DIFFERENCES, 0) - sum(difference.values())
            )
            lines = []
            for bucket, amount in difference.items():
                if company.currency_id.is_zero(amount):
                    continue
                account = technical._elimination_account(bucket)
                vals = {
                    "account_id": account.id,
                    "name": account.name,
                    "debit": max(amount, 0),
                    "credit": max(-amount, 0),
                }
                if bucket in TRADE_TYPES:
                    vals.update(partner_id=company.partner_id.id, date_maturity=day)
                lines.append(Command.create(vals))
            if not lines:
                continue
            if not technical.journal_id:
                technical.journal_id = (
                    self.env["account.journal"]
                    .with_company(company)
                    .create(
                        {
                            "name": "Group eliminations",
                            "code": "GCEL",
                            "type": "general",
                            "company_id": company.id,
                        }
                    )
                )
            move = (
                self.env["account.move"]
                .with_company(company)
                .create(
                    {
                        "move_type": "entry",
                        "company_id": company.id,
                        "journal_id": technical.journal_id.id,
                        "date": day,
                        "ref": _("Group eliminations – %s") % day.strftime("%Y-%m"),
                        "consolidation_group_id": self.id,
                        "consolidation_source_move_ids": [
                            Command.set(sources[day].ids)
                        ],
                        "line_ids": lines,
                    }
                )
            )
            move.action_post()
            if move.state != "posted" or move.date != day:
                raise UserError(
                    _(
                        "Odoo could not post the elimination on %s. Check the accounting lock dates."
                    )
                    % day
                )
            moves |= move
        return moves.sorted(key=lambda move: (move.date, move.id), reverse=True)

    def _statement(self, start, end):
        """Compute monthly profit and loss and cumulative balance sheet figures."""
        self = self._with_group_companies()
        local = {company.id: defaultdict(float) for company in self.member_company_ids}
        consolidated = defaultdict(float)
        convert = self._usd_converter()

        def add(totals, bucket, amount, date):
            if bucket in PROFIT_TYPES:
                totals["retained_earnings"] += amount
                if date >= start:
                    totals[bucket] += amount
            else:
                totals[bucket] += amount

        usd = self.env.ref("base.USD")
        for move, lines in self._source_lines(end).grouped("move_id").items():
            converted_balance = 0
            for line in lines:
                bucket = line.account_id.account_type
                add(local[line.company_id.id], bucket, line.balance, line.date)
                amount = convert(line)
                add(consolidated, bucket, amount, line.date)
                converted_balance += amount
            add(consolidated, DIFFERENCES, -usd.round(converted_balance), move.date)

        technical = self.with_company(self.elimination_company_id)
        for move in technical._elimination_entries(end).filtered(
            lambda entry: entry.state == "posted"
        ):
            for line in move.line_ids:
                add(
                    consolidated, technical._entry_bucket(line), line.balance, line.date
                )
        return local, consolidated
