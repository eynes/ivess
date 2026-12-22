from odoo import models
from odoo.tools import float_round

DEFAULT_LINES_PER_PAGE = 56
FIRST_PAGE_HEADER_LINES = 12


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
        Un asiento nunca se parte entre dos hojas: si no entra entero en lo que
        queda de la hoja, pasa completo a la siguiente (solo se parte un asiento
        más largo que una hoja entera). Así el transporte siempre cierra con
        asientos completos.

        Cada hoja trae su transporte final (``carry``: acumulado hasta ahí; en la
        última hoja del grupo es el total) y, desde la segunda, el transporte de
        entrada (``carry_in``: el acumulado de la hoja anterior).
        """
        per_page = self._ivess_lines_per_page()
        rounding = currency.rounding
        # Primera hoja: encabezado y una línea final (transporte / total).
        # Resto: una línea inicial (transporte de entrada) y una final.
        first_capacity = max(per_page - FIRST_PAGE_HEADER_LINES - 1, 1)
        other_capacity = max(per_page - 2, 1)

        moves = []
        for row in rows:
            if row["first"] or not moves:
                moves.append([])
            moves[-1].append(row)

        pages = []
        acc = {"debit": 0.0, "credit": 0.0, "total": 0.0}
        carry_in = None
        chunk = []

        def close_page():
            nonlocal carry_in, chunk
            for row in chunk:
                for key in acc:
                    acc[key] += row["line"][key]
            carry = {
                key: float_round(value, precision_rounding=rounding)
                for key, value in acc.items()
            }
            pages.append(
                {"rows": chunk, "carry_in": carry_in, "carry": carry, "is_last": False}
            )
            carry_in = carry
            chunk = []

        for move_rows in moves:
            pending = list(move_rows)
            while pending:
                capacity = other_capacity if pages else first_capacity
                free = capacity - len(chunk)
                if len(pending) <= free:
                    chunk.extend(pending)
                    pending = []
                elif chunk:
                    # No entra entero en esta hoja: pasa completo a la siguiente.
                    close_page()
                else:
                    # Un asiento más largo que una hoja: no hay otra que partirlo.
                    chunk.extend(pending[:free])
                    pending = pending[free:]
                    close_page()
        if chunk or not pages:
            close_page()
        pages[-1]["is_last"] = True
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
        res["hide_voucher"] = res["docs"].hide_voucher
        return res
