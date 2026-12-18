from odoo.exceptions import UserError
from odoo.fields import Date
from odoo.tests import tagged

from .common import RecorteCommon


@tagged("post_install", "-at_install")
class TestRecorteGeneralRatio(RecorteCommon):
    """Ratio general por reparto (sin partner) y carga masiva (T18032, review 1.1)."""

    def _general(self, product, pct, date_from="2026-01-01", route=None):
        return self.env["jumillano.recorte.ratio"].create(
            {
                "delivery_number_id": (route or self.number).id,
                "product_id": product.id,
                "percentage": pct,
                "date_from": date_from,
            }
        )

    def test_general_ratio_applies_to_any_partner(self):
        self._general(self.p1, 40)
        Ratio = self.env["jumillano.recorte.ratio"]
        for partner in (self.client, self.client2):
            self.assertEqual(Ratio.get_ratio(self.number, partner, self.p1, "2026-06-01"), 40)

    def test_partner_ratio_has_priority_over_general(self):
        self._general(self.p1, 40)
        self._ratio(self.p1, 70)
        Ratio = self.env["jumillano.recorte.ratio"]
        self.assertEqual(Ratio.get_ratio(self.number, self.client, self.p1, "2026-06-01"), 70)
        self.assertEqual(Ratio.get_ratio(self.number, self.client2, self.p1, "2026-06-01"), 40)

    def test_general_does_not_close_partner_row(self):
        partner_row = self._ratio(self.p1, 70)
        self._general(self.p1, 40, date_from="2026-02-01")
        self.assertFalse(partner_row.date_to)

    def test_general_vigencia_closes_previous_general(self):
        old = self._general(self.p1, 40)
        self._general(self.p1, 45, date_from="2026-03-01")
        self.assertEqual(old.date_to, Date.to_date("2026-02-28"))

    def test_cierre_uses_general_ratio_for_all_clients(self):
        self.number.recorte_partner_ids = False
        self._general(self.p1, 50)
        self._b_order([(self.p1, 10)])
        self._b_order([(self.p1, 20)], partner=self.client2)
        self._wizard().action_confirm()
        a_orders = self.env["sale.order"].search(
            [
                ("company_id", "=", self.company_a.id),
                ("partner_id", "in", (self.client | self.client2).ids),
            ]
        )
        self.assertEqual(len(a_orders), 2)
        self.assertEqual(sorted(a_orders.mapped("order_line.product_uom_qty")), [5, 10])

    def test_mass_wizard_all_routes(self):
        other = self.env["delivery.route.number"].create({})
        Wizard = self.env["jumillano.recorte.ratio.mass.wizard"]
        wiz = Wizard.create(
            {
                "product_ids": [(6, 0, (self.p1 | self.p2).ids)],
                "percentage": 30,
                "date_from": "2026-01-01",
                "scope": "all",
            }
        )
        wiz.action_apply()
        Ratio = self.env["jumillano.recorte.ratio"]
        for route in (self.number, other):
            for product in (self.p1, self.p2):
                self.assertEqual(Ratio.get_ratio(route, self.client, product, "2026-06-01"), 30)

    def test_mass_wizard_by_category_and_manual(self):
        category = self.env["delivery.route.number.category"].create({"name": "Cat T18032"})
        in_cat = self.env["delivery.route.number"].create({"category_id": category.id})
        out_cat = self.env["delivery.route.number"].create({})
        Wizard = self.env["jumillano.recorte.ratio.mass.wizard"]
        Wizard.create(
            {
                "product_ids": [(6, 0, self.p1.ids)],
                "percentage": 20,
                "date_from": "2026-01-01",
                "scope": "category",
                "category_ids": [(6, 0, category.ids)],
            }
        ).action_apply()
        Ratio = self.env["jumillano.recorte.ratio"]
        self.assertEqual(Ratio.get_ratio(in_cat, self.client, self.p1, "2026-06-01"), 20)
        self.assertIsNone(Ratio.get_ratio(out_cat, self.client, self.p1, "2026-06-01"))
        Wizard.create(
            {
                "product_ids": [(6, 0, self.p1.ids)],
                "percentage": 10,
                "date_from": "2026-01-01",
                "scope": "manual",
                "delivery_number_ids": [(6, 0, out_cat.ids)],
            }
        ).action_apply()
        self.assertEqual(Ratio.get_ratio(out_cat, self.client, self.p1, "2026-06-01"), 10)

    def test_mass_wizard_without_routes_fails(self):
        wiz = self.env["jumillano.recorte.ratio.mass.wizard"].create(
            {
                "product_ids": [(6, 0, self.p1.ids)],
                "percentage": 10,
                "scope": "manual",
            }
        )
        with self.assertRaises(UserError):
            wiz.action_apply()


@tagged("post_install", "-at_install")
class TestPartnerCompanyGroup(RecorteCommon):
    """Agrupador de empresas en el partner (T18032, review 1.2): un cliente con
    ``company_id`` = A se usa en B (OV, factura y pago) y la visibilidad respeta el
    grupo."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.group = cls.env["res.company.group"].create(
            {"name": "Grupo Jumillano test", "company_ids": [(6, 0, (cls.company_a | cls.company_b).ids)]}
        )
        cls.company_c = cls.env["res.company"].create({"name": "Compañía ajena test"})
        cls.partner_a = cls.env["res.partner"].create(
            {"name": "Cliente solo A", "company_id": cls.company_a.id}
        )
        cls.env.user.company_ids |= cls.company_b | cls.company_c
        # B tiene plan de cuentas propio (el de AR se carga al crear la compañía, pero
        # sin diarios de venta/banco): la contabilidad se prueba con la cuenta a cobrar
        # de cada compañía.
        Journal = cls.env["account.journal"].with_company(cls.company_b)
        cls.sale_journal_b = Journal.create(
            {"name": "Ventas B test", "type": "sale", "code": "VBT", "company_id": cls.company_b.id}
        )
        cls.bank_journal_b = Journal.create(
            {"name": "Banco B test", "type": "bank", "code": "BBT", "company_id": cls.company_b.id}
        )

    def _order_b(self, partner):
        return (
            self.env["sale.order"]
            .with_company(self.company_b)
            .create(
                {
                    "partner_id": partner.id,
                    "company_id": self.company_b.id,
                    "order_line": [(0, 0, {"product_id": self.p1.id, "product_uom_qty": 1})],
                }
            )
        )

    def test_partner_of_a_without_group_cannot_sell_in_b(self):
        with self.assertRaises(UserError):
            self._order_b(self.partner_a)

    def test_partner_of_a_with_group_sells_in_b(self):
        self.partner_a.company_group_id = self.group
        order = self._order_b(self.partner_a)
        order.action_confirm()
        self.assertEqual(order.company_id, self.company_b)
        self.assertEqual(order.partner_id, self.partner_a)

    def test_invoice_in_b_for_partner_of_a_with_group(self):
        self.partner_a.company_group_id = self.group
        order = self._order_b(self.partner_a)
        order.action_confirm()
        journal = self.sale_journal_b
        Account = self.env["account.account"].with_company(self.company_b)
        income = Account.create(
            {
                "name": "Ventas B test",
                "code": "410001",
                "account_type": "income",
                "company_ids": [(6, 0, self.company_b.ids)],
            }
        )
        receivable_b = Account.create(
            {
                "name": "Deudores B test",
                "code": "110001",
                "account_type": "asset_receivable",
                "reconcile": True,
                "company_ids": [(6, 0, self.company_b.ids)],
            }
        )
        # Propiedad por compañía: el mismo cliente tiene su cuenta a cobrar en B
        self.partner_a.with_company(self.company_b).property_account_receivable_id = (
            receivable_b
        )
        move = (
            self.env["account.move"]
            .with_company(self.company_b)
            .create(
                {
                    "move_type": "out_invoice",
                    "partner_id": self.partner_a.id,
                    "company_id": self.company_b.id,
                    "journal_id": journal.id,
                    "invoice_line_ids": [
                        (
                            0,
                            0,
                            {
                                "name": "x",
                                "quantity": 1,
                                "price_unit": 10,
                                "account_id": income.id,
                            },
                        )
                    ],
                }
            )
        )
        self.assertEqual(move.partner_id, self.partner_a)
        self.assertEqual(move.company_id, self.company_b)
        # La cuenta a cobrar es la de B (propiedad por compañía), no la de A
        receivable = move.line_ids.filtered(
            lambda line: line.account_id.account_type == "asset_receivable"
        )
        self.assertTrue(receivable)
        self.assertEqual(receivable.account_id, receivable_b)
        self.assertEqual(receivable.company_id, self.company_b)
        payment = (
            self.env["account.payment"]
            .with_company(self.company_b)
            .create(
                {
                    "payment_type": "inbound",
                    "partner_type": "customer",
                    "partner_id": self.partner_a.id,
                    "amount": 10,
                    "company_id": self.company_b.id,
                    "journal_id": self.bank_journal_b.id,
                }
            )
        )
        self.assertEqual(payment.company_id, self.company_b)

    def test_visibility_follows_group(self):
        Partner = self.env["res.partner"]
        shared = Partner.create({"name": "Compartido grupo", "company_group_id": self.group.id})
        plain_shared = Partner.create({"name": "Compartido sin grupo"})
        user = self.env["res.users"].create(
            {
                "name": "Usuario C",
                "login": "user_c_t18032",
                "company_id": self.company_c.id,
                "company_ids": [(6, 0, self.company_c.ids)],
                "group_ids": [(6, 0, [self.env.ref("base.group_user").id])],
            }
        )
        env_c = self.env(user=user, context={"allowed_company_ids": [self.company_c.id]})
        visible = env_c["res.partner"].search(
            [("id", "in", (shared | self.partner_a | plain_shared).ids)]
        )
        self.assertIn(plain_shared, visible, "Sin agrupador rige la regla estándar")
        self.assertNotIn(shared, visible, "Compartido con agrupador: solo su grupo")
        self.assertNotIn(self.partner_a, visible)

        self.partner_a.company_group_id = self.group
        user_b = self.env["res.users"].create(
            {
                "name": "Usuario B",
                "login": "user_b_t18032",
                "company_id": self.company_b.id,
                "company_ids": [(6, 0, self.company_b.ids)],
                "group_ids": [(6, 0, [self.env.ref("base.group_user").id])],
            }
        )
        env_b = self.env(user=user_b, context={"allowed_company_ids": [self.company_b.id]})
        visible_b = env_b["res.partner"].search(
            [("id", "in", (shared | self.partner_a).ids)]
        )
        self.assertEqual(visible_b, shared | self.partner_a)

    def test_group_propagates_to_children(self):
        self.partner_a.company_group_id = self.group
        child = self.env["res.partner"].create(
            {"name": "Contacto", "parent_id": self.partner_a.id}
        )
        self.assertEqual(child.company_group_id, self.group)

    def test_intake_check_accepts_group(self):
        self.partner_a.company_group_id = self.group
        self.partner_a.customer_code = "T18032-GRP"
        self.partner_a.requiere_comprobante = False
        self.company_a.jumillano_company_b_id = self.company_b
        Delivery = self.env["ivess.operation.delivery"]
        self.assertIsNone(
            Delivery._recorte_check_partner_company({"codigo_cliente": "T18032-GRP"})
        )
        self.partner_a.company_group_id = False
        self.assertIn(
            "error",
            Delivery._recorte_check_partner_company({"codigo_cliente": "T18032-GRP"}),
        )
