from odoo import Command, fields
from odoo.tests.common import tagged

from odoo.addons.l10n_ar_eynes.tests.common import TestRetentionCertificateCommon


@tagged("post_install", "-at_install")
class TestPaymentOrderDuplicate(TestRetentionCertificateCommon):
    def _create_order(self):
        order = self.env["account.payment.order"].create(
            {
                "partner_id": self.vendor.id,
                "journal_id": self.payment_journal.id,
                "type": "payment",
                "company_id": self.company.id,
                "date": fields.Date.today(),
            }
        )
        self._fill_lines(order)
        return order

    def _fill_lines(self, order):
        """Pago por concepto, como los de la tarea (sin facturas)."""
        order.write(
            {
                "concept_line_ids": [
                    Command.clear(),
                    Command.create(
                        {
                            "name": "Concepto",
                            "account_id": self.expense_account.id,
                            "amount": 1000.0,
                        }
                    ),
                ],
                "payment_mode_line_ids": [
                    Command.clear(),
                    Command.create(
                        {
                            "payment_mode_id": self.cash_journal.id,
                            "amount": 1000.0,
                        }
                    ),
                ],
                "amount": 1000.0,
            }
        )

    def _validate(self, order):
        order.proforma_voucher()
        self.assertEqual(order.state, "posted")

    def _duplicate(self, order):
        copy = order.copy()
        self._fill_lines(copy)
        return copy

    def test_copy_is_not_posted_before(self):
        order = self._create_order()
        self._validate(order)

        copy = order.copy()

        self.assertTrue(order.posted_before)
        self.assertFalse(copy.posted_before)
        self.assertFalse(copy.number)

    def test_duplicates_consume_the_sequence(self):
        """El caso de la tarea: validar una copia y después otra orden."""
        order = self._create_order()
        self._validate(order)
        sequence = self.payment_journal.sequence_id

        first_copy = self._duplicate(order)
        number_next = sequence.number_next
        self._validate(first_copy)
        self.assertEqual(sequence.number_next, number_next + 1)

        second_copy = self._duplicate(order)
        self._validate(second_copy)
        third = self._create_order()
        self._validate(third)

        orders = order + first_copy + second_copy + third
        self.assertEqual(len(set(orders.mapped("number"))), 4)
        for record in orders:
            self.assertEqual(record.move_id.name, record.number)

    def test_revalidation_keeps_the_number(self):
        """Comportamiento previo que no tiene que cambiar."""
        order = self._create_order()
        self._validate(order)
        number = order.number
        number_next = self.payment_journal.sequence_id.number_next

        order.cancel_voucher()
        order.action_cancel_draft()
        self._validate(order)

        self.assertEqual(order.number, number)
        self.assertEqual(order.move_id.name, number)
        self.assertEqual(self.payment_journal.sequence_id.number_next, number_next)
