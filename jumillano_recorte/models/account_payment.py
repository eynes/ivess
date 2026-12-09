from odoo import fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare, float_is_zero


class AccountPayment(models.Model):
    _inherit = "account.payment"

    def action_jumillano_fifo_reconcile(self):
        """5.3 - Imputa el pago a cuenta contra los comprobantes abiertos del partner,
        del más antiguo al más nuevo.

        La conciliación masiva estándar no ordena por antigüedad. Acá se concilia de a
        un comprobante, en orden
        (vencimiento, fecha, id), con pagos parciales en cascada. Los vales (5.4) se
        imputan al final.
        """
        for payment in self:
            payment._jumillano_fifo_reconcile()
        return True

    def _jumillano_fifo_reconcile(self):
        self.ensure_one()
        if self.payment_type != "inbound" or self.partner_type != "customer":
            raise UserError(
                self.env._("La imputación FIFO aplica a cobros de clientes.")
            )
        if self.state not in ("in_process", "paid"):
            raise UserError(self.env._("Publicar el pago antes de imputarlo."))
        company = self.company_id
        if self.currency_id != company.currency_id:
            raise UserError(
                self.env._(
                    "La imputación FIFO solo está soportada en la moneda de la "
                    "compañía."
                )
            )
        credit_lines = self.move_id.line_ids.filtered(
            lambda line: line.account_id.account_type == "asset_receivable"
            and not line.reconciled
        )
        if not credit_lines:
            raise UserError(self.env._("El pago no tiene saldo a imputar."))
        debit_lines = self._jumillano_fifo_open_debits(credit_lines)
        precision = company.currency_id.rounding
        applied = []
        for debit in debit_lines:
            credit_left = -sum(credit_lines.mapped("amount_residual"))
            if float_compare(credit_left, 0.0, precision_rounding=precision) <= 0:
                break
            before = debit.amount_residual
            (credit_lines | debit).reconcile()
            debit.invalidate_recordset(["amount_residual"])
            paid = before - debit.amount_residual
            if not float_is_zero(paid, precision_rounding=precision):
                applied.append((debit.move_id.display_name, paid))
            credit_lines.invalidate_recordset(["amount_residual", "reconciled"])
            credit_lines = credit_lines.filtered(lambda line: not line.reconciled)
            if not credit_lines:
                break
        body = self.env._(
            "Imputación FIFO: %s",
            "; ".join(f"{name}: {amount:.2f}" for name, amount in applied) or "-",
        )
        self.message_post(body=body)
        return applied

    def _jumillano_fifo_open_debits(self, credit_lines):
        company = self.company_id
        lines = self.env["account.move.line"].search(
            [
                ("partner_id", "=", self.partner_id.id),
                ("company_id", "=", company.id),
                ("account_id", "in", credit_lines.account_id.ids),
                ("parent_state", "=", "posted"),
                ("reconciled", "=", False),
                ("amount_residual", ">", 0),
            ]
        )
        vale_moves = (
            self.env["jumillano.recorte.vale"]
            .sudo()
            .search([("move_id", "in", lines.move_id.ids)])
            .move_id
        )
        return lines.sorted(
            key=lambda line: (
                line.move_id in vale_moves,
                line.date_maturity or line.date or fields.Date.today(),
                line.date or fields.Date.today(),
                line.id,
            )
        )
