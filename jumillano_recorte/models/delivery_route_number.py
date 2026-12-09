from odoo import fields, models


class DeliveryRouteNumber(models.Model):
    _inherit = "delivery.route.number"

    recorte_partner_ids = fields.Many2many(
        "res.partner",
        "delivery_route_number_recorte_partner_rel",
        "delivery_number_id",
        "partner_id",
        string="Partners a recortar",
        help="Clientes del reparto a los que se les aplica el recorte. Cada uno tiene "
        "su propio ratio. "
        "Las ventas de B a clientes que no figuran acá quedan 100 % en B.",
    )
    recorte_partner_id = fields.Many2one(
        "res.partner",
        string="Deudor de cobranza y vales",
        help="Partner contra el que se aplican la recaudación (5.2) y los vales (5.4). "
        "Si está vacío se usa el conductor.",
    )
    payment_gateway_id = fields.Many2one(
        "jumillano.payment.gateway", string="Pasarela de pago"
    )
    recorte_ratio_ids = fields.One2many(
        "jumillano.recorte.ratio", "delivery_number_id", string="Ratios de recorte"
    )

    def _get_recorte_partner(self):
        self.ensure_one()
        return self.recorte_partner_id or self.conductor_id
