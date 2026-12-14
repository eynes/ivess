from collections import defaultdict

from odoo import models
from odoo.tools import split_every

DEFAULT_CHUNK_SIZE = 5000

MOVE_FIELDS = ("name", "journal_id", "entry_number")
MOVE_LINE_FIELDS = (
    "move_id",
    "date",
    "journal_id",
    "account_id",
    "partner_id",
    "name",
    "debit",
    "credit",
    "balance",
    "company_currency_id",
    "amount_currency",
    "currency_id",
    "tax_line_id",
)


class JournalLedgerReport(models.AbstractModel):
    _inherit = "report.account_financial_report.journal_ledger"

    def _ivess_chunk_size(self):
        value = self.env["ir.config_parameter"].sudo().get_param(
            "ivess_journal_ledger_light.chunk_size", DEFAULT_CHUNK_SIZE
        )
        try:
            return max(int(value), 100)
        except (TypeError, ValueError):
            return DEFAULT_CHUNK_SIZE

    def _get_moves(self, wizard, journal_ids):
        Move = self.env["account.move"]
        move_ids = Move.search(
            self._get_moves_domain(wizard, journal_ids),
            order=self._get_moves_order(wizard, journal_ids),
        ).ids
        fields_to_fetch = [f for f in MOVE_FIELDS if f in Move._fields]
        moves_list = []
        move_data = {}
        for chunk in split_every(self._ivess_chunk_size(), move_ids):
            moves = Move.browse(chunk)
            moves.fetch(fields_to_fetch)
            for move in moves:
                move_data[move.id] = self._get_moves_data(move)
                moves_list.append(move_data[move.id])
            self.env.invalidate_all()
        return move_ids, moves_list, move_data

    def _get_move_lines(self, move_ids, wizard, journal_ids):
        Line = self.env["account.move.line"]
        domain = self._get_move_lines_domain(move_ids, wizard, journal_ids)
        line_ids = Line.search(
            domain, order=self._get_move_lines_order(move_ids, wizard, journal_ids)
        ).ids
        exigible_ids = set(
            Line.search(domain + Line._get_tax_exigible_domain()).ids
        )
        fields_to_fetch = [f for f in MOVE_LINE_FIELDS if f in Line._fields]
        taxes_data = {}
        Move_Lines = defaultdict(list)
        auto_sequence = len(move_ids)
        account_ids = set()
        partner_ids = set()
        currency_ids = set()
        tax_line_ids = set()
        for chunk in split_every(self._ivess_chunk_size(), line_ids):
            lines = Line.browse(chunk)
            lines.fetch(fields_to_fetch)
            self.env.cr.execute(
                self._get_query_taxes(), self._get_query_taxes_params(lines)
            )
            for ml_id, tax_id, description, name in self.env.cr.fetchall():
                taxes_data.setdefault(ml_id, {})[tax_id] = {
                    "name": name,
                    "description": description,
                }
            for ml in lines:
                move_id = ml.move_id.id
                if move_id not in Move_Lines:
                    auto_sequence -= 1
                Move_Lines[move_id].append(
                    self._get_move_lines_data(
                        ml,
                        wizard,
                        taxes_data.get(ml.id, {}),
                        auto_sequence,
                        ml.id in exigible_ids,
                    )
                )
                account_ids.add(ml.account_id.id)
                partner_ids.add(ml.partner_id.id)
                currency_ids.add(ml.currency_id.id)
                tax_line_ids.add(ml.tax_line_id.id)
            self.env.invalidate_all()
        env = self.env

        def _rs(model, ids):
            return env[model].browse(sorted(ids - {False}))

        return (
            line_ids,
            Move_Lines,
            self._get_account_data(_rs("account.account", account_ids)),
            self._get_partner_data(_rs("res.partner", partner_ids)),
            self._get_currency_data(_rs("res.currency", currency_ids)),
            self._get_tax_line_data(_rs("account.tax", tax_line_ids)),
            taxes_data,
        )

    def _get_journal_tax_lines(self, wizard, moves_data):
        """Igual al original pero con una sola búsqueda de impuestos."""
        all_tax_ids = set()
        for move_data in moves_data:
            for ml_data in move_data["report_move_lines"]:
                if ml_data["tax_line_id"]:
                    all_tax_ids.add(ml_data["tax_line_id"])
                all_tax_ids.update(ml_data["tax_ids"] or [])
        taxes = (
            self.env["account.tax"]
            .with_context(active_test=False)
            .search_fetch([("id", "in", list(all_tax_ids))], ["name", "description"])
        )
        position = {tax.id: pos for pos, tax in enumerate(taxes)}
        tax_info = {tax.id: (tax.name, tax.description) for tax in taxes}
        field_keys = (
            "base_debit",
            "base_credit",
            "base_balance",
            "tax_debit",
            "tax_credit",
            "tax_balance",
        )
        journals_taxes_data = {}
        for move_data in moves_data:
            for ml_data in move_data["report_move_lines"]:
                tax_ids = set(ml_data["tax_ids"] or [])
                if ml_data["tax_line_id"]:
                    tax_ids.add(ml_data["tax_line_id"])
                per_journal = journals_taxes_data.setdefault(ml_data["journal_id"], {})
                for tax_id in sorted(
                    (t for t in tax_ids if t in position), key=position.get
                ):
                    if tax_id not in per_journal:
                        name, code = tax_info[tax_id]
                        per_journal[tax_id] = dict.fromkeys(field_keys, 0.0)
                        per_journal[tax_id].update(tax_name=name, tax_code=code)
                    for key in field_keys:
                        per_journal[tax_id][key] += ml_data[key]
        return {
            journal_id: list(per_journal.values())
            for journal_id, per_journal in journals_taxes_data.items()
        }
