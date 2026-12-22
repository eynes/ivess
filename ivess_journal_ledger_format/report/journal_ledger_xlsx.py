from odoo import models

# Columna del Excel que trae el número de comprobante (nombre del asiento).
VOUCHER_FIELD = "entry"
RIGHT_FIELDS = ("debit", "credit", "total")
LEFT_FIELDS = ("account_code", "account_name", "label")


class JournalLedgerXlsx(models.AbstractModel):
    _inherit = "report.a_f_r.report_journal_ledger_xlsx"

    def _get_report_columns(self, report):
        columns = super()._get_report_columns(report)
        if report.hide_voucher:
            kept = [c for c in columns.values() if c["field"] != VOUCHER_FIELD]
            columns = dict(enumerate(kept))
        return columns

    def write_array_header(self, report_data):
        """Títulos alineados igual que los datos de su columna."""
        super().write_array_header(report_data)
        formats = report_data["formats"]
        row = report_data["row_pos"] - 1
        for col_pos, column in report_data["columns"].items():
            if column["field"] in RIGHT_FIELDS:
                cell_format = formats["format_header_right"]
            elif column["field"] in LEFT_FIELDS:
                cell_format = formats["format_header_left"]
            else:
                continue
            report_data["sheet"].write(row, col_pos, column["header"], cell_format)
