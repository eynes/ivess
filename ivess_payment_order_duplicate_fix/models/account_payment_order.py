from odoo import fields, models


class AccountPaymentOrder(models.Model):
    _inherit = "account.payment.order"

    # Una copia es una orden nueva: si hereda la marca no consume la secuencia.
    posted_before = fields.Boolean(copy=False)
