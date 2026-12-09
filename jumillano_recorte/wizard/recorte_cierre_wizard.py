from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from odoo import fields, models
from odoo.exceptions import UserError


class JumillanoRecorteCierreWizard(models.TransientModel):
    """2.2/2.3 - Cierre del recorte: OV en A + neutralización de stock en B."""

    _name = "jumillano.recorte.cierre.wizard"
    _description = "Cierre del recorte"

    closure_id = fields.Many2one("jumillano.delivery.route.closure")
    delivery_number_id = fields.Many2one(
        "delivery.route.number", string="Reparto", required=True
    )
    date = fields.Date(required=True, default=fields.Date.context_today)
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
    is_feriado = fields.Boolean(
        string="Día no laborable", help="3.1: si está marcado no se crea nada."
    )
    post_invoice = fields.Boolean(string="Confirmar factura (CAE)", default=True)
    result_message = fields.Text(readonly=True)

    # ---- R3: redondeo por reparto+producto, el residuo queda en B ----
    @staticmethod
    def _round_qty(value, precision=0):
        quant = Decimal(1).scaleb(-precision)
        return float(Decimal(str(value)).quantize(quant, rounding=ROUND_HALF_UP))

    def _split_quantities(self, partner, totals):
        """totals {product: qty_total} de un partner -> {product: (qty_a, qty_b,
        ratio)}. A
        + B == total siempre.
        """
        Ratio = self.env["jumillano.recorte.ratio"]
        result = {}
        for product, total in totals.items():
            pct = Ratio.get_ratio(self.delivery_number_id, partner, product, self.date)
            if pct is None:
                continue
            qty_a = min(self._round_qty(total * (100 - pct) / 100), total)
            result[product] = (qty_a, total - qty_a, pct)
        return result

    def _b_orders(self):
        """OV de B del día de los partners a recortar. El resto de las ventas queda 100
        %
        en B.
        """
        closure = self.closure_id or self.env["jumillano.delivery.route.closure"].new(
            {"delivery_number_id": self.delivery_number_id, "date": self.date}
        )
        partners = self.delivery_number_id.recorte_partner_ids.commercial_partner_id
        return closure._day_orders(self.company_b_id).filtered(
            lambda o: not o.recorte_order_id
            and o.partner_id.commercial_partner_id in partners
        )

    def action_confirm(self):
        self.ensure_one()
        # 7.1 / R1
        (self.company_a_id | self.company_b_id)._jumillano_check_intercompany()
        if self.is_feriado:
            return self._notify(
                self.env._("Día no laborable: no se creó ningún documento.")
            )
        if not self.delivery_number_id.recorte_partner_ids:
            raise UserError(self.env._("El reparto no tiene partners a recortar."))
        b_orders = self._b_orders()
        if not b_orders:
            return self._notify(
                self.env._(
                    "No hay OV de B pendientes de recorte para los partners a recortar "
                    "de ese reparto y fecha."
                )
            )

        done_pickings = b_orders.picking_ids.filtered(lambda p: p.state == "done")
        if done_pickings:
            raise UserError(
                self.env._(
                    "Hay remitos de B ya validados (%s): el stock contable de B ya se "
                    "descontó. "
                    "Neutralizar esos remitos antes de recortar.",
                    ", ".join(done_pickings.mapped("name")),
                )
            )

        # Cantidades por partner y recorrido; cada partner usa su propio ratio y se
        # factura por separado.
        plan, missing = {}, []
        for partner in b_orders.partner_id.commercial_partner_id:
            partner_orders = b_orders.filtered(
                lambda o, partner=partner: o.partner_id.commercial_partner_id == partner
            )
            for route in partner_orders.delivery_route_id:
                orders = partner_orders.filtered(
                    lambda o, route=route: o.delivery_route_id == route
                )
                totals = defaultdict(float)
                for line in orders.order_line.filtered(
                    lambda line: line.product_id and not line.display_type
                ):
                    totals[line.product_id] += line.product_uom_qty
                split = self._split_quantities(partner, totals)
                missing += [
                    f"{partner.display_name}: {p.display_name}"
                    for p in totals
                    if p not in split
                    and f"{partner.display_name}: {p.display_name}" not in missing
                ]
                plan[(partner, route)] = (orders, split)
        if missing:
            raise UserError(
                self.env._(
                    "Falta cargar el ratio de recorte vigente para: %s",
                    ", ".join(missing),
                )
            )

        a_orders = self.env["sale.order"]
        for (partner, route), (orders, split) in plan.items():
            a_order = self._create_a_order(partner, route, split)
            orders.write({"recorte_order_id": a_order.id})
            a_orders |= a_order
        # Un solo remito agregado en B por reparto, con lo que queda en B de todos los
        # partners.
        qty_b = defaultdict(float)
        for _orders, split in plan.values():
            for product, (_qty_a, b, _pct) in split.items():
                qty_b[product] += b
        self._neutralize_b(b_orders, qty_b)
        if self.closure_id:
            self.closure_id.recorte_order_ids = a_orders
        msg = self.env._(
            "OV creadas en %(company)s: %(so)s. Facturas por partner y recorrido: "
            "%(n)s.",
            so=", ".join(a_orders.mapped("name")),
            company=self.company_a_id.name,
            n=len(plan),
        )
        return self._notify(msg, a_orders[:1])

    def _create_a_order(self, partner, route, split):
        lines = [
            (0, 0, {"product_id": product.id, "product_uom_qty": qty_a})
            for product, (qty_a, _qty_b, _pct) in split.items()
            if qty_a > 0
        ]
        if not lines:
            raise UserError(
                self.env._(
                    "Con los ratios vigentes no queda nada para facturar en A a %s.",
                    partner.display_name,
                )
            )
        # La OV se valoriza con la lista de la plantilla día+reparto (pricelist_custom).
        route_pricelist = route.template_delivery_route_id.pricelist_id
        order = (
            self.env["sale.order"]
            .with_company(self.company_a_id)
            .create(
                {
                    "partner_id": partner.id,
                    "company_id": self.company_a_id.id,
                    "delivery_route_id": route.id,
                    **({"pricelist_id": route_pricelist.id} if route_pricelist else {}),
                    "origin": self.env._(
                        "Recorte reparto %(r)s %(d)s",
                        r=self.delivery_number_id.display_name,
                        d=self.date,
                    ),
                    "order_line": lines,
                }
            )
        )
        order.action_confirm()
        picking = order.picking_ids.filtered(
            lambda p: p.state not in ("done", "cancel")
        )
        self._validate_pickings(picking)
        invoice = order._create_invoices()
        if self.post_invoice:
            invoice.action_post()
        return order

    def _validate_pickings(self, pickings):
        for picking in pickings:
            for move in picking.move_ids:
                move.quantity = move.product_uom_qty
            picking.with_context(
                skip_backorder=True,
                skip_sms=True,
                picking_ids_not_to_backorder=picking.ids,
            ).button_validate()

    def _neutralize_b(self, b_orders, qty_b):
        """2.3: los remitos de B no descuentan stock; el residuo sale con un documento
        agregado.
        """
        pending = b_orders.picking_ids.filtered(
            lambda p: p.state not in ("done", "cancel")
        )
        pending.action_cancel()
        warehouse = self.env["stock.warehouse"].search(
            [("company_id", "=", self.company_b_id.id)], limit=1
        )
        if not warehouse:
            raise UserError(self.env._("La compañía B no tiene almacén."))
        moves = [
            (
                0,
                0,
                {
                    "product_id": product.id,
                    "product_uom_qty": qty,
                    "product_uom": product.uom_id.id,
                    "location_id": warehouse.out_type_id.default_location_src_id.id,
                    "location_dest_id": (
                        warehouse.out_type_id.default_location_dest_id.id
                    ),
                    "company_id": self.company_b_id.id,
                },
            )
            for product, qty in qty_b.items()
            if qty > 0
        ]
        if not moves:
            return
        picking = (
            self.env["stock.picking"]
            .with_company(self.company_b_id)
            .create(
                {
                    "picking_type_id": warehouse.out_type_id.id,
                    "company_id": self.company_b_id.id,
                    "origin": self.env._(
                        "Recorte reparto %(r)s %(d)s",
                        r=self.delivery_number_id.display_name,
                        d=self.date,
                    ),
                    "is_recorte_neutralization": True,
                    "location_id": warehouse.out_type_id.default_location_src_id.id,
                    "location_dest_id": (
                        warehouse.out_type_id.default_location_dest_id.id
                    ),
                    "move_ids": moves,
                }
            )
        )
        picking.action_confirm()
        self._validate_pickings(picking)

    def _notify(self, message, order=None):
        self.result_message = message
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
        }
