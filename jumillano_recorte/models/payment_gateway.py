from odoo import fields, models


class JumillanoPaymentGateway(models.Model):
    """5.5 - Pasarela de pago asignable a un reparto (PBS, Mercado Pago, ...)."""

    _name = "jumillano.payment.gateway"
    _description = "Pasarela de pago"

    name = fields.Char(required=True)
    code = fields.Char(help="Código que consume Loop/middleware.")
    active = fields.Boolean(default=True)
