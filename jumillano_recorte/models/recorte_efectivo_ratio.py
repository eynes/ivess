from odoo import api, fields, models
from odoo.exceptions import ValidationError


class JumillanoRecorteEfectivoRatio(models.Model):
    """5.1 - % de efectivo que va a A por reparto/día (vigencia como en 2.1)."""

    _name = "jumillano.recorte.efectivo.ratio"
    _inherit = ["jumillano.vigencia.mixin"]
    _description = "% de efectivo a A por reparto"
    _order = "delivery_number_id, date_from desc"
    _vigencia_keys = ["delivery_number_id"]

    company_id = fields.Many2one(
        "res.company",
        string="Compañía A",
        index=True,
        default=lambda self: self.env.company._jumillano_main_company(),
        help="Compañía principal (A) desde la que se configura el recorte.",
    )
    delivery_number_id = fields.Many2one(
        "delivery.route.number",
        string="Reparto",
        required=True,
        index=True,
        ondelete="cascade",
    )
    percentage = fields.Float(
        string="% de efectivo a A",
        required=True,
        help="Porcentaje del efectivo recaudado que se imputa a la compañía A (0-100), "
        "hasta el saldo a cobrar de A.",
    )

    @api.depends("delivery_number_id", "percentage")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = self.env._(
                "Reparto %(r)s · %(pct)s %% de efectivo a A",
                r=rec.delivery_number_id.display_name or "-",
                pct=rec.percentage,
            )

    @api.constrains("percentage")
    def _check_percentage(self):
        for rec in self:
            if not 0 <= rec.percentage <= 100:
                raise ValidationError(
                    self.env._("El porcentaje debe estar entre 0 y 100.")
                )

    @api.model
    def get_ratio(self, delivery_number, date=None):
        date = date or fields.Date.context_today(self)
        rec = self.search(
            [
                ("delivery_number_id", "=", delivery_number.id),
                ("date_from", "<=", date),
                "|",
                ("date_to", "=", False),
                ("date_to", ">=", date),
            ],
            limit=1,
        )
        return rec.percentage if rec else None
