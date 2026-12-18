from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .common import RecorteCommon


@tagged("post_install", "-at_install")
class TestRecorteCierre(RecorteCommon):
    """2.2 / 2.3 / 3.1 / 7.1 / R1 / R3."""

    def test_split_a_plus_b_is_total(self):
        """R3: A + B = venta total siempre, el residuo del redondeo queda en B."""
        self._ratio(self.p1, 33.3)
        self._ratio(self.p2, 60)
        self._b_order([(self.p1, 7), (self.p2, 10)])
        self._b_order([(self.p1, 8)])
        wiz = self._wizard()
        split = wiz._split_quantities(self.client, {self.p1: 15.0, self.p2: 10.0})
        for product, total in ((self.p1, 15.0), (self.p2, 10.0)):
            qty_a, qty_b, _pct = split[product]
            self.assertEqual(qty_a + qty_b, total)
        self.assertEqual(split[self.p2][:2], (4.0, 6.0))

    def test_cierre_creates_a_order_and_marks_b(self):
        self._ratio(self.p1, 60)
        b1 = self._b_order([(self.p1, 10)])
        b2 = self._b_order([(self.p1, 5)])
        wiz = self._wizard()
        wiz.action_confirm()
        a_order = b1.recorte_order_id
        self.assertTrue(a_order)
        self.assertEqual(a_order.company_id, self.company_a)
        self.assertEqual(a_order.partner_id, self.client)
        self.assertEqual(a_order.delivery_route_id, self.route)
        self.assertEqual(a_order.state, "sale")
        self.assertEqual(a_order.order_line.product_uom_qty, 6.0)  # 15 * (1 - 0.6)
        self.assertTrue(b1.is_recortada and b2.is_recortada)
        self.assertEqual(a_order.recorte_source_ids, b1 | b2)
        self.assertTrue(a_order.invoice_ids, "Debe existir la factura borrador en A")
        self.assertEqual(a_order.picking_ids.state, "done")

    def test_neutralization_picking_in_b(self):
        self._ratio(self.p1, 60)
        b1 = self._b_order([(self.p1, 10)])
        self.assertTrue(b1.picking_ids)
        self._wizard().action_confirm()
        self.assertEqual(set(b1.picking_ids.mapped("state")), {"cancel"})
        neut = self.env["stock.picking"].search(
            [
                ("is_recorte_neutralization", "=", True),
                ("company_id", "=", self.company_b.id),
            ]
        )
        self.assertEqual(len(neut), 1)
        self.assertEqual(neut.state, "done")
        self.assertEqual(neut.move_ids.quantity, 6.0)  # lo que queda en B

    def test_feriado_creates_nothing(self):
        self._ratio(self.p1, 60)
        b1 = self._b_order([(self.p1, 10)])
        self._wizard(is_feriado=True).action_confirm()
        self.assertFalse(b1.recorte_order_id)
        self.assertFalse(
            self.env["sale.order"].search(
                [
                    ("partner_id", "=", self.client.id),
                    ("company_id", "=", self.company_a.id),
                ]
            )
        )

    def test_intercompany_active_blocks(self):
        self._ratio(self.p1, 60)
        self._b_order([(self.p1, 10)])
        self.company_b.intercompany_generate_sales_orders = True
        with self.assertRaises(UserError):
            self._wizard().action_confirm()

    def test_missing_ratio_blocks(self):
        self._b_order([(self.p1, 10)])
        with self.assertRaises(UserError):
            self._wizard().action_confirm()

    def test_idempotent_second_run_does_nothing(self):
        self._ratio(self.p1, 60)
        self._b_order([(self.p1, 10)])
        self._wizard().action_confirm()
        domain = [
            ("partner_id", "=", self.client.id),
            ("company_id", "=", self.company_a.id),
        ]
        count = self.env["sale.order"].search_count(domain)
        self._wizard().action_confirm()
        self.assertEqual(self.env["sale.order"].search_count(domain), count)

    def test_no_partner_list_applies_to_all(self):
        """Sin partners a recortar el recorte aplica a todos los clientes del reparto."""
        self.number.recorte_partner_ids = False
        self._ratio(self.p1, 60)
        self._b_order([(self.p1, 10)])
        self._wizard().action_confirm()
        a_orders = self.env["sale.order"].search(
            [("company_id", "=", self.company_a.id), ("partner_id", "=", self.client.id)]
        )
        self.assertTrue(a_orders)

    def test_multiple_partners_each_with_own_ratio(self):
        """Cada partner a recortar usa su ratio y recibe su propia OV en A; B queda con
        un
        remito agregado.
        """
        self.number.recorte_partner_ids = self.client | self.client2
        self._ratio(self.p1, 60)  # Cliente B: queda 60 % en B
        self._ratio(self.p1, 20, partner=self.client2)  # Cliente B2: queda 20 % en B
        b1 = self._b_order([(self.p1, 10)])
        b2 = self._b_order([(self.p1, 10)], partner=self.client2)
        self._wizard().action_confirm()
        a1, a2 = b1.recorte_order_id, b2.recorte_order_id
        self.assertNotEqual(a1, a2)
        self.assertEqual(a1.partner_id, self.client)
        self.assertEqual(a2.partner_id, self.client2)
        self.assertEqual(a1.order_line.product_uom_qty, 4.0)  # 10 * (1 - 0.6)
        self.assertEqual(a2.order_line.product_uom_qty, 8.0)  # 10 * (1 - 0.2)
        neut = self.env["stock.picking"].search(
            [
                ("is_recorte_neutralization", "=", True),
                ("company_id", "=", self.company_b.id),
            ]
        )
        self.assertEqual(len(neut), 1, "Un solo remito agregado por reparto")
        self.assertEqual(neut.move_ids.quantity, 8.0)  # 6 + 2 quedan en B

    def test_partner_not_listed_stays_in_b(self):
        """Los clientes que no están en la lista quedan 100 % en B, sin tocar."""
        self._ratio(self.p1, 60)
        b1 = self._b_order([(self.p1, 10)])
        b_other = self._b_order([(self.p1, 5)], partner=self.client2)
        self._wizard().action_confirm()
        self.assertTrue(b1.is_recortada)
        self.assertFalse(b_other.is_recortada)
        self.assertNotIn("cancel", b_other.picking_ids.mapped("state"))

    def test_missing_ratio_for_one_partner_blocks_all(self):
        self.number.recorte_partner_ids = self.client | self.client2
        self._ratio(self.p1, 60)  # falta el ratio de Cliente B2
        b1 = self._b_order([(self.p1, 10)])
        self._b_order([(self.p1, 10)], partner=self.client2)
        with self.assertRaises(UserError):
            self._wizard().action_confirm()
        self.assertFalse(b1.recorte_order_id)

    def test_one_a_order_per_partner_and_route(self):
        """Lo que se factura es independiente por partner y ligado a su recorrido."""
        route2 = self.env["delivery.route"].create(
            {"delivery_number_override_id": self.number.id}
        )
        self._ratio(self.p1, 60)
        b1 = self._b_order([(self.p1, 10)])
        b2 = self._b_order([(self.p1, 10)], route=route2)
        self._wizard().action_confirm()
        a1, a2 = b1.recorte_order_id, b2.recorte_order_id
        self.assertNotEqual(a1, a2, "Un recorrido distinto es otra OV y otra factura")
        self.assertEqual(a1.delivery_route_id, self.route)
        self.assertEqual(a2.delivery_route_id, route2)
        self.assertEqual(a1.invoice_ids.delivery_route_ids, self.route)
        self.assertEqual(a2.invoice_ids.delivery_route_ids, route2)

    def test_config_lives_in_company_a(self):
        """La compañía B se elige en A; wizard y cierre la toman por defecto, también
        desde
        B.
        """
        self.company_a.jumillano_company_b_id = self.company_b
        self.assertEqual(self.company_a._jumillano_main_company(), self.company_a)
        self.assertEqual(self.company_b._jumillano_main_company(), self.company_a)
        for company in (self.company_a, self.company_b):
            wiz = (
                self.env["jumillano.recorte.cierre.wizard"]
                .with_company(company)
                .with_context(allowed_company_ids=company.ids)
                .create({"delivery_number_id": self.number.id, "date": self.day})
            )
            self.assertEqual(wiz.company_a_id, self.company_a)
            self.assertEqual(wiz.company_b_id, self.company_b)

    def test_company_b_must_differ_from_a(self):
        with self.assertRaises(ValidationError):
            self.company_a.jumillano_company_b_id = self.company_a

    def test_ratios_belong_to_company_a(self):
        """Los ratios se cargan desde la compañía A y aparecen en su pestaña Recorte."""
        self.company_a.jumillano_company_b_id = self.company_b
        ratio = self._ratio(self.p1, 60)
        self.assertEqual(ratio.company_id, self.company_a)
        self.assertIn(ratio, self.company_a.jumillano_ratio_ids)
        efectivo = self.env["jumillano.recorte.efectivo.ratio"].create(
            {"delivery_number_id": self.number.id, "percentage": 50}
        )
        self.assertIn(efectivo, self.company_a.jumillano_efectivo_ratio_ids)

    def test_feriado_from_calendar(self):
        """3.1: el día no laborable se propone desde el calendario de feriados."""
        closure = self.env["jumillano.delivery.route.closure"]
        vals = {
            "delivery_number_id": self.number.id,
            "company_a_id": self.company_a.id,
            "company_b_id": self.company_b.id,
        }
        self.env["resource.calendar.leaves"].create(
            {
                "name": "Feriado test",
                "company_id": self.company_a.id,
                "date_from": "2026-11-23 00:00:00",
                "date_to": "2026-11-23 23:59:59",
            }
        )
        self.assertTrue(closure.create({**vals, "date": "2026-11-23"}).is_feriado)
        self.assertFalse(closure.create({**vals, "date": "2026-11-24"}).is_feriado)

    def test_a_order_uses_template_pricelist(self):
        """2.2: la OV de A se valoriza con la lista de la plantilla día+reparto."""
        pricelist = self.env["product.pricelist"].create(
            {
                "name": "Lista plantilla test",
                "item_ids": [
                    (
                        0,
                        0,
                        {
                            "applied_on": "1_product",
                            "product_tmpl_id": self.p1.product_tmpl_id.id,
                            "compute_price": "fixed",
                            "fixed_price": 80.0,
                        },
                    )
                ],
            }
        )
        template = self.env["template.delivery.route"].create(
            {"pricelist_id": pricelist.id}
        )
        self.route.template_delivery_route_id = template
        self._ratio(self.p1, 60)
        b = self._b_order([(self.p1, 10)])
        self._wizard().action_confirm()
        a_order = b.recorte_order_id
        self.assertEqual(a_order.pricelist_id, pricelist)
        self.assertEqual(a_order.order_line.price_unit, 80.0)

    def test_rounding_keeps_a_plus_b_with_many_clients(self):
        """R3: con varios clientes, A + B suma exactamente lo vendido."""
        self.number.recorte_partner_ids = self.client | self.client2
        self._ratio(self.p1, 33.3)
        self._ratio(self.p1, 66.7, partner=self.client2)
        b1 = self._b_order([(self.p1, 7)])
        b2 = self._b_order([(self.p1, 7)], partner=self.client2)
        self._wizard().action_confirm()
        qty_a = b1.recorte_order_id.order_line.product_uom_qty + (
            b2.recorte_order_id.order_line.product_uom_qty
        )
        neut = self.env["stock.picking"].search(
            [
                ("is_recorte_neutralization", "=", True),
                ("company_id", "=", self.company_b.id),
            ]
        )
        self.assertEqual(qty_a + neut.move_ids.quantity, 14.0)
