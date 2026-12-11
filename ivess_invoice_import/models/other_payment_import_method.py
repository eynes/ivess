from odoo import fields, models


class IvessOtherPaymentImportMethod(models.Model):
    _name = "ivess.other.payment.import.method"
    _description = "Mapeo de método de pago (Excel de otros pagos) a diario Odoo"
    _rec_name = "name"

    name = fields.Char(
        string="Método de pago (origen)",
        required=True,
        help="Texto tal como viene en la columna 'Líneas del método de pago /"
        " Método de pago' del Excel (ej. 'Efectivo (CAJA21)'). Se compara sin"
        " distinguir mayúsculas ni espacios de más.",
    )
    journal_id = fields.Many2one(
        "account.journal",
        string="Diario Odoo",
        required=True,
        domain="[('type', 'in', ('cash', 'bank')), ('company_id', '=', company_id)]",
        help="Diario de caja/banco que se carga como método de pago del Otro Pago.",
    )
    company_id = fields.Many2one(
        "res.company",
        string="Compañía",
        required=True,
        default=lambda self: self.env.company,
    )

    _name_company_uniq = models.Constraint(
        "unique(name, company_id)",
        "Ya existe un mapeo para ese método de pago en esta compañía.",
    )
