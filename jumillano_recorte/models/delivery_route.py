from odoo import models


class DeliveryRoute(models.Model):
    """Al cerrar el recorrido, las ventas de B se confirman sin validar el remito."""

    _inherit = "delivery.route"

    def _close_sale_order(self, order):
        """La venta de B (comprobante interno) se confirma en B y su remito queda
        pendiente.

        El cierre estándar confirma la venta y valida el remito contra la ubicación del
        camión (de A):
        en B eso descontaría stock contable que el recorte neutraliza después con un
        remito agregado
        (riesgo R2) y mezclaría compañías. Las ventas de A siguen el cierre estándar.
        """
        if not order._jumillano_is_b_recorte():
            return super()._close_sale_order(order)
        error = self._close_run(
            order, order.with_company(order.company_id).action_confirm
        )
        if error:
            return [(order, error)]
        picking = order.picking_ids.filtered(
            lambda p: p.picking_type_code == "outgoing" and p.state != "cancel"
        )[:1]
        if picking:
            self.delivery_route_line_ids.filtered(
                lambda line: line.sale_order_id == order
            ).stock_picking_id = picking
        return []
