from unittest.mock import patch

from odoo.fields import Datetime
from odoo.tests import TransactionCase

from odoo.addons.jumillano_recorte.models.res_company import INTERCOMPANY_FLAGS


class RecorteCommon(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_a = cls.env.company
        cls.company_b = cls.env["res.company"].create(
            {"name": "Compañía B recorte test"}
        )
        # Una compañía nueva trae intercompany_sync_delivery_receipt activo por defecto
        # (R1 / 7.1)
        cls.company_b.write({f: False for f in INTERCOMPANY_FLAGS})
        # l10n_ar_eynes factura con el diario del usuario según la posición fiscal del
        # partner
        cls.sale_journal = cls.env["account.journal"].search(
            [("type", "=", "sale"), ("company_id", "=", cls.company_a.id)], limit=1
        )
        patcher = patch.object(
            type(cls.env["res.users"]),
            "get_journals_by_fiscal_position",
            lambda self, fpos: cls.sale_journal,
        )
        patcher.start()
        cls.addClassCleanup(patcher.stop)
        cls.fpos = cls.env["account.fiscal.position"].search(
            [("company_id", "=", cls.company_a.id)], limit=1
        )
        cls.partner_rep = cls.env["res.partner"].create(
            {
                "name": "Reparto 12 (partner)",
                "property_account_position_id": cls.fpos.id,
            }
        )
        cls.client = cls.env["res.partner"].create(
            {"name": "Cliente B", "property_account_position_id": cls.fpos.id}
        )
        cls.client2 = cls.env["res.partner"].create(
            {"name": "Cliente B2", "property_account_position_id": cls.fpos.id}
        )
        cls.number = cls.env["delivery.route.number"].create(
            {
                "recorte_partner_id": cls.partner_rep.id,
                "recorte_partner_ids": [(6, 0, cls.client.ids)],
            }
        )
        cls.route = cls.env["delivery.route"].create(
            {"delivery_number_override_id": cls.number.id}
        )
        Product = cls.env["product.product"]
        cls.p1 = Product.create({"name": "Bidón 20L test", "list_price": 100.0})
        cls.p2 = Product.create({"name": "Sifón test", "list_price": 50.0})
        cls.day = "2026-11-20"

    def _b_order(self, lines, partner=None, route=None):
        order = (
            self.env["sale.order"]
            .with_company(self.company_b)
            .create(
                {
                    "partner_id": (partner or self.client).id,
                    "company_id": self.company_b.id,
                    "delivery_route_id": (route or self.route).id,
                    "date_order": Datetime.to_datetime(self.day + " 12:00:00"),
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

    def _ratio(self, product, pct, date_from="2026-01-01", partner=None):
        return self.env["jumillano.recorte.ratio"].create(
            {
                "delivery_number_id": self.number.id,
                "partner_id": (partner or self.client).id,
                "product_id": product.id,
                "percentage": pct,
                "date_from": date_from,
            }
        )

    def _wizard(self, **extra):
        vals = {
            "delivery_number_id": self.number.id,
            "date": self.day,
            "company_a_id": self.company_a.id,
            "company_b_id": self.company_b.id,
            "post_invoice": False,
        }
        vals.update(extra)
        return self.env["jumillano.recorte.cierre.wizard"].create(vals)
