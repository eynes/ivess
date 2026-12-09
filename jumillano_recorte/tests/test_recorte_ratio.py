from odoo.exceptions import AccessError, ValidationError
from odoo.fields import Date
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestRecorteRatio(TransactionCase):
    """Requisitos 2.1 del plan: ratio reparto x producto con vigencia hacia
    adelante (no toca lo ya ejecutado) y grupo de seguridad exclusivo."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Route = cls.env["delivery.route.number"]
        cls.route = Route.create({})
        cls.route2 = Route.create({})
        Product = cls.env["product.product"]
        cls.product = Product.create({"name": "Producto recorte 1"})
        cls.product2 = Product.create({"name": "Producto recorte 2"})
        cls.Ratio = cls.env["jumillano.recorte.ratio"]
        cls.partner = cls.env["res.partner"].create({"name": "Cliente ratio"})
        cls.partner2 = cls.env["res.partner"].create({"name": "Cliente ratio 2"})

    def _vals(self, pct, date_from, route=None, product=None, partner=None, **extra):
        return {
            "delivery_number_id": (route or self.route).id,
            "partner_id": (partner or self.partner).id,
            "product_id": (product or self.product).id,
            "percentage": pct,
            "date_from": date_from,
            **extra,
        }

    # --- Prueba de aceptación del plan: 60% reparto/producto vigente hoy ---
    def test_acceptance_ratio_today_feeds_complement(self):
        today = Date.context_today(self.Ratio)
        self.Ratio.create(self._vals(60, today))
        pct = self.Ratio.get_ratio(self.route, self.partner, self.product, today)
        self.assertEqual(pct, 60)
        # 2.2 factura (1 - R) en A: el complemento sale directo del ratio
        self.assertEqual(100 - pct, 40)

    def test_default_date_from_is_today(self):
        vals = self._vals(50, False)
        vals.pop("date_from")
        rec = self.Ratio.create(vals)
        self.assertEqual(rec.date_from, Date.context_today(self.Ratio))

    # --- Vigencia hacia adelante ---
    def test_new_row_closes_previous(self):
        old = self.Ratio.create(self._vals(60, "2026-01-01"))
        new = self.Ratio.create(self._vals(70, "2026-02-01"))
        self.assertEqual(old.date_to, Date.to_date("2026-01-31"))
        self.assertFalse(new.date_to)

    def test_forward_change_does_not_touch_executed_days(self):
        self.Ratio.create(self._vals(60, "2026-01-01"))
        self.Ratio.create(self._vals(70, "2026-02-01"))
        get = self.Ratio.get_ratio
        self.assertEqual(get(self.route, self.partner, self.product, "2026-01-15"), 60)
        self.assertEqual(get(self.route, self.partner, self.product, "2026-01-31"), 60)
        self.assertEqual(get(self.route, self.partner, self.product, "2026-02-01"), 70)
        self.assertEqual(get(self.route, self.partner, self.product, "2026-03-01"), 70)
        self.assertIsNone(get(self.route, self.partner, self.product, "2025-12-31"))

    def test_close_previous_with_closed_range_overlapping_new_start(self):
        old = self.Ratio.create(self._vals(60, "2026-01-01", date_to="2026-02-15"))
        self.Ratio.create(self._vals(70, "2026-02-01"))
        self.assertEqual(old.date_to, Date.to_date("2026-01-31"))

    def test_keys_are_independent(self):
        a = self.Ratio.create(self._vals(60, "2026-01-01"))
        b = self.Ratio.create(self._vals(55, "2026-01-01", route=self.route2))
        c = self.Ratio.create(self._vals(40, "2026-01-01", product=self.product2))
        d = self.Ratio.create(self._vals(30, "2026-01-01", partner=self.partner2))
        self.Ratio.create(self._vals(70, "2026-02-01"))
        self.assertEqual(a.date_to, Date.to_date("2026-01-31"))
        self.assertFalse(b.date_to)
        self.assertFalse(c.date_to)
        self.assertFalse(d.date_to, "Otro partner del mismo reparto no se toca")

    def test_get_ratio_without_data_returns_none(self):
        self.assertIsNone(
            self.Ratio.get_ratio(self.route, self.partner, self.product, "2026-01-01")
        )

    # --- Validaciones ---
    def test_percentage_range(self):
        for pct in (-1, 100.01, 120):
            with self.assertRaises(ValidationError), self.cr.savepoint():
                self.Ratio.create(self._vals(pct, "2026-01-01"))
        for pct in (0, 100):
            self.Ratio.create(self._vals(pct, "2026-01-01", product=self.product2))
            self.Ratio.search([("product_id", "=", self.product2.id)]).unlink()

    def test_overlap_rejected(self):
        self.Ratio.create(self._vals(60, "2026-02-01"))
        with self.assertRaises(ValidationError):
            # Anterior a la vigente abierta pero con fin posterior a su inicio
            self.Ratio.create(self._vals(50, "2026-01-01", date_to="2026-03-01"))

    def test_date_to_before_date_from_rejected(self):
        with self.assertRaises(ValidationError):
            self.Ratio.create(self._vals(60, "2026-02-01", date_to="2026-01-01"))

    # --- Seguridad: grupo exclusivo ---
    def test_security_only_manager_group_edits(self):
        user = self.env["res.users"].create(
            {
                "name": "Usuario recorte",
                "login": "user_recorte_t18032",
                "group_ids": [(6, 0, [self.env.ref("base.group_user").id])],
            }
        )
        manager = user.copy({"name": "Gestor recorte", "login": "mgr_recorte_t18032"})
        manager.group_ids = [
            (4, self.env.ref("jumillano_recorte.group_recorte_manager").id)
        ]
        rec = self.Ratio.create(self._vals(60, "2026-01-01"))

        # Usuario común: lee, no crea ni modifica ni borra
        as_user = self.Ratio.with_user(user)
        self.assertEqual(as_user.browse(rec.id).percentage, 60)
        with self.assertRaises(AccessError):
            as_user.create(self._vals(10, "2026-05-01"))
        with self.assertRaises(AccessError):
            as_user.browse(rec.id).write({"percentage": 5})
        with self.assertRaises(AccessError):
            as_user.browse(rec.id).unlink()

        # Gestor: puede todo
        as_mgr = self.Ratio.with_user(manager)
        new = as_mgr.create(self._vals(80, "2026-05-01"))
        new.write({"percentage": 85})
        self.assertEqual(new.percentage, 85)
        new.unlink()
