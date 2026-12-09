from odoo import api, fields, models
from odoo.exceptions import ValidationError


class JumillanoRecorteRatio(models.Model):
    _name = "jumillano.recorte.ratio"
    _inherit = ["jumillano.vigencia.mixin"]
    _description = "Ratio de recorte por reparto, partner y producto"
    _order = "delivery_number_id, partner_id, product_id, date_from desc"
    _vigencia_keys = ["delivery_number_id", "partner_id", "product_id"]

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
    partner_id = fields.Many2one(
        "res.partner",
        string="Partner",
        required=True,
        index=True,
        ondelete="cascade",
        help="Cliente del reparto al que se le aplica este ratio.",
    )
    product_id = fields.Many2one(
        "product.product",
        string="Producto",
        required=True,
        index=True,
        ondelete="cascade",
    )
    percentage = fields.Float(
        string="% que queda en B (R)",
        required=True,
        help="R%: porcentaje recortado que queda en B (0-100). A recibe (100 - R)%.",
    )

    @api.depends("delivery_number_id", "partner_id", "product_id", "percentage")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = self.env._(
                "Reparto %(r)s · %(c)s · %(p)s · %(pct)s %%",
                r=rec.delivery_number_id.display_name or "-",
                c=rec.partner_id.display_name or "-",
                p=rec.product_id.display_name or "-",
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
    def get_ratio(self, delivery_number, partner, product, date=None):
        """Porcentaje R% vigente en ``date`` para el partner o None si no hay ratio
        cargado.
        """
        date = date or fields.Date.context_today(self)
        rec = self.search(
            [
                ("delivery_number_id", "=", delivery_number.id),
                ("partner_id", "=", partner.id),
                ("product_id", "=", product.id),
                ("date_from", "<=", date),
                "|",
                ("date_to", "=", False),
                ("date_to", ">=", date),
            ],
            limit=1,
        )
        return rec.percentage if rec else None
