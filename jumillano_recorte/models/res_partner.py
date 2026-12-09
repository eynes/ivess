from odoo import api, fields, models
from odoo.exceptions import AccessError

FISCAL_GROUP = "jumillano_recorte.group_recorte_fiscal_status"


class ResPartner(models.Model):
    """1.2 - El booleano "Requiere Factura" define si la venta va a A (factura) o a B
    (comprobante interno). Solo un grupo puede cambiarlo."""

    _inherit = "res.partner"

    can_edit_requiere_comprobante = fields.Boolean(
        compute="_compute_can_edit_requiere_comprobante"
    )

    def _compute_can_edit_requiere_comprobante(self):
        allowed = self.env.su or self.env.user.has_group(FISCAL_GROUP)
        for partner in self:
            partner.can_edit_requiere_comprobante = allowed

    def _check_fiscal_status_access(self):
        if not (self.env.su or self.env.user.has_group(FISCAL_GROUP)):
            raise AccessError(
                self.env._(
                    "Solo el grupo «Recorte: estatus fiscal del cliente» puede cambiar "
                    "«Requiere Factura»."
                )
            )

    @api.model_create_multi
    def create(self, vals_list):
        if any(vals.get("requiere_comprobante") for vals in vals_list):
            self._check_fiscal_status_access()
        return super().create(vals_list)

    def write(self, vals):
        if "requiere_comprobante" in vals and any(
            p.requiere_comprobante != bool(vals["requiere_comprobante"]) for p in self
        ):
            self._check_fiscal_status_access()
        return super().write(vals)
