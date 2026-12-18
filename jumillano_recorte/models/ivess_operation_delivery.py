import inspect

from odoo import Command, api, models

from odoo.addons.ivess_webservice.utils.delivery_params import (
    CONTAINER_STATE,
    SALE_ITEMS,
    requires_container_state,
)

try:  # API anterior de ivess_webservice (venta confirmada dentro del servicio)
    from odoo.addons.ivess_webservice.models.ivess_operation_delivery import SaleOutcome
except ImportError:  # API nueva: el servicio deja la venta y los remitos en borrador
    SaleOutcome = None


class IvessOperationDelivery(models.AbstractModel):
    """1.1 / 1.2 / 1.3: el recorte A/B se monta sobre el servicio existente
    ``send_operation``.

    - Cliente con «Requiere comprobante»: la venta va a A y queda pendiente de CAE; la
      factura sale
      pasada la ventana de corrección, contada desde que se confirma la venta.
    - Resto: la venta va a B; el remito queda pendiente (B no descuenta stock: el
      recorte lo neutraliza
      y descarga el residuo con un documento agregado, riesgo R2).
    - Sin compañía B configurada en A, el servicio se comporta exactamente como antes.

    Funciona con las dos versiones de ``ivess_webservice``: la nueva (venta en borrador
    que se confirma al
    cerrar el recorrido, ver ``delivery.route._close_sale_order``) y la anterior
    (confirma y valida en el
    servicio, ver ``_process_sale``).
    """

    _inherit = "ivess.operation.delivery"

    @api.model
    def send_operation(self, **kwargs):
        result = self._recorte_check_partner_company(kwargs) or super().send_operation(
            **kwargs
        )
        self._recorte_date_order_from_visit(kwargs, result)
        self.env["jumillano.visit.intake.log"]._track(kwargs, result)
        return result

    def _recorte_date_order_from_visit(self, kwargs, result):
        """La venta toma la fecha y hora de la visita, no la del momento en que llega.

        El cierre del recorte y el esperado agrupan las ventas del día por
        ``date_order``: si el teléfono
        sincroniza al día siguiente, la venta caería en el cierre equivocado.
        """
        if (
            not isinstance(result, dict)
            or not result.get("sale_order_id")
            or result.get("retry")
        ):
            return
        try:
            when = self._app_datetime_to_utc(
                kwargs["fecha_operacion"], kwargs["hora_atencion"]
            )
        except (KeyError, ValueError):
            return
        self.env["sale.order"].browse(result["sale_order_id"]).sudo().date_order = when

    def _recorte_check_partner_company(self, kwargs):
        """Un cliente restringido a otra compañía no admite la venta que le toca.

        Típico: un cliente solo de A que va a B. Se informa antes de escribir, con el
        mismo formato de error del servicio.
        """
        code = kwargs.get("codigo_cliente")
        cliente = isinstance(code, str) and self.env["res.partner"].search(
            [("customer_code", "=", code)], limit=1
        )
        company = cliente and self._recorte_company(cliente)
        if (
            company
            and cliente.company_id
            and cliente.company_id != company
            and company not in cliente.company_group_id.company_ids
        ):
            return {
                "error": (
                    f"El cliente {code} pertenece solo a la compañía "
                    f"{cliente.company_id.name} y su venta va a {company.name}: dejá "
                    "el cliente sin compañía (compartido) o asignale el agrupador de "
                    "empresas para operar en ambas."
                )
            }
        return None

    def _recorte_company(self, cliente):
        """Compañía donde se registra la venta del cliente, o ``None`` si el recorte no
        aplica.
        """
        main = self.env.company._jumillano_main_company()
        if not main.jumillano_company_b_id:
            return None
        return main if cliente.requiere_comprobante else main.jumillano_company_b_id

    # ---- API anterior: el servicio confirma y valida la venta ----
    def _process_sale(
        self,
        cliente,
        reparto,
        recorrido,
        item_venta,
        products_by_code,
        lot_by_key,
        *extra,
    ):
        company = self._recorte_company(cliente)
        if not company:
            return super()._process_sale(
                cliente,
                reparto,
                recorrido,
                item_venta,
                products_by_code,
                lot_by_key,
                *extra,
            )
        service = self.with_company(company)
        args = (
            cliente,
            reparto,
            recorrido,
            item_venta,
            products_by_code,
            lot_by_key,
            *extra,
        )
        if company == company._jumillano_main_company():
            return super(IvessOperationDelivery, service)._process_sale(*args)
        order = service._create_sale_order(*args)
        outcome = SaleOutcome(order, self.env["stock.picking"])
        outcome.confirm_error = service._confirm_sale_order(order)
        outcome.picking = order.picking_ids.filtered(
            lambda p: p.picking_type_code == "outgoing"
        )[:1]
        return outcome

    # ---- Ambas APIs: la venta se crea en la compañía que le toca ----
    def _create_sale_order(
        self, cliente, reparto, recorrido, item_venta, products_by_code, *args, **kwargs
    ):
        base = super()._create_sale_order
        if kwargs.get("order"):
            # update_operation: se reemplazan las líneas del borrador existente, que ya
            # está en su compañía
            return super(
                IvessOperationDelivery, self.with_company(kwargs["order"].company_id)
            )._create_sale_order(
                cliente,
                reparto,
                recorrido,
                item_venta,
                products_by_code,
                *args,
                **kwargs,
            )
        target = self._recorte_company(cliente)
        if not target:
            return base(
                cliente,
                reparto,
                recorrido,
                item_venta,
                products_by_code,
                *args,
                **kwargs,
            )
        service = self.with_company(target)
        if target == target._jumillano_main_company():
            order = super(IvessOperationDelivery, service)._create_sale_order(
                cliente,
                reparto,
                recorrido,
                item_venta,
                products_by_code,
                *args,
                **kwargs,
            )
            order.sudo().write(
                {"jumillano_from_app": True, "jumillano_cae_state": "pending"}
            )
            return order
        # B: el almacén del reparto es de A, así que se usa el de B (misma venta, otra
        # compañía)
        new_api = "sale_containers" in inspect.signature(base).parameters
        sale_containers, lot_by_key = (args[0], args[1]) if new_api else (None, args[0])
        warehouse = self.env["stock.warehouse"].search(
            [("company_id", "=", target.id)], limit=1
        )
        order_lines = []
        for item in item_venta:
            product = products_by_code[item[SALE_ITEMS.code]]
            container = sale_containers[item[SALE_ITEMS.code]] if new_api else product
            order_lines.append(
                Command.create(
                    {
                        "product_id": product.id,
                        "product_uom_qty": item[SALE_ITEMS.qty],
                        "price_unit": item[SALE_ITEMS.price],
                        "discount": 0.0,
                        "container_state": (
                            CONTAINER_STATE[item[SALE_ITEMS.tipo]]
                            if requires_container_state(container)
                            else False
                        ),
                        "serial_lot_ids": [
                            Command.set(
                                [
                                    lot_by_key[(product.id, serie)].id
                                    for serie in item.get(SALE_ITEMS.series) or []
                                ]
                            )
                        ],
                    }
                )
            )
        order = service.env["sale.order"].create(
            {
                "partner_id": cliente.id,
                "company_id": target.id,
                "warehouse_id": warehouse.id,
                "delivery_route_id": recorrido.id,
                "order_line": order_lines,
            }
        )
        order.sudo().jumillano_from_app = True
        return order
