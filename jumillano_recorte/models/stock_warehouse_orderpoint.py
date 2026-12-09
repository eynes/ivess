from odoo import api, models


class StockWarehouseOrderpoint(models.Model):
    _inherit = "stock.warehouse.orderpoint"

    @api.model
    def _jumillano_cron_notify(self):
        """4.1: el qty_to_order es un campo calculado (no dispara write), por eso se
        revisa
        por cron.
        """
        self.search([("qty_to_order", ">", 0)])._jumillano_notify_manager()

    def _jumillano_notify_manager(self):
        """4.1: avisa al encargado (actividad) en lugar de comprar sola."""
        todo = self.env.ref("mail.mail_activity_data_todo")
        for op in self:
            user = (
                op.product_id.responsible_id
                or op.company_id.sudo().partner_id.user_ids[:1]
                or self.env.ref("base.user_admin")
            )
            # El orderpoint no es mail.thread: la actividad se cuelga del producto.
            template = op.product_id.product_tmpl_id
            summary = self.env._(
                "Reposición necesaria: %(p)s en %(w)s",
                p=op.product_id.display_name,
                w=op.warehouse_id.name,
            )
            domain = [
                ("res_model", "=", template._name),
                ("res_id", "=", template.id),
                ("summary", "=", summary),
                ("user_id", "=", user.id),
            ]
            if self.env["mail.activity"].sudo().search_count(domain):
                continue
            self.env["mail.activity"].sudo().create(
                {
                    "res_model_id": self.env["ir.model"]._get_id(template._name),
                    "res_id": template.id,
                    "activity_type_id": todo.id,
                    "summary": summary,
                    "note": self.env._(
                        "Cantidad a pedir: %(qty)s (mínimo %(min)s, máximo %(max)s).",
                        qty=op.qty_to_order,
                        min=op.product_min_qty,
                        max=op.product_max_qty,
                    ),
                    "user_id": user.id,
                }
            )
