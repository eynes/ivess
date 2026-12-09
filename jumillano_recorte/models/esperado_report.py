from odoo import fields, models, tools


class JumillanoEsperadoReport(models.Model):
    """6.2 - Vista SQL del esperado a depositar por reparto+fecha, expuesta a Loop."""

    _name = "jumillano.esperado.report"
    _description = "Esperado a depositar (vista Loop)"
    _auto = False

    delivery_number_id = fields.Many2one(
        "delivery.route.number", string="Reparto", readonly=True
    )
    date = fields.Date(string="Fecha", readonly=True)
    state = fields.Selection(
        [
            ("draft", "Borrador"),
            ("en_control", "En control de camión"),
            ("cerrado", "Cerrado"),
        ],
        string="Estado",
        readonly=True,
    )
    esperado_total = fields.Float(string="Esperado a depositar", readonly=True)
    rendido_total = fields.Float(string="Rendido", readonly=True)
    diferencia = fields.Float(readonly=True)
    payment_gateway_id = fields.Many2one(
        "jumillano.payment.gateway", string="Pasarela de pago", readonly=True
    )

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute(
            f"""
            CREATE OR REPLACE VIEW {self._table} AS (
                SELECT c.id AS id,
                       c.delivery_number_id,
                       c.date,
                       c.state,
                       c.esperado_total,
                       c.rendido_total,
                       c.diferencia,
                       n.payment_gateway_id
                  FROM jumillano_delivery_route_closure c
                  JOIN delivery_route_number n ON n.id = c.delivery_number_id
            )
            """
        )
