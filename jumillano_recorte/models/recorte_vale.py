from odoo import fields, models
from odoo.exceptions import UserError


class JumillanoRecorteVale(models.Model):
    """5.4 - Vale (deuda) contra la cuenta corriente del partner del reparto por
    diferencia
    de conciliación.
    """

    _name = "jumillano.recorte.vale"
    _description = "Vale por diferencia de conciliación"
    _inherit = ["mail.thread"]
    _order = "id desc"

    name = fields.Char(compute="_compute_name", store=True)
    closure_id = fields.Many2one(
        "jumillano.delivery.route.closure",
        string="Cierre",
        required=True,
        ondelete="restrict",
    )
    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company
    )
    partner_id = fields.Many2one("res.partner", string="Deudor", required=True)
    amount = fields.Float(
        string="Monto",
        required=True,
        help="Positivo: lo rendido es menor a lo esperado (el partner debe).",
    )
    state = fields.Selection(
        [("draft", "Borrador"), ("posted", "Contabilizado")],
        string="Estado",
        default="draft",
        tracking=True,
    )
    move_id = fields.Many2one(
        "account.move", string="Asiento", readonly=True, copy=False
    )

    def _compute_name(self):
        for vale in self:
            vale.name = self.env._("Vale %s", vale.closure_id.display_name or "")

    def action_post(self):
        for vale in self.filtered(lambda v: v.state == "draft"):
            company = vale.company_id
            journal, account = (
                company._jumillano_main_company().sudo().jumillano_vale_journal_id,
                company._jumillano_main_company().sudo().jumillano_vale_account_id,
            )
            if not journal or not account:
                raise UserError(
                    self.env._(
                        "Configurar diario y cuenta de vales en la compañía %s "
                        "(Compañías > Recorte).",
                        company.name,
                    )
                )
            receivable = vale.partner_id.with_company(
                company
            ).property_account_receivable_id
            debit, credit = (
                (vale.amount, 0.0) if vale.amount > 0 else (0.0, -vale.amount)
            )
            move = (
                self.env["account.move"]
                .with_company(company)
                .create(
                    {
                        "move_type": "entry",
                        "journal_id": journal.id,
                        "company_id": company.id,
                        "date": vale.closure_id.date,
                        "ref": vale.name,
                        "line_ids": [
                            (
                                0,
                                0,
                                {
                                    "account_id": receivable.id,
                                    "partner_id": vale.partner_id.id,
                                    "debit": debit,
                                    "credit": credit,
                                    "name": vale.name,
                                },
                            ),
                            (
                                0,
                                0,
                                {
                                    "account_id": account.id,
                                    "partner_id": vale.partner_id.id,
                                    "debit": credit,
                                    "credit": debit,
                                    "name": vale.name,
                                },
                            ),
                        ],
                    }
                )
            )
            move.action_post()
            vale.write({"move_id": move.id, "state": "posted"})
