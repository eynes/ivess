from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestPaymentImportRetentionOnly(TransactionCase):
    """T18610: recibo de solo retenciones que aplica a una factura.

    El cliente retiene sobre una factura concreta y no paga nada más: la
    fila trae comprobante asociado, el importe aplicado (igual a la suma de
    las retenciones) y no trae medio de pago ni importe del movimiento. No
    debe pedir medio de pago (antes solo se admitía en recibos a cuenta).
    """

    def setUp(self):
        super().setUp()
        self.wizard = self.env["ivess.payment.import.wizard"].new({})

    def _line(self, **kw):
        line = {
            "tipo_compr_asoc": "FC",
            "letra_asoc": "A",
            "pto_venta_asoc": "0500",
            "numero_compr_asoc": "33025",
            "importe": "0000000018043,80",
            "medio_pago": "",
            "moneda": "",
            "tipo_cambio": "",
            "caja": "",
            "importe_movimiento": None,
            "importe_movimiento_moneda_local": None,
            "nro_cheque": "",
            "cod_bco": "",
            "sucursal_bco": "",
            "cheque_cols": False,
        }
        line.update(kw)
        return line

    def _group(self, line, retenciones=(("RIB", "15593,40"), ("RGA", "2450,40"))):
        return {"lines": [line], "retenciones": list(retenciones)}

    def _resolve(self, group):
        return self.wizard._resolve_detail_lines(
            group["lines"],
            {},
            {},
            retention_only=self.wizard._is_retention_only(group),
        )

    def test_01_invoice_applied_retention_only_is_detected(self):
        self.assertTrue(self.wizard._is_retention_only(self._group(self._line())))

    def test_02_on_account_retention_only_is_still_detected(self):
        line = self._line(
            tipo_compr_asoc="", letra_asoc="", pto_venta_asoc="", numero_compr_asoc=""
        )
        self.assertTrue(self.wizard._is_retention_only(self._group(line)))

    def test_03_with_payment_method_is_not_retention_only(self):
        line = self._line(medio_pago="1", importe_movimiento="100,00")
        self.assertFalse(self.wizard._is_retention_only(self._group(line)))

    def test_04_without_retentions_is_not_retention_only(self):
        self.assertFalse(self.wizard._is_retention_only(self._group(self._line(), [])))

    def test_05_invoice_applied_retention_only_has_no_payment_error(self):
        detail_vals, errors, _partners, applied_total, _warnings = self._resolve(
            self._group(self._line())
        )
        self.assertFalse(
            [e for e in errors if "medio de pago" in e],
            "No debe pedir medio de pago en un recibo de solo retenciones.",
        )
        self.assertEqual(len(detail_vals), 1)
        # El importe aplicado es el bruto de la fila (= suma de retenciones).
        self.assertAlmostEqual(applied_total, 18043.80, places=2)
        self.assertAlmostEqual(detail_vals[0][2]["importe"], 18043.80, places=2)

    def test_06_without_retentions_still_requires_payment_method(self):
        group = self._group(self._line(), [])
        _vals, errors, _partners, _total, _warnings = self._resolve(group)
        self.assertIn("El recibo no informa medio de pago.", errors)
