from odoo import api, fields, models
from odoo.exceptions import UserError


class JumillanoRecorteRatioMassWizard(models.TransientModel):
    """2.1 - Carga masiva: mismo % para uno o más productos en todos los repartos o en
    un grupo (por categoría o a mano). Crea ratios generales (sin partner) con la misma
    vigencia hacia adelante que la carga manual.
    """

    _name = "jumillano.recorte.ratio.mass.wizard"
    _description = "Carga masiva de ratios de recorte"

    product_ids = fields.Many2many(
        "product.product",
        "jumillano_ratio_mass_product_rel",
        "wizard_id",
        "product_id",
        string="Productos",
        required=True,
    )
    percentage = fields.Float(
        string="% que queda en B (R)",
        required=True,
        help="R%: porcentaje recortado que queda en B (0-100). A recibe (100 - R)%.",
    )
    date_from = fields.Date(
        string="Vigente desde", required=True, default=fields.Date.context_today
    )
    scope = fields.Selection(
        [
            ("all", "Todos los repartos"),
            ("category", "Por categoría de reparto"),
            ("manual", "Repartos elegidos"),
        ],
        default="all",
        required=True,
    )
    category_ids = fields.Many2many(
        "delivery.route.number.category",
        "jumillano_ratio_mass_category_rel",
        "wizard_id",
        "category_id",
        string="Categorías",
    )
    delivery_number_ids = fields.Many2many(
        "delivery.route.number",
        "jumillano_ratio_mass_route_rel",
        "wizard_id",
        "delivery_number_id",
        string="Repartos",
    )
    result_message = fields.Text(readonly=True)

    def _target_routes(self):
        Route = self.env["delivery.route.number"]
        if self.scope == "all":
            return Route.search([])
        if self.scope == "category":
            return Route.search([("category_id", "in", self.category_ids.ids)])
        return self.delivery_number_ids

    @api.onchange("scope")
    def _onchange_scope(self):
        self.category_ids = False
        self.delivery_number_ids = False

    def action_apply(self):
        self.ensure_one()
        routes = self._target_routes()
        if not routes:
            raise UserError(self.env._("No hay repartos para aplicar el ratio."))
        Ratio = self.env["jumillano.recorte.ratio"]
        vals_list = [
            {
                "delivery_number_id": route.id,
                "product_id": product.id,
                "percentage": self.percentage,
                "date_from": self.date_from,
            }
            for route in routes
            for product in self.product_ids
        ]
        Ratio.create(vals_list)
        self.result_message = self.env._(
            "Se cargaron %(n)s ratios generales (%(r)s repartos x %(p)s productos).",
            n=len(vals_list),
            r=len(routes),
            p=len(self.product_ids),
        )
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
        }
