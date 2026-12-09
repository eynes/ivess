from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

INTERCOMPANY_FLAGS = (
    "intercompany_generate_sales_orders",
    "intercompany_generate_purchase_orders",
    "intercompany_sync_delivery_receipt",
    "intercompany_generate_bills_refund",
)


class ResCompany(models.Model):
    _inherit = "res.company"

    jumillano_company_b_id = fields.Many2one(
        "res.company",
        string="Compañía B del recorte",
        domain="[('id', '!=', id)]",
        help="Compañía donde se cargan las ventas del reparto. Se configura una sola "
        "vez, "
        "desde la compañía A (la principal); el resto del módulo la toma de acá.",
    )
    jumillano_ratio_ids = fields.One2many(
        "jumillano.recorte.ratio", "company_id", string="Ratios de recorte"
    )
    jumillano_efectivo_ratio_ids = fields.One2many(
        "jumillano.recorte.efectivo.ratio", "company_id", string="% de efectivo a A"
    )
    jumillano_vale_journal_id = fields.Many2one(
        "account.journal",
        string="Diario de vales",
        domain="[('type', '=', 'general'), ('company_id', '=', id)]",
        help="5.4: diario del asiento de deuda por diferencia de conciliación.",
    )
    jumillano_vale_account_id = fields.Many2one(
        "account.account",
        string="Cuenta contrapartida de vales",
        help="5.4: cuenta de contrapartida del vale (ingreso/diferencia de caja).",
    )
    jumillano_regularizadora = fields.Boolean(
        string="OC regularizadora automática",
        help="4.3: al registrar una factura de proveedor sin OC, genera una OC "
        "confirmada 'del día'.",
    )

    @api.constrains("jumillano_company_b_id")
    def _check_jumillano_company_b(self):
        for company in self:
            if company.jumillano_company_b_id == company:
                raise ValidationError(
                    self.env._("La compañía B del recorte debe ser distinta de A.")
                )

    def _jumillano_main_company(self):
        """Compañía A (principal) que guarda la configuración del recorte.

        Si ``self`` es la B de otra compañía devuelve esa A; si no, la misma compañía.
        """
        self.ensure_one()
        if self.jumillano_company_b_id:
            return self
        main = self.sudo().search([("jumillano_company_b_id", "=", self.id)], limit=1)
        return main or self

    def _jumillano_intercompany_issues(self):
        """7.1/R1: devuelve {compañía: [flags activos]} para las compañías con
        sincronización inter-company.
        """
        issues = {}
        for company in self.sudo():
            active = [
                company._fields[f].string
                for f in INTERCOMPANY_FLAGS
                if f in company._fields and company[f]
            ]
            if active:
                issues[company] = active
        return issues

    def _jumillano_check_intercompany(self):
        issues = self._jumillano_intercompany_issues()
        if issues:
            detail = "\n".join(
                f"- {c.name}: {', '.join(flags)}" for c, flags in issues.items()
            )
            raise UserError(
                self.env._(
                    "Hay reglas inter-company activas que generarían documentos espejo "
                    "entre A y B. "
                    "Desactivarlas en Ajustes > Compañías antes de ejecutar el "
                    "recorte:\n%s",
                    detail,
                )
            )
