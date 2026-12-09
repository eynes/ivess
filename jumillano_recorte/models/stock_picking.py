from odoo import fields, models


class StockPicking(models.Model):
    _inherit = "stock.picking"

    is_recorte_neutralization = fields.Boolean(
        string="Descarga agregada del recorte",
        copy=False,
        help="2.3: documento agregado que descarga el stock contable de B.",
    )
