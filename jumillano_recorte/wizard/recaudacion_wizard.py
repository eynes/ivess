from odoo import fields, models
from odoo.exceptions import UserError


class JumillanoRecaudacionWizard(models.TransientModel):
    """5.2 - Separa la recaudación entre A y B (pagos en borrador)."""

    _name = "jumillano.recaudacion.wizard"
    _description = "Separación de la recaudación"

    delivery_number_id = fields.Many2one(
        "delivery.route.number", string="Reparto", required=True
    )
    date = fields.Date(required=True, default=fields.Date.context_today)
    company_a_id = fields.Many2one(
        "res.company",
        string="Compañía A",
        required=True,
        default=lambda self: self.env.company._jumillano_main_company(),
    )
    company_b_id = fields.Many2one(
        "res.company",
        string="Compañía B",
        required=True,
        default=lambda self: (
            self.env.company._jumillano_main_company().jumillano_company_b_id
        ),
    )
    digital_total = fields.Float(string="Recaudación digital")
    efectivo_total = fields.Float(string="Recaudación en efectivo")
    journal_digital_a_id = fields.Many2one("account.journal", string="Diario digital A")
    journal_cash_a_id = fields.Many2one("account.journal", string="Diario efectivo A")
    journal_cash_b_id = fields.Many2one("account.journal", string="Diario efectivo B")
    result_message = fields.Text(readonly=True)

    def _saldo_a(self):
        partner = self.delivery_number_id._get_recorte_partner()
        domain = [
            ("company_id", "=", self.company_a_id.id),
            ("account_id.account_type", "=", "asset_receivable"),
            ("parent_state", "=", "posted"),
            ("reconciled", "=", False),
        ]
        if partner:
            domain.append(("partner_id", "=", partner.id))
        return sum(
            self.env["account.move.line"]
            .sudo()
            .search(domain)
            .mapped("amount_residual")
        )

    def compute_split(self):
        """{'digital_a','efectivo_a','efectivo_b'} sin crear nada."""
        self.ensure_one()
        pct = self.env["jumillano.recorte.efectivo.ratio"].get_ratio(
            self.delivery_number_id, self.date
        )
        if pct is None:
            raise UserError(
                self.env._("Falta el % de efectivo a A vigente para el reparto.")
            )
        saldo = max(self._saldo_a() - self.digital_total, 0.0)
        efectivo_a = min(self.efectivo_total * pct / 100, saldo)
        return {
            "digital_a": self.digital_total,
            "efectivo_a": efectivo_a,
            "efectivo_b": self.efectivo_total - efectivo_a,
        }

    def action_generate(self):
        self.ensure_one()
        partner = self.delivery_number_id._get_recorte_partner()
        if not partner:
            raise UserError(
                self.env._("El reparto no tiene partner del recorte ni conductor.")
            )
        split = self.compute_split()
        plan = [
            ("digital_a", self.journal_digital_a_id, self.company_a_id),
            ("efectivo_a", self.journal_cash_a_id, self.company_a_id),
            ("efectivo_b", self.journal_cash_b_id, self.company_b_id),
        ]
        payments = self.env["account.payment"]
        for key, journal, company in plan:
            if split[key] <= 0:
                continue
            if not journal:
                raise UserError(self.env._("Falta el diario para %s.", key))
            payments |= (
                self.env["account.payment"]
                .with_company(company)
                .create(
                    {
                        "payment_type": "inbound",
                        "partner_type": "customer",
                        "partner_id": partner.id,
                        "amount": split[key],
                        "journal_id": journal.id,
                        "company_id": company.id,
                        "date": self.date,
                        "memo": self.env._(
                            "Recaudación %(r)s %(d)s",
                            r=self.delivery_number_id.display_name,
                            d=self.date,
                        ),
                    }
                )
            )
        self.result_message = self.env._(
            "Pagos en borrador: %s",
            ", ".join(f"{p.journal_id.name}: {p.amount:.2f}" for p in payments) or "-",
        )
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
        }
