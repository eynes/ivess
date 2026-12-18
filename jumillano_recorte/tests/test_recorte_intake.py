from datetime import timedelta
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError
from odoo.fields import Datetime
from odoo.tests import tagged

from .common import RecorteCommon


@tagged("post_install", "-at_install")
class TestRecorteIntake(RecorteCommon):
    """Épica 1: 1.1 visita por send_operation (A/B + cola de errores), 1.2 «Requiere
    Factura», 1.3 ventana 15′ + CAE.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_a.jumillano_company_b_id = cls.company_b
        cls.env["stock.warehouse"].create(
            {"name": "Depósito B test", "code": "DBT", "company_id": cls.company_b.id}
        )
        warehouse = cls.env["stock.warehouse"].search(
            [("company_id", "=", cls.company_a.id)], limit=1
        )
        cls.truck = cls.env["stock.location"].create(
            {
                "name": "Camión test",
                "usage": "internal",
                "location_id": warehouse.view_location_id.id,
                "aguas_idreparto": 9912,
                "company_id": cls.company_a.id,
            }
        )
        cls.number.location_id = cls.truck
        cls.number.allow_sale_without_stock = True
        cls.route.delivery_date = cls.day
        cls.route.state = "in_progress"
        cls.client.requiere_comprobante = True  # factura en A
        cls.client2.requiere_comprobante = False  # comprobante interno en B
        cls.client.customer_code = "T-INTAKE-1"
        cls.client2.customer_code = "T-INTAKE-2"
        cls.p1.default_code = "T-BID20"
        cls.p1.product_tmpl_id.show_in_app = True
        cls.p1.is_storable = True  # el remito de A se valida contra el stock del camión
        for loc in (cls.truck, warehouse.lot_stock_id):
            cls.env["stock.quant"].with_context(inventory_mode=True).sudo().create(
                {
                    "product_id": cls.p1.id,
                    "location_id": loc.id,
                    "inventory_quantity": 100,
                }
            ).action_apply_inventory()
        cls.Service = cls.env["ivess.operation.delivery"]
        cls.Log = cls.env["jumillano.visit.intake.log"]

    def _close_route(self):
        """Con la API nueva de ivess_webservice la venta queda en borrador hasta cerrar
        el
        recorrido.
        """
        if hasattr(self.route, "_close_visit_documents"):
            self.route._close_visit_documents()

    def _visit(self, **extra):
        """Envía la visita y devuelve (respuesta, venta) con la venta ya confirmada."""
        res = self.Service.send_operation(**self._payload(**extra))
        order = self.env["sale.order"].browse(res.get("sale_order_id"))
        self._close_route()
        return res, order

    def _payload(self, **extra):
        data = {
            "usuario_reparto": "chofer1",
            "fecha_operacion": self.day,
            "nro_reparto": 9912,
            "hora_atencion": "1030",
            "hora_envio": "1031",
            "codigo_cliente": "T-INTAKE-1",
            "motivo_no_compra": 0,
            "longitud": "-58.4",
            "latitud": "-34.6",
            "metros": 10,
            "fuera_ruta": True,
            "item_venta": [
                {
                    "venta_cod_producto": "T-BID20",
                    "venta_cantidad": 3,
                    "venta_precio": 100.0,
                }
            ],
        }
        data.update(extra)
        return data

    # ---- 1.1 ----
    def test_visit_for_invoice_client_goes_to_a(self):
        res, order = self._visit()
        self.assertTrue(res.get("success"), res)
        self.assertEqual(order.company_id, self.company_a)
        self.assertEqual(order.delivery_route_id, self.route)
        self.assertTrue(order.jumillano_from_app)
        self.assertEqual(order.state, "sale")
        self.assertEqual(order.jumillano_cae_state, "pending")
        self.assertTrue(
            order.jumillano_cae_since, "La ventana corre desde la confirmación"
        )
        self.assertEqual(order.picking_ids.state, "done", "En A el remito se valida")
        line = self.route.delivery_route_line_ids.filtered(
            lambda ln: ln.client_id == self.client
        )
        self.assertEqual(line.sale_order_id, order)

    def test_visit_for_internal_client_goes_to_b(self):
        res, order = self._visit(codigo_cliente="T-INTAKE-2")
        self.assertTrue(res.get("success"), res)
        self.assertEqual(order.company_id, self.company_b)
        self.assertEqual(order.state, "sale", "Se confirma en B al cerrar el recorrido")
        self.assertFalse(order.jumillano_cae_state)
        self.assertTrue(order.picking_ids)
        self.assertNotIn(
            "done", order.picking_ids.mapped("state"), "B no descuenta stock"
        )
        line = self.route.delivery_route_line_ids.filtered(
            lambda ln: ln.client_id == self.client2
        )
        self.assertEqual(line.sale_order_id, order)

    def test_client_restricted_to_other_company_is_rejected_cleanly(self):
        self.client2.company_id = self.company_a
        res = self.Service.send_operation(**self._payload(codigo_cliente="T-INTAKE-2"))
        self.assertIn("pertenece solo a la compañía", res["error"])
        self.assertFalse(
            self.env["sale.order"].search([("partner_id", "=", self.client2.id)])
        )
        self.assertEqual(self.Log.search_count([("state", "=", "error")]), 1)
        self.client2.company_id = False
        self.assertTrue(
            self.Service.send_operation(
                **self._payload(codigo_cliente="T-INTAKE-2")
            ).get("success")
        )

    def test_order_takes_the_visit_date_not_the_arrival_date(self):
        res, order = self._visit(hora_atencion="2230", hora_envio="2231")
        # 22:30 en Argentina (UTC-3) = 01:30 UTC del día siguiente; confirmar la venta
        # no lo pisa
        self.assertEqual(str(order.date_order), "2026-11-21 01:30:00")

    def test_without_company_b_the_service_is_unchanged(self):
        self.company_a.jumillano_company_b_id = False
        res = self.Service.send_operation(**self._payload(codigo_cliente="T-INTAKE-2"))
        self.assertTrue(res.get("success"), res)
        order = self.env["sale.order"].browse(res["sale_order_id"])
        self.assertEqual(order.company_id, self.company_a)
        self.assertFalse(order.jumillano_cae_state)

    def test_idempotent_retry(self):
        first = self.Service.send_operation(**self._payload())
        again = self.Service.send_operation(**self._payload())
        self.assertTrue(again["retry"])
        self.assertEqual(again["sale_order_id"], first["sale_order_id"])
        self.assertEqual(
            self.env["sale.order"].search_count([("partner_id", "=", self.client.id)]),
            1,
        )

    def test_invalid_visit_is_queued_and_retry_resolves_it(self):
        bad = self._payload(
            item_venta=[
                {
                    "venta_cod_producto": "T-NOPE",
                    "venta_cantidad": 1,
                    "venta_precio": 10.0,
                }
            ]
        )
        res = self.Service.send_operation(**bad)
        self.assertIn("T-NOPE", res["error"])
        self.assertFalse(
            self.env["sale.order"].search([("partner_id", "=", self.client.id)])
        )
        log = self.Log.search([("state", "=", "error")])
        self.assertEqual(len(log), 1)
        self.Service.send_operation(**bad)
        self.assertEqual(log.attempts, 2, "El mismo error no duplica la cola")
        # se corrige el dato faltante y se reintenta desde la cola
        self.p2.default_code = "T-NOPE"
        self.p2.product_tmpl_id.show_in_app = True
        log.action_retry()
        self.assertEqual(log.state, "resolved")
        self.assertTrue(
            self.env["sale.order"].search([("partner_id", "=", self.client.id)])
        )

    def test_header_errors_are_queued(self):
        res = self.Service.send_operation(**self._payload(nro_reparto=99999))
        self.assertIn("No existe ubicacion", res["error"])
        self.assertEqual(self.Log.search_count([("state", "=", "error")]), 1)

    # ---- 1.2 ----
    def test_requiere_comprobante_restricted_to_group(self):
        user = self.env["res.users"].create(
            {
                "name": "Operador",
                "login": "op_intake_t18032",
                "group_ids": [
                    (
                        6,
                        0,
                        [self.env.ref("sales_team.group_sale_salesman_all_leads").id],
                    )
                ],
            }
        )
        with self.assertRaises(AccessError):
            self.client.with_user(user).write({"requiere_comprobante": False})
        user.group_ids = [
            (4, self.env.ref("jumillano_recorte.group_recorte_fiscal_status").id)
        ]
        self.client.with_user(user).write({"requiere_comprobante": False})
        self.assertFalse(self.client.requiere_comprobante)

    # ---- 1.3 ----
    def _age(self, order, minutes):
        self.env.cr.execute(
            "UPDATE sale_order SET jumillano_cae_since = %s WHERE id = %s",
            (Datetime.now() - timedelta(minutes=minutes), order.id),
        )
        order.invalidate_recordset(["jumillano_cae_since"])

    def test_cae_waits_for_window_then_emits(self):
        _res, order = self._visit()
        move_cls = type(self.env["account.move"])
        with patch.object(move_cls, "action_post", autospec=True) as post:
            self.env["sale.order"]._jumillano_cron_emit_pending()
            post.assert_not_called()  # dentro de la ventana de 15′ no se emite
            self._age(order, 16)
            self.env["sale.order"]._jumillano_cron_emit_pending()
            post.assert_called_once()
        self.assertEqual(order.jumillano_cae_state, "done")
        self.assertTrue(order.invoice_ids)

    def test_cae_retries_when_arca_is_down(self):
        _res, order = self._visit()
        self._age(order, 20)
        move_cls = type(self.env["account.move"])
        with patch.object(
            move_cls, "action_post", side_effect=UserError("ARCA no responde")
        ):
            self.env["sale.order"]._jumillano_cron_emit_pending()
        self.assertEqual(order.jumillano_cae_state, "error")
        self.assertIn("ARCA no responde", order.jumillano_cae_error)
        self.assertEqual(order.jumillano_cae_attempts, 1)
        with patch.object(move_cls, "action_post", autospec=True):
            self.env["sale.order"]._jumillano_cron_emit_pending()
        self.assertEqual(order.jumillano_cae_state, "done")
        self.assertEqual(order.jumillano_cae_attempts, 2)

    def test_cae_error_is_recorded_when_invoicer_cannot_read_sales(self):
        """El usuario que factura puede no ver las ventas: el error se anota igual y el
        cron no se corta.
        """
        _res, order = self._visit()
        self._age(order, 20)
        invoicer = self.env["res.users"].create(
            {
                "name": "Facturador sin ventas",
                "login": "cae_sin_ventas",
                "company_id": self.company_a.id,
                "company_ids": [(6, 0, [self.company_a.id, self.company_b.id])],
                "group_ids": [(6, 0, [self.env.ref("base.group_user").id])],
            }
        )
        self.env["ir.config_parameter"].sudo().set_param(
            "jumillano_recorte.cae_user_id", invoicer.id
        )
        self.env["sale.order"]._jumillano_cron_emit_pending()
        self.assertEqual(order.jumillano_cae_state, "error")
        self.assertEqual(order.jumillano_cae_attempts, 1)

    def test_cae_ignores_orders_not_from_intake(self):
        order = self._b_order([(self.p1, 1)])
        self.assertFalse(order.jumillano_cae_state)
        self.assertEqual(self.env["sale.order"]._jumillano_cron_emit_pending(), 0)
