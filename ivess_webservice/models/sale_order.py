from odoo import fields, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    ivess_from_app = fields.Boolean(
        string="Creada por el servicio ivess",
        copy=False,
        readonly=True,
        help="Campo tecnico: la orden la creo el servicio web ivess (send_operation)."
    )

    def _action_confirm(self):
        """Una venta del servicio sale del camion del recorrido. El cierre del
        recorrido ya lo hace, pero la confirmacion manual solo corre el flujo
        estandar: el remito nace en el almacen y reserva ahi cualquier serie. Se
        reubica al camion, sin depender del estado del recorrido para poder
        confirmar a mano lo que fallo en el cierre, y se reserva para que
        stock.move._action_assign fije la serie pedida. Una falta de stock en el
        camion no frena la confirmacion: el remito queda sin reservar."""
        res = super()._action_confirm()
        for order in self.filtered(lambda o: o.ivess_from_app and o.delivery_route_id):
            pickings = order.delivery_route_id._move_order_pickings_to_truck(order)
            pickings.filtered(lambda p: p.state not in ("done", "cancel")).action_assign()
        return res
