from odoo import _, api, fields, models


class UndoSummaryClosingWizard(models.TransientModel):
    _name = "ivess.undo.summary.closing.wizard"
    _description = "Deshacer Cierre Mensual"

    move_id = fields.Many2one(
        comodel_name="account.move",
        string="Asiento Resumen",
        required=True,
        readonly=True,
    )
    closed_count = fields.Integer(string="Comprobantes", compute="_compute_counts")
    netting_count = fields.Integer(string="Neteos", compute="_compute_counts")

    @api.depends("move_id")
    def _compute_counts(self):
        for wizard in self:
            move = wizard.move_id
            wizard.closed_count = len(move._ivess_summary_closed_moves())
            wizard.netting_count = len(move._ivess_summary_netting_moves())

    def action_confirm(self):
        self.ensure_one()
        move = self.move_id.with_context(ivess_undo_confirmed=True)
        move._ivess_check_can_undo_summary()
        # Las cantidades se toman antes de borrar: después ya no existen.
        closed_count = self.closed_count
        netting_count = self.netting_count
        if move.state == "posted":
            move.button_draft()
        move.unlink()
        # El asiento ya no existe: se avisa y se vuelve a la lista de asientos
        # en lugar de dejar abierto el formulario del registro borrado
        # (T15837, razón de revisión 1162).
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "type": "success",
                "title": _("Cierre deshecho"),
                "message": _(
                    "Se eliminó el asiento resumen y se revirtieron "
                    "%(closed)s comprobantes y %(netting)s neteos.",
                    closed=closed_count,
                    netting=netting_count,
                ),
                "sticky": False,
                "next": self.env["ir.actions.actions"]._for_xml_id(
                    "account.action_move_journal_line"
                ),
            },
        }
