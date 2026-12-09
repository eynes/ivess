from odoo import api, fields, models


class AccountMove(models.Model):
    _inherit = "account.move"

    recorte_source_order_ids = fields.Many2many(
        "sale.order",
        string="OV de B recortadas",
        compute="_compute_recorte_source_order_ids",
        help="2.2: OV de B cuya parte recortada se facturó en este comprobante (A).",
    )

    @api.depends("invoice_origin")
    def _compute_recorte_source_order_ids(self):
        for move in self:
            names = [
                n.strip() for n in (move.invoice_origin or "").split(",") if n.strip()
            ]
            orders = (
                self.env["sale.order"].sudo().search([("name", "in", names)])
                if names
                else self.env["sale.order"]
            )
            move.recorte_source_order_ids = orders.recorte_source_ids

    @api.model_create_multi
    def create(self, vals_list):
        moves = super().create(vals_list)
        if not self.env.context.get("jumillano_skip_regularizadora"):
            moves._jumillano_regularize_purchase()
        return moves

    def _jumillano_regularize_purchase(self):
        """4.3: factura de proveedor sin OC -> OC 'del día' confirmada vinculada como
        origen.
        """
        for move in self:
            if (
                move.move_type != "in_invoice"
                or move.invoice_origin
                or not move.company_id._jumillano_main_company()
                .sudo()
                .jumillano_regularizadora
            ):
                continue
            lines = move.invoice_line_ids.filtered(
                lambda line: line.display_type == "product" and line.product_id
            )
            if not lines or any(line.purchase_line_id for line in lines):
                continue
            # El formulario de factura trae default_move_type='in_invoice' en el
            # contexto: si se hereda, se
            # filtra como default a los remitos de la OC (stock.picking.move_type) y
            # rompe la creación.
            clean_ctx = {
                k: v
                for k, v in self.env.context.items()
                if not k.startswith(("default_", "search_default_"))
            }
            order = (
                self.env(context=clean_ctx)["purchase.order"]
                .with_company(move.company_id)
                .create(
                    {
                        "partner_id": move.partner_id.id,
                        "company_id": move.company_id.id,
                        "date_order": fields.Datetime.now(),
                        "origin": self.env._(
                            "Regularizadora %s", move.name or move.ref or ""
                        ),
                        "order_line": [
                            (
                                0,
                                0,
                                {
                                    "product_id": line.product_id.id,
                                    "name": line.name or line.product_id.display_name,
                                    "product_qty": line.quantity,
                                    "price_unit": line.price_unit,
                                    "product_uom_id": line.product_uom_id.id,
                                    "tax_ids": [(6, 0, line.tax_ids.ids)],
                                },
                            )
                            for line in lines
                        ],
                    }
                )
            )
            order.button_confirm()
            for line, po_line in zip(lines, order.order_line, strict=True):
                line.purchase_line_id = po_line
            move.invoice_origin = order.name
