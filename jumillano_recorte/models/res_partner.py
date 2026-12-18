from odoo import api, fields, models
from odoo.exceptions import AccessError
from odoo.fields import Domain
from odoo.orm.models import to_record_ids
from odoo.tools.misc import unquote

FISCAL_GROUP = "jumillano_recorte.group_recorte_fiscal_status"


class ResPartner(models.Model):
    """1.2 - El booleano "Requiere Factura" define si la venta va a A (factura) o a B
    (comprobante interno). Solo un grupo puede cambiarlo."""

    _inherit = "res.partner"

    can_edit_requiere_comprobante = fields.Boolean(
        compute="_compute_can_edit_requiere_comprobante"
    )
    company_group_id = fields.Many2one(
        "res.company.group",
        string="Agrupador de empresas",
        index=True,
        help="Las empresas de este grupo (ej. El Jumillano A y B) comparten al "
        "cliente: puede tener ventas, facturas y pagos en cualquiera de ellas aunque "
        "su compañía sea solo una. Si no tiene compañía, solo lo ven las empresas "
        "del grupo.",
    )

    @api.model
    def _check_company_domain(self, companies):
        """Un cliente con agrupador es válido en toda empresa de su grupo.

        Es el punto único de ``check_company`` hacia ``res.partner`` (OV, facturas,
        asientos, pagos, remitos y sus selectores): sin esto un cliente con
        ``company_id`` = A no se podría usar en B.
        """
        domain = super()._check_company_domain(companies)
        if not companies:
            return domain
        ids = companies if isinstance(companies, unquote) else to_record_ids(companies)
        return Domain("company_group_id.company_ids", "in", ids) | Domain(domain)

    @api.model
    def _synced_commercial_fields(self):
        return super()._synced_commercial_fields() + ["company_group_id"]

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
