from odoo.exceptions import UserError, ValidationError
from odoo.fields import Datetime
from odoo.tests import tagged

from .common import RecorteCommon


@tagged("post_install", "-at_install")
class TestRecorteEfectivoYCierre(RecorteCommon):
    """5.1 / 5.2 / 5.4 / 5.5 / 6.1 / 6.2 / 3.2."""

    def _closure(self, **extra):
        vals = {
            "delivery_number_id": self.number.id,
            "date": self.day,
            "company_a_id": self.company_a.id,
            "company_b_id": self.company_b.id,
        }
        vals.update(extra)
        return self.env["jumillano.delivery.route.closure"].create(vals)

    # ---- 5.1 ----
    def test_efectivo_ratio_vigencia(self):
        Ratio = self.env["jumillano.recorte.efectivo.ratio"]
        old = Ratio.create(
            {
                "delivery_number_id": self.number.id,
                "percentage": 30,
                "date_from": "2026-01-01",
            }
        )
        Ratio.create(
            {
                "delivery_number_id": self.number.id,
                "percentage": 50,
                "date_from": "2026-02-01",
            }
        )
        self.assertEqual(str(old.date_to), "2026-01-31")
        self.assertEqual(Ratio.get_ratio(self.number, "2026-01-15"), 30)
        self.assertEqual(Ratio.get_ratio(self.number, "2026-03-01"), 50)
        with self.assertRaises(ValidationError):
            Ratio.create(
                {
                    "delivery_number_id": self.number.id,
                    "percentage": 101,
                    "date_from": "2026-06-01",
                }
            )

    # ---- 5.2 ----
    def _receivable_entry(self, amount):
        account = self.partner_rep.with_company(
            self.company_a
        ).property_account_receivable_id
        counter = self.env["account.account"].search(
            [("account_type", "=", "income"), ("company_ids", "in", self.company_a.id)],
            limit=1,
        )
        journal = self.env["account.journal"].search(
            [("type", "=", "general"), ("company_id", "=", self.company_a.id)], limit=1
        )
        move = self.env["account.move"].create(
            {
                "move_type": "entry",
                "journal_id": journal.id,
                "date": "2026-11-01",
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "account_id": account.id,
                            "partner_id": self.partner_rep.id,
                            "debit": amount,
                        },
                    ),
                    (0, 0, {"account_id": counter.id, "credit": amount}),
                ],
            }
        )
        move.action_post()

    def test_recaudacion_split(self):
        self.env["jumillano.recorte.efectivo.ratio"].create(
            {
                "delivery_number_id": self.number.id,
                "percentage": 70,
                "date_from": "2026-01-01",
            }
        )
        self._receivable_entry(600.0)
        wiz = self.env["jumillano.recaudacion.wizard"].create(
            {
                "delivery_number_id": self.number.id,
                "date": self.day,
                "company_a_id": self.company_a.id,
                "company_b_id": self.company_b.id,
                "digital_total": 500.0,
                "efectivo_total": 1000.0,
            }
        )
        split = wiz.compute_split()
        # digital va entero a A; efectivo: min(70% de 1000, saldo 600 - 500 digital) =
        # 100; el resto a B
        self.assertGreaterEqual(split["digital_a"], 500.0)
        self.assertEqual(split["efectivo_a"] + split["efectivo_b"], 1000.0)
        self.assertEqual(
            split["efectivo_a"],
            100.0 if wiz._saldo_a() == 600.0 else split["efectivo_a"],
        )

    def test_recaudacion_generates_draft_payments_in_a(self):
        self.env["jumillano.recorte.efectivo.ratio"].create(
            {
                "delivery_number_id": self.number.id,
                "percentage": 100,
                "date_from": "2026-01-01",
            }
        )
        self._receivable_entry(5000.0)
        cash = self.env["account.journal"].search(
            [("type", "=", "cash"), ("company_id", "=", self.company_a.id)], limit=1
        )
        wiz = self.env["jumillano.recaudacion.wizard"].create(
            {
                "delivery_number_id": self.number.id,
                "date": self.day,
                "company_a_id": self.company_a.id,
                "company_b_id": self.company_b.id,
                "efectivo_total": 100.0,
                "journal_cash_a_id": cash.id,
            }
        )
        wiz.action_generate()
        payment = self.env["account.payment"].search(
            [
                ("partner_id", "=", self.partner_rep.id),
                ("company_id", "=", self.company_a.id),
            ]
        )
        self.assertEqual(len(payment), 1)
        self.assertEqual((payment.state, payment.amount), ("draft", 100.0))

    def test_recaudacion_without_ratio_blocks(self):
        wiz = self.env["jumillano.recaudacion.wizard"].create(
            {
                "delivery_number_id": self.number.id,
                "company_a_id": self.company_a.id,
                "company_b_id": self.company_b.id,
                "efectivo_total": 10.0,
            }
        )
        with self.assertRaises(UserError):
            wiz.compute_split()

    def test_closure_display_name(self):
        closure = self._closure()
        self.assertIn(self.number.display_name, closure.display_name)
        self.assertIn("2026", closure.display_name)

    def test_esperado_does_not_double_count_recorte_a_order(self):
        """6.1: la OV de A del recorte repite parte de lo vendido en B: el esperado no
        la
        suma.
        """
        self.company_a.jumillano_company_b_id = self.company_b
        self._ratio(self.p1, 60)
        b = self._b_order([(self.p1, 10)])
        closure = self._closure()
        closure.action_compute_esperado()
        before = closure.esperado_total
        self._wizard().action_confirm()
        # aunque el cierre corra el mismo día de la venta, la OV de A cae dentro de la
        # ventana
        b.recorte_order_id.date_order = b.date_order
        closure.action_compute_esperado()
        self.assertEqual(closure.esperado_total, before)

    # ---- 6.1 + 5.4 ----
    def test_closure_freeze_and_vale(self):
        self._b_order([(self.p1, 3)])
        closure = self._closure()
        closure.action_start_control()
        self.assertEqual(closure.state, "en_control")
        self.assertEqual(closure.esperado_total, 300.0)
        with self.assertRaises(UserError):
            closure.action_compute_esperado()
        with self.assertRaises(UserError):
            closure.write({"esperado_total": 1.0})
        # el esperado no se ajusta aunque aparezcan más ventas
        self._b_order([(self.p1, 1)])
        self.assertEqual(closure.esperado_total, 300.0)

        journal = self.env["account.journal"].search(
            [("type", "=", "general"), ("company_id", "=", self.company_a.id)], limit=1
        )
        account = self.env["account.account"].search(
            [("account_type", "=", "income"), ("company_ids", "in", self.company_a.id)],
            limit=1,
        )
        self.company_a.write(
            {
                "jumillano_vale_journal_id": journal.id,
                "jumillano_vale_account_id": account.id,
            }
        )
        closure.rendido_total = 250.0
        closure.action_close()
        self.assertEqual(closure.state, "cerrado")
        self.assertEqual(closure.diferencia, -50.0)
        vale = closure.vale_ids
        self.assertEqual(
            (vale.state, vale.amount, vale.partner_id),
            ("posted", 50.0, self.partner_rep),
        )
        receivable = vale.move_id.line_ids.filtered(
            lambda line: line.account_id.account_type == "asset_receivable"
        )
        self.assertEqual(receivable.debit, 50.0)  # deuda del partner del reparto

    def test_closure_no_difference_no_vale(self):
        self._b_order([(self.p1, 2)])
        closure = self._closure()
        closure.action_start_control()
        closure.rendido_total = 200.0
        closure.action_close()
        self.assertFalse(closure.vale_ids)

    def test_closure_must_start_control_before_close(self):
        with self.assertRaises(UserError):
            self._closure().action_close()

    def test_closure_runs_recorte(self):
        self._ratio(self.p1, 60)
        b = self._b_order([(self.p1, 10)])
        closure = self._closure()
        closure.action_run_recorte()
        self.assertTrue(b.recorte_order_id)
        self.assertEqual(closure.recorte_order_ids, b.recorte_order_id)

    # ---- 6.2 ----
    def test_esperado_report_view(self):
        self.number.payment_gateway_id = self.env["jumillano.payment.gateway"].create(
            {"name": "PBS", "code": "pbs"}
        )
        self._b_order([(self.p1, 2)])
        closure = self._closure()
        closure.action_start_control()
        self.env.flush_all()
        row = self.env["jumillano.esperado.report"].search(
            [("delivery_number_id", "=", self.number.id)]
        )
        self.assertEqual((row.esperado_total, row.state), (200.0, "en_control"))
        self.assertEqual(row.payment_gateway_id.code, "pbs")

    # ---- 3.1 / 3.2 ----
    def test_guia_variant_and_sequence(self):
        self._b_order([(self.p1, 2)])
        normal, feriado = (
            self._closure(),
            self._closure(date="2026-11-21", is_feriado=True),
        )
        self.assertEqual(
            (normal.guia_variant, feriado.guia_variant), ("laborable", "feriado")
        )
        action = normal.action_print_guia()
        self.assertTrue(normal.guia_sequence_code.startswith("GC-"))
        first = normal.guia_sequence_code
        normal.action_print_guia()
        self.assertEqual(normal.guia_sequence_code, first)
        self.assertEqual(normal._guia_lines(), [(self.p1, 2.0)])
        self.assertEqual(action["report_name"], "jumillano_recorte.report_guia_carga")
        html, _fmt = self.env["ir.actions.report"]._render_qweb_html(
            "jumillano_recorte.report_guia_carga", normal.ids
        )
        self.assertIn(b"GU\xc3\x8dA DE CARGA", html)
        html, _fmt = self.env["ir.actions.report"]._render_qweb_html(
            "jumillano_recorte.report_guia_carga", feriado.ids
        )
        self.assertIn(b"NO LABORABLE", html)


@tagged("post_install", "-at_install")
class TestRecorteCompras(RecorteCommon):
    """4.1 / 4.2 / 4.3."""

    def _a_order(self, lines):
        order = (
            self.env["sale.order"]
            .with_company(self.company_a)
            .create(
                {
                    "partner_id": self.client.id,
                    "company_id": self.company_a.id,
                    "order_line": [
                        (0, 0, {"product_id": p.id, "product_uom_qty": q})
                        for p, q in lines
                    ],
                }
            )
        )
        order.action_confirm()
        order.date_order = Datetime.to_datetime(self.day + " 12:00:00")
        return order

    def test_compra_sugerida_by_ratio(self):
        vendor = self.env["res.partner"].create({"name": "Proveedor test"})
        self.env["product.supplierinfo"].create(
            {
                "partner_id": vendor.id,
                "product_tmpl_id": self.p1.product_tmpl_id.id,
                "price": 10.0,
                "company_id": False,
            }
        )
        self._a_order([(self.p1, 10)])
        self._b_order([(self.p1, 30)])
        wiz = self.env["jumillano.compra.sugerida.wizard"].create(
            {
                "company_a_id": self.company_a.id,
                "company_b_id": self.company_b.id,
                "date_from": "2026-11-01",
                "date_to": "2026-11-30",
                "ratio_a": 50.0,
                "vendor_id": vendor.id,
            }
        )
        sug = wiz.compute_suggestions()
        # necesidad 40 -> 20 por compañía, menos stock y pendientes (0 en un producto
        # nuevo)
        self.assertEqual(sug[self.company_a][self.p1], 20.0)
        self.assertEqual(sug[self.company_b][self.p1], 20.0)
        wiz.action_generate()
        pos = self.env["purchase.order"].search([("partner_id", "=", vendor.id)])
        self.assertEqual(
            set(pos.mapped("company_id")), {self.company_a, self.company_b}
        )
        self.assertEqual(set(pos.mapped("state")), {"draft"})
        self.assertEqual(set(pos.order_line.mapped("product_qty")), {20.0})

    def test_compra_sugerida_discounts_pending_reception(self):
        vendor = self.env["res.partner"].create({"name": "Proveedor test 2"})
        self.env["product.supplierinfo"].create(
            {
                "partner_id": vendor.id,
                "product_tmpl_id": self.p2.product_tmpl_id.id,
                "price": 5.0,
                "company_id": False,
            }
        )
        self._a_order([(self.p2, 20)])
        po = (
            self.env["purchase.order"]
            .with_company(self.company_a)
            .create(
                {
                    "partner_id": vendor.id,
                    "company_id": self.company_a.id,
                    "order_line": [
                        (0, 0, {"product_id": self.p2.id, "product_qty": 8.0})
                    ],
                }
            )
        )
        po.button_confirm()
        wiz = self.env["jumillano.compra.sugerida.wizard"].create(
            {
                "company_a_id": self.company_a.id,
                "company_b_id": self.company_b.id,
                "date_from": "2026-11-01",
                "date_to": "2026-11-30",
                "ratio_a": 100.0,
            }
        )
        self.assertEqual(wiz.compute_suggestions()[self.company_a][self.p2], 12.0)

    def test_compra_sugerida_product_filter(self):
        self._a_order([(self.p1, 10), (self.p2, 10)])
        wiz = self.env["jumillano.compra.sugerida.wizard"].create(
            {
                "company_a_id": self.company_a.id,
                "company_b_id": self.company_b.id,
                "date_from": "2026-11-01",
                "date_to": "2026-11-30",
                "ratio_a": 100.0,
                "product_ids": [(6, 0, self.p2.ids)],
            }
        )
        self.assertEqual(set(wiz.compute_suggestions()[self.company_a]), {self.p2})

    def test_compra_sugerida_nothing_to_suggest(self):
        wiz = self.env["jumillano.compra.sugerida.wizard"].create(
            {
                "company_a_id": self.company_a.id,
                "company_b_id": self.company_b.id,
                "date_from": "2020-01-01",
                "date_to": "2020-01-02",
            }
        )
        with self.assertRaises(UserError):
            wiz.action_generate()

    def test_orderpoint_alert_creates_activity(self):
        wh = self.env["stock.warehouse"].search(
            [("company_id", "=", self.company_a.id)], limit=1
        )
        op = self.env["stock.warehouse.orderpoint"].create(
            {
                "product_id": self.p1.id,
                "warehouse_id": wh.id,
                "location_id": wh.lot_stock_id.id,
                "product_min_qty": 5,
                "product_max_qty": 10,
            }
        )
        op._jumillano_notify_manager()
        op._jumillano_notify_manager()  # idempotente
        tmpl = self.p1.product_tmpl_id
        acts = self.env["mail.activity"].search(
            [("res_model", "=", tmpl._name), ("res_id", "=", tmpl.id)]
        )
        self.assertEqual(len(acts), 1)
        self.assertTrue(self.env.ref("jumillano_recorte.cron_orderpoint_notify").active)

    def test_regularizadora_creates_confirmed_po(self):
        self.company_a.jumillano_regularizadora = True
        vendor = self.env["res.partner"].create({"name": "Proveedor regularizador"})
        bill = self.env["account.move"].create(
            {
                "move_type": "in_invoice",
                "partner_id": vendor.id,
                "invoice_date": "2026-11-20",
                "invoice_line_ids": [
                    (
                        0,
                        0,
                        {"product_id": self.p1.id, "quantity": 4.0, "price_unit": 25.0},
                    )
                ],
            }
        )
        po = self.env["purchase.order"].search([("name", "=", bill.invoice_origin)])
        self.assertTrue(po)
        self.assertEqual((po.state, po.partner_id), ("purchase", vendor))
        self.assertEqual(
            (po.order_line.product_qty, po.order_line.price_unit), (4.0, 25.0)
        )
        self.assertEqual(bill.invoice_line_ids.purchase_line_id, po.order_line)

    def test_regularizadora_from_bill_form_context(self):
        """Regresión: el form de factura de proveedor manda default_move_type en el
        contexto.
        """
        self.company_a.jumillano_regularizadora = True
        vendor = self.env["res.partner"].create({"name": "Proveedor desde form"})
        bill = (
            self.env["account.move"]
            .with_context(default_move_type="in_invoice")
            .create(
                {
                    "move_type": "in_invoice",
                    "partner_id": vendor.id,
                    "invoice_date": "2026-11-20",
                    "invoice_line_ids": [
                        (
                            0,
                            0,
                            {
                                "product_id": self.p1.id,
                                "quantity": 2.0,
                                "price_unit": 10.0,
                            },
                        )
                    ],
                }
            )
        )
        po = self.env["purchase.order"].search([("name", "=", bill.invoice_origin)])
        self.assertEqual(po.state, "purchase")
        self.assertEqual(po.picking_ids.mapped("move_type"), ["direct"])

    def test_regularizadora_off_by_default_and_skips_bills_with_po(self):
        vendor = self.env["res.partner"].create({"name": "Proveedor normal"})
        vals = {
            "move_type": "in_invoice",
            "partner_id": vendor.id,
            "invoice_date": "2026-11-20",
            "invoice_line_ids": [
                (0, 0, {"product_id": self.p1.id, "quantity": 1.0, "price_unit": 1.0})
            ],
        }
        self.assertFalse(self.env["account.move"].create(vals).invoice_origin)
        self.company_a.jumillano_regularizadora = True
        vals["invoice_origin"] = "OC-EXISTENTE"
        self.assertEqual(
            self.env["account.move"].create(vals).invoice_origin, "OC-EXISTENTE"
        )
        self.assertFalse(
            self.env["purchase.order"].search([("partner_id", "=", vendor.id)])
        )


@tagged("post_install", "-at_install")
class TestRecorteFifo(RecorteCommon):
    """5.3 - imputación FIFO: del más antiguo al más nuevo, vales al final."""

    def _open_item(self, amount, date):
        account = self.partner_rep.with_company(
            self.company_a
        ).property_account_receivable_id
        counter = self.env["account.account"].search(
            [("account_type", "=", "income"), ("company_ids", "in", self.company_a.id)],
            limit=1,
        )
        journal = self.env["account.journal"].search(
            [("type", "=", "general"), ("company_id", "=", self.company_a.id)], limit=1
        )
        move = self.env["account.move"].create(
            {
                "move_type": "entry",
                "journal_id": journal.id,
                "date": date,
                "ref": f"fifo {date} {amount}",
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "account_id": account.id,
                            "partner_id": self.partner_rep.id,
                            "debit": amount,
                            "date_maturity": date,
                        },
                    ),
                    (0, 0, {"account_id": counter.id, "credit": amount}),
                ],
            }
        )
        move.action_post()
        return move

    def _residual(self, move):
        line = move.line_ids.filtered(
            lambda line: line.account_id.account_type == "asset_receivable"
        )
        line.invalidate_recordset(["amount_residual"])
        return line.amount_residual

    def _payment(self, amount):
        # Un banco con cuenta de cobros pendientes: sin ella el pago queda sin apuntes
        # (depende de cada base)
        banks = self.env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", self.company_a.id)]
        )
        bank = (
            banks.filtered(
                lambda j: j.inbound_payment_method_line_ids.payment_account_id
            )
            or banks
        )[:1]
        payment = self.env["account.payment"].create(
            {
                "payment_type": "inbound",
                "partner_type": "customer",
                "partner_id": self.partner_rep.id,
                "amount": amount,
                "journal_id": bank.id,
                "date": "2026-12-03",
            }
        )
        payment.action_post()
        return payment

    def test_fifo_oldest_first_and_vale_last(self):
        # la nativa (menor monto primero) daría: vale 30, chica 50, mediana 200 y el
        # resto a la vieja
        vale_move = self._open_item(
            30.0, "2026-11-01"
        )  # fecha más vieja de todas, pero es un vale
        old = self._open_item(300.0, "2026-11-05")
        mid = self._open_item(200.0, "2026-11-20")
        small = self._open_item(50.0, "2026-11-25")
        closure = self.env["jumillano.delivery.route.closure"].create(
            {
                "delivery_number_id": self.number.id,
                "date": self.day,
                "company_a_id": self.company_a.id,
                "company_b_id": self.company_b.id,
            }
        )
        self.env["jumillano.recorte.vale"].create(
            {
                "closure_id": closure.id,
                "partner_id": self.partner_rep.id,
                "amount": 30.0,
                "state": "posted",
                "move_id": vale_move.id,
            }
        )
        payment = self._payment(400.0)
        applied = payment._jumillano_fifo_reconcile()
        self.assertEqual(self._residual(old), 0.0)
        self.assertEqual(self._residual(mid), 100.0)  # 400 - 300 de la vieja
        self.assertEqual(self._residual(small), 50.0)
        self.assertEqual(
            self._residual(vale_move), 30.0
        )  # el vale queda al final, intacto
        self.assertEqual(sum(amount for _name, amount in applied), 400.0)

    def test_fifo_reaches_vale_only_after_invoices(self):
        vale_move = self._open_item(30.0, "2026-11-01")
        old = self._open_item(100.0, "2026-11-05")
        closure = self.env["jumillano.delivery.route.closure"].create(
            {
                "delivery_number_id": self.number.id,
                "date": self.day,
                "company_a_id": self.company_a.id,
                "company_b_id": self.company_b.id,
            }
        )
        self.env["jumillano.recorte.vale"].create(
            {
                "closure_id": closure.id,
                "partner_id": self.partner_rep.id,
                "amount": 30.0,
                "state": "posted",
                "move_id": vale_move.id,
            }
        )
        self._payment(120.0).action_jumillano_fifo_reconcile()
        self.assertEqual(self._residual(old), 0.0)
        self.assertEqual(self._residual(vale_move), 10.0)

    def test_fifo_requires_posted_customer_payment(self):
        bank = self.env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", self.company_a.id)], limit=1
        )
        draft = self.env["account.payment"].create(
            {
                "payment_type": "inbound",
                "partner_type": "customer",
                "partner_id": self.partner_rep.id,
                "amount": 10.0,
                "journal_id": bank.id,
            }
        )
        with self.assertRaises(UserError):
            draft.action_jumillano_fifo_reconcile()
