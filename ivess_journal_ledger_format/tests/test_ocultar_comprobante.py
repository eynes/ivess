from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestOcultarComprobante(TransactionCase):
    """T18641: el wizard permite ocultar la columna Comprobante."""

    def _wizard(self, **vals):
        vals.update(date_from="2026-09-01", date_to="2026-09-30")
        return self.env["journal.ledger.report.wizard"].create(vals)

    def _fields(self, **vals):
        wizard = self._wizard(**vals)
        xlsx = self.env["report.a_f_r.report_journal_ledger_xlsx"]
        return [c["field"] for c in xlsx._get_report_columns(wizard).values()]

    def test_excel_con_comprobante_por_defecto(self):
        self.assertIn("entry", self._fields())

    def test_excel_sin_comprobante(self):
        fields = self._fields(hide_voucher=True)
        self.assertNotIn("entry", fields)
        self.assertIn("date", fields)

    def test_la_opcion_llega_al_reporte(self):
        wizard = self._wizard(hide_voucher=True)
        self.assertTrue(wizard._prepare_report_journal_ledger()["hide_voucher"])
