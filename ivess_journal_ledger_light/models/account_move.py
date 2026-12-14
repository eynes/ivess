from odoo import api, models


class AccountMove(models.Model):
    _inherit = "account.move"

    @api.model
    def _ivess_get_summarized_payment_ids(self, company_ids):
        """Misma regla que ivess_accounting_summary, resuelta en SQL.

        La versión original hace un search de TODAS las conciliaciones
        parciales de la compañía con un lado cerrado por resumen (sin filtro
        de fecha) y las recorre en Python con cuatro accesos encadenados por
        registro. Con cientos de miles de conciliaciones agota la memoria del
        worker antes de cargar el primer asiento del reporte.

        Se considera absorbido el asiento reconciliado contra un comprobante
        cerrado por un resumen, siempre que no esté él mismo cerrado, no sea
        un asiento resumen/neteo y su fecha sea igual o anterior a la del
        asiento resumen.
        """
        if not company_ids:
            return []
        self.env.flush_all()
        self.env.cr.execute(
            """
            WITH pairs AS (
                SELECT dm.id AS doc_id, cm.id AS other_id
                  FROM account_partial_reconcile p
                  JOIN account_move_line dl ON dl.id = p.debit_move_id
                  JOIN account_move_line cl ON cl.id = p.credit_move_id
                  JOIN account_move dm ON dm.id = dl.move_id
                  JOIN account_move cm ON cm.id = cl.move_id
                 WHERE p.company_id IN %(company_ids)s
                UNION ALL
                SELECT cm.id, dm.id
                  FROM account_partial_reconcile p
                  JOIN account_move_line dl ON dl.id = p.debit_move_id
                  JOIN account_move_line cl ON cl.id = p.credit_move_id
                  JOIN account_move dm ON dm.id = dl.move_id
                  JOIN account_move cm ON cm.id = cl.move_id
                 WHERE p.company_id IN %(company_ids)s
            )
            SELECT DISTINCT other.id
              FROM pairs
              JOIN account_move doc ON doc.id = pairs.doc_id
              JOIN account_move closing
                ON closing.id = doc.x_closed_by_summary_move_id
              JOIN account_move other ON other.id = pairs.other_id
             WHERE other.x_closed_by_summary_move_id IS NULL
               AND NOT COALESCE(other.x_is_summary_entry, FALSE)
               AND other.date <= closing.date
            """,
            {"company_ids": tuple(company_ids)},
        )
        return [row[0] for row in self.env.cr.fetchall()]
