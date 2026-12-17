from odoo import models
from odoo.tools import float_round

DEFAULT_LINES_PER_PAGE = 75
FIRST_PAGE_HEADER_LINES = 10


class JournalLedgerReport(models.AbstractModel):
    _inherit = "report.account_financial_report.journal_ledger"

    # ------------------------------------------------------------------
    # Páginas con transporte (PDF y vista)
    # ------------------------------------------------------------------
    def _ivess_lines_per_page(self):
        value = (
            self.env["ir.config_parameter"]
            .sudo()
            .get_param(
                "ivess_journal_ledger_format.lines_per_page", DEFAULT_LINES_PER_PAGE
            )
        )
        try:
            return max(int(value), 10)
        except (TypeError, ValueError):
            return DEFAULT_LINES_PER_PAGE

    def _ivess_flat_rows(self, moves, res):
        move_ids_data = res["move_ids_data"]
        rows = []
        for move in moves:
            for idx, line in enumerate(move["report_move_lines"]):
                rows.append(
                    {
                        "line": line,
                        "first": idx == 0,
                        "entry": move_ids_data.get(move["move_id"], {}).get("entry"),
                    }
                )
        return rows

    def _ivess_paginate(self, rows, currency):
        """Parte las líneas en hojas de cantidad fija y acumula el transporte.

        Cada línea del reporte ocupa un renglón (el PDF no corta texto en dos
        líneas), por lo que la cantidad de renglones por hoja es predecible.
        La última línea de cada hoja es el transporte (acumulado hasta ahí) y la
        del final del grupo es el total.
        """
        per_page = self._ivess_lines_per_page()
        rounding = currency.rounding
        pages = []
        acc = {"debit": 0.0, "credit": 0.0, "total": 0.0}
        pos = 0
        capacity = per_page - FIRST_PAGE_HEADER_LINES
        while pos < len(rows) or not pages:
            # Una línea de la hoja se reserva para transporte / total.
            chunk = rows[pos : pos + capacity - 1]
            pos += len(chunk)
            for row in chunk:
                line = row["line"]
                acc["debit"] += line["debit"]
                acc["credit"] += line["credit"]
                acc["total"] += line["total"]
            pages.append(
                {
                    "rows": chunk,
                    "carry": {
                        key: float_round(value, precision_rounding=rounding)
                        for key, value in acc.items()
                    },
                    "is_last": pos >= len(rows),
                }
            )
            capacity = per_page
        return pages

    def _ivess_get_pages(self, res, currency):
        """Hojas con transporte, por diario (o una sola si no se agrupa).

        Devuelve ``{journal_id | "none": [hoja, ...]}``. Parte de los datos que
        ya armó ivess_accounting_summary (asientos resumen colapsados, Total).
        """
        pages = {}
        if res["group_option"] == "journal":
            for journal in res["Journal_Ledgers"]:
                if journal["report_moves"]:
                    rows = self._ivess_flat_rows(journal["report_moves"], res)
                    pages[journal["id"]] = self._ivess_paginate(rows, currency)
        else:
            rows = self._ivess_flat_rows(res["Moves"], res)
            pages["none"] = self._ivess_paginate(rows, currency)
        return pages

    def _get_report_values(self, docids, data):
        res = super()._get_report_values(docids, data)
        company = self.env["res.company"].browse(data["company_id"])
        res["ivess_pages"] = self._ivess_get_pages(res, company.currency_id)
        return res
