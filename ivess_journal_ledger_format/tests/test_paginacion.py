from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestPaginacion(TransactionCase):
    """T18641: hojas con transporte de entrada y de salida, sin partir asientos."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.report = cls.env["report.account_financial_report.journal_ledger"]
        cls.currency = cls.env.company.currency_id

    def _rows(self, sizes):
        """Un asiento balanceado por cada tamaño de la lista."""
        rows = []
        for move, size in enumerate(sizes, start=1):
            debits = [float(10 * (move + i + 1)) for i in range(size - 1)]
            lines = [{"debit": d, "credit": 0.0, "total": d} for d in debits]
            lines.append(
                {"debit": 0.0, "credit": sum(debits), "total": -sum(debits)}
            )
            rows += [
                {"line": line, "first": i == 0, "move": move}
                for i, line in enumerate(lines)
            ]
        return rows

    def _paginate(self, sizes, per_page=30):
        self.env["ir.config_parameter"].sudo().set_param(
            "ivess_journal_ledger_format.lines_per_page", per_page
        )
        return self.report._ivess_paginate(self._rows(sizes), self.currency)

    def test_un_asiento_no_se_parte_entre_hojas(self):
        pages = self._paginate([3, 4, 2, 5, 3, 4, 2, 6, 3, 4, 2, 5] * 3)
        self.assertGreater(len(pages), 2)
        pages_by_move = {}
        for index, page in enumerate(pages):
            for row in page["rows"]:
                pages_by_move.setdefault(row["move"], set()).add(index)
        self.assertTrue(all(len(p) == 1 for p in pages_by_move.values()))

    def test_el_transporte_cierra_en_cero_y_encadena_las_hojas(self):
        pages = self._paginate([3, 4, 2, 5, 3, 4, 2, 6, 3, 4, 2, 5] * 3)
        self.assertIsNone(pages[0]["carry_in"])
        for previous, page in zip(pages, pages[1:]):
            self.assertEqual(page["carry_in"], previous["carry"])
        for page in pages:
            self.assertEqual(page["carry"]["total"], 0.0)
        self.assertTrue(pages[-1]["is_last"])
        self.assertFalse(any(page["is_last"] for page in pages[:-1]))

    def test_un_asiento_mas_largo_que_una_hoja_se_parte(self):
        pages = self._paginate([60])
        self.assertGreater(len(pages), 1)
        self.assertEqual(sum(len(page["rows"]) for page in pages), 60)

    def test_sin_lineas_hay_una_hoja_vacia(self):
        pages = self._paginate([])
        self.assertEqual(len(pages), 1)
        self.assertTrue(pages[0]["is_last"])
        self.assertFalse(pages[0]["rows"])
