from collections import defaultdict
from datetime import timedelta

from odoo import fields, models
from odoo.exceptions import UserError


class JumillanoCompraSugeridaWizard(models.TransientModel):
    """4.2 - Sugerido de compra por ratio A/B: borradores de PO en cada compañía."""

    _name = "jumillano.compra.sugerida.wizard"
    _description = "Sugerido de compra A/B"

    company_a_id = fields.Many2one(
        "res.company",
        string="Compañía A",
        required=True,
        default=lambda self: self.env.company._jumillano_main_company(),
    )
    company_b_id = fields.Many2one(
        "res.company",
        string="Compañía B",
        required=True,
        default=lambda self: (
            self.env.company._jumillano_main_company().jumillano_company_b_id
        ),
    )
    date_from = fields.Date(string="Ventas desde", required=True)
    date_to = fields.Date(
        string="Ventas hasta", required=True, default=fields.Date.context_today
    )
    product_ids = fields.Many2many(
        "product.product",
        string="Productos",
        help="Vacío = todos los vendidos en el período.",
    )
    vendor_id = fields.Many2one(
        "res.partner",
        string="Proveedor",
        help="Si se completa, solo productos que ese proveedor vende.",
    )
    ratio_a = fields.Float(
        string="% objetivo en A",
        default=50.0,
        help="Parámetro de esta corrida, no se persiste.",
    )
    result_message = fields.Text(readonly=True)

    def _sold(self, company):
        lines = (
            self.env["sale.order.line"]
            .sudo()
            .search(
                [
                    ("company_id", "=", company.id),
                    ("state", "in", ("sale", "done")),
                    (
                        "order_id.date_order",
                        ">=",
                        fields.Datetime.to_datetime(self.date_from),
                    ),
                    (
                        "order_id.date_order",
                        "<",
                        fields.Datetime.to_datetime(self.date_to) + timedelta(days=1),
                    ),
                    ("product_id", "!=", False),
                ]
            )
        )
        sold = defaultdict(float)
        for line in lines:
            if self._product_allowed(line.product_id):
                sold[line.product_id] += line.product_uom_qty
        return sold

    def _product_allowed(self, product):
        if self.product_ids and product not in self.product_ids:
            return False
        if self.vendor_id and self.vendor_id not in product.seller_ids.partner_id:
            return False
        return True

    def _stock(self, company, product):
        quants = (
            self.env["stock.quant"]
            .sudo()
            .search(
                [
                    ("company_id", "=", company.id),
                    ("product_id", "=", product.id),
                    ("location_id.usage", "=", "internal"),
                ]
            )
        )
        return sum(quants.mapped("quantity"))

    def _pending(self, company, product):
        lines = (
            self.env["purchase.order.line"]
            .sudo()
            .search(
                [
                    ("company_id", "=", company.id),
                    ("product_id", "=", product.id),
                    ("state", "=", "purchase"),
                ]
            )
        )
        return sum(max(line.product_qty - line.qty_received, 0.0) for line in lines)

    def compute_suggestions(self):
        """Devuelve {company: {product: qty}} sin crear nada."""
        self.ensure_one()
        sold_a, sold_b = self._sold(self.company_a_id), self._sold(self.company_b_id)
        out = {self.company_a_id: {}, self.company_b_id: {}}
        for product in set(sold_a) | set(sold_b):
            need = sold_a.get(product, 0.0) + sold_b.get(product, 0.0)
            target = {
                self.company_a_id: need * self.ratio_a / 100,
                self.company_b_id: need * (100 - self.ratio_a) / 100,
            }
            for company, goal in target.items():
                qty = (
                    goal
                    - self._stock(company, product)
                    - self._pending(company, product)
                )
                if qty > 0:
                    out[company][product] = qty
        return out

    def action_generate(self):
        self.ensure_one()
        created, skipped = self.env["purchase.order"], []
        for company, products in self.compute_suggestions().items():
            by_vendor = defaultdict(list)
            for product, qty in products.items():
                seller = product.seller_ids.filtered(
                    lambda s, c=company: not s.company_id or s.company_id == c
                )[:1]
                if not seller:
                    skipped.append(product.display_name)
                    continue
                by_vendor[seller.partner_id].append((product, qty))
            for vendor, items in by_vendor.items():
                created |= (
                    self.env["purchase.order"]
                    .with_company(company)
                    .create(
                        {
                            "partner_id": vendor.id,
                            "company_id": company.id,
                            "order_line": [
                                (
                                    0,
                                    0,
                                    {
                                        "product_id": p.id,
                                        "product_qty": q,
                                        "product_uom_id": p.uom_id.id,
                                    },
                                )
                                for p, q in items
                            ],
                        }
                    )
                )
        if not created and not skipped:
            raise UserError(
                self.env._("No hay nada para sugerir con los datos del período.")
            )
        self.result_message = self.env._(
            "Borradores creados: %(pos)s. Sin proveedor (omitidos): %(sk)s.",
            pos=", ".join(created.mapped("name")) or "-",
            sk=", ".join(sorted(set(skipped))) or "-",
        )
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
        }
