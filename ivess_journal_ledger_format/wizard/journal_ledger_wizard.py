from odoo import fields, models


class JournalLedgerReportWizard(models.TransientModel):
    _inherit = "journal.ledger.report.wizard"

    hide_voucher = fields.Boolean(
        string="Ocultar número de comprobante",
        help="Oculta la columna Comprobante en el PDF, la vista y el Excel.",
    )

    def _prepare_report_journal_ledger(self):
        res = super()._prepare_report_journal_ledger()
        res["hide_voucher"] = self.hide_voucher
        return res
