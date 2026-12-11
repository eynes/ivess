from odoo import fields, models


class IvessOtherPaymentImportResultLine(models.TransientModel):
    _name = "ivess.other.payment.import.result.line"
    _description = "Fila del Excel de otros pagos (previsualización/resultado)"
    _order = "row_number, id"

    wizard_id = fields.Many2one(
        "ivess.other.payment.import.wizard",
        required=True,
        ondelete="cascade",
    )
    row_number = fields.Integer(string="Fila")
    fecha = fields.Date()
    diario_texto = fields.Char(string="Diario (origen)")
    referencia = fields.Char(string="Ref Pago")
    empresa_texto = fields.Char(string="Empresa (origen)")
    metodo_texto = fields.Char(string="Método de pago (origen)")
    importe_metodo = fields.Float(string="Importe método", digits="Account")
    concepto_descripcion = fields.Char(string="Descripción del concepto")
    cuenta_texto = fields.Char(string="Cuenta (origen)")
    importe_concepto = fields.Float(string="Importe concepto", digits="Account")

    journal_id = fields.Many2one("account.journal", string="Diario")
    method_journal_id = fields.Many2one("account.journal", string="Diario del método")
    account_id = fields.Many2one("account.account", string="Cuenta")

    has_error = fields.Boolean(string="Con error")
    error_message = fields.Text(string="Detalle del error")
    resultado = fields.Selection(
        [
            ("pending", "Pendiente"),
            ("ok", "OK"),
            ("error", "Error"),
        ],
        default="pending",
    )
    payment_order_id = fields.Many2one("account.payment.order", string="Otro pago")
