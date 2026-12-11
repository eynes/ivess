import base64
import io
from datetime import date
from unittest.mock import patch

import openpyxl

from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

HEADERS = [
    "Fecha",
    "Diario",
    "Ref Pago",
    "Empresa",
    "Líneas del método de pago / Método de pago",
    "Líneas del método de pago / Importe",
    "Otros conceptos / Descripción",
    "Otros conceptos / Cuenta",
    "Otros conceptos / Importe",
]


@tagged("post_install", "-at_install")
class TestOtherPaymentImport(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        Journal = cls.env["account.journal"]
        cls.pay_journal = Journal.create(
            {
                "name": "Otros Pagos Test",
                "code": "OPT",
                "type": "payment",
                "company_id": cls.company.id,
            }
        )
        cls.cash_journal = Journal.create(
            {
                "name": "Caja Test",
                "code": "CJT",
                "type": "cash",
                "company_id": cls.company.id,
            }
        )
        cls.account = cls.env["account.account"].create(
            {
                "code": "9.9.9.99.01",
                "name": "Gastos Test Import",
                "account_type": "expense",
            }
        )
        cls.env["ivess.other.payment.import.method"].create(
            {
                "name": "Efectivo (CAJA TEST)",
                "journal_id": cls.cash_journal.id,
                "company_id": cls.company.id,
            }
        )

    def setUp(self):
        super().setUp()
        # El wizard hace commit() para que el cron vea el estado; en tests
        # el cursor lo prohíbe, así que se anula.
        self.patch(self.env.cr, "commit", lambda: None)

    def _row(self, **kw):
        row = {
            "fecha": date(2026, 12, 1),
            "diario": "Otros Pagos Test",
            "ref": "Aporte: Test",
            "empresa": self.company.name,
            "metodo": "Efectivo (CAJA TEST)",
            "imp_m": 1000.0,
            "desc": "Aporte: Test",
            "cuenta": "9.9.9.99.01 Gastos Test Import",
            "imp_c": 1000.0,
        }
        row.update(kw)
        return [
            row["fecha"],
            row["diario"],
            row["ref"],
            row["empresa"],
            row["metodo"],
            row["imp_m"],
            row["desc"],
            row["cuenta"],
            row["imp_c"],
        ]

    def _confirm(self, wizard):
        """Confirma y procesa en el acto lo que haría el cron en segundo plano."""
        with patch.object(type(wizard), "_launch_processing"):
            wizard.action_confirm()
        wizard._run_pending()
        wizard.invalidate_recordset()

    def _wizard(self, rows, headers=HEADERS):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(headers)
        for r in rows:
            ws.append(r)
        buf = io.BytesIO()
        wb.save(buf)
        return self.env["ivess.other.payment.import.wizard"].create(
            {"file": base64.b64encode(buf.getvalue()), "filename": "t.xlsx"}
        )

    def test_01_preview_ok_and_confirm(self):
        wizard = self._wizard([self._row(), self._row(ref="Otro", fecha=45000 + 1000)])
        wizard.action_preview()
        self.assertEqual(wizard.state, "preview")
        self.assertEqual((wizard.ok_count, wizard.error_count), (2, 0))
        # una fecha como número serial de Excel también se interpreta
        self.assertTrue(all(wizard.result_line_ids.mapped("fecha")))
        self._confirm(wizard)
        orders = wizard.result_line_ids.payment_order_id
        self.assertEqual(wizard.state, "done")
        self.assertEqual(len(orders), 2)
        order = orders[0]
        self.assertEqual(order.state, "draft")
        self.assertTrue(order.other_payment)
        self.assertEqual(order.type, "payment")
        self.assertEqual(order.journal_id, self.pay_journal)
        self.assertEqual(order.reference, "Aporte: Test")
        self.assertEqual(order.payment_mode_line_ids.payment_mode_id, self.cash_journal)
        self.assertEqual(order.payment_mode_line_ids.amount, 1000.0)
        self.assertEqual(order.concept_line_ids.account_id, self.account)
        self.assertEqual(order.concept_line_ids.amount, 1000.0)

    def test_02_reimport_detects_duplicate(self):
        first = self._wizard([self._row()])
        first.action_preview()
        self._confirm(first)
        second = self._wizard([self._row()])
        second.action_preview()
        self.assertEqual(second.error_count, 1)
        self.assertIn("ya fue importado", second.result_line_ids.error_message)

    def test_03_row_errors(self):
        wizard = self._wizard(
            [
                self._row(cuenta="0.0.0.00.00 Inexistente"),
                self._row(metodo="Cheque raro", ref="B"),
                self._row(diario="No existe", ref="C"),
                self._row(imp_c=500.0, ref="D"),
                self._row(empresa="Otra SA", ref="E"),
                self._row(fecha="no es fecha", ref="F"),
                self._row(imp_m="abc", ref="G"),
                self._row(),  # ok
                self._row(),  # duplicada en el archivo
            ]
        )
        wizard.action_preview()
        self.assertEqual(wizard.total_count, 9)
        self.assertEqual(wizard.error_count, 8)
        self.assertEqual(wizard.ok_count, 1)
        msgs = wizard.result_line_ids.mapped("error_message")
        self.assertIn("No existe la cuenta", msgs[0])
        self.assertIn("no está mapeado", msgs[1])
        self.assertIn("No existe un diario", msgs[2])
        self.assertIn("no coincide con el del concepto", msgs[3])
        self.assertIn("no coincide con la compañía", msgs[4])
        self.assertIn("fecha", msgs[5])
        self.assertIn("no es un número", msgs[6])
        self.assertIn("Duplicado en el archivo", msgs[8])
        # exportar errores
        action = wizard.action_export_errors()
        self.assertIn("/web/content/", action["url"])
        # nada se crea para filas con error: solo la fila OK
        self._confirm(wizard)
        self.assertEqual(len(wizard.result_line_ids.payment_order_id), 1)

    def test_04_bad_headers_and_empty(self):
        with self.assertRaises(UserError):
            self._wizard(
                [self._row()], headers=HEADERS[:-1] + ["Otra"]
            ).action_preview()
        with self.assertRaises(UserError):
            self._wizard([]).action_preview()

    def test_05_confirm_without_valid_rows(self):
        wizard = self._wizard([self._row(cuenta="0.0.0.00.00 X")])
        wizard.action_preview()
        with self.assertRaises(UserError):
            wizard.action_confirm()
