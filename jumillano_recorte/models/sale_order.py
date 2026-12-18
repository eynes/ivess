from datetime import timedelta

from odoo import api, fields, models, modules
from odoo.exceptions import UserError

CAE_WINDOW_PARAM = "jumillano_recorte.cae_window_minutes"
CAE_MAX_ATTEMPTS_PARAM = "jumillano_recorte.cae_max_attempts"
CAE_USER_PARAM = "jumillano_recorte.cae_user_id"


class SaleOrder(models.Model):
    _inherit = "sale.order"

    recorte_order_id = fields.Many2one(
        "sale.order",
        string="OV del recorte (A)",
        copy=False,
        index=True,
        help="OV en A que facturó la parte recortada de esta OV de B.",
    )
    recorte_source_ids = fields.One2many(
        "sale.order", "recorte_order_id", string="OV de B recortadas"
    )
    is_recortada = fields.Boolean(
        string="Recortada", compute="_compute_is_recortada", store=True
    )

    @api.depends("recorte_order_id")
    def _compute_is_recortada(self):
        for order in self:
            order.is_recortada = bool(order.recorte_order_id)

    jumillano_cae_state = fields.Selection(
        [
            ("pending", "Pendiente de CAE"),
            ("done", "Factura emitida"),
            ("error", "Error al emitir"),
        ],
        string="Estado CAE (ventana 15′)",
        copy=False,
        readonly=True,
        index=True,
    )
    jumillano_from_app = fields.Boolean(
        string="Venta de la app",
        copy=False,
        readonly=True,
        help="Creada por el servicio de visitas de Jmobile (send_operation).",
    )
    jumillano_cae_since = fields.Datetime(
        string="Confirmada para facturar",
        copy=False,
        readonly=True,
        help="1.3: momento en que se confirmó la venta; desde ahí corre la ventana de "
        "corrección antes de emitir el CAE.",
    )
    jumillano_cae_user_id = fields.Many2one(
        "res.users",
        string="Usuario que confirmó",
        copy=False,
        readonly=True,
        help="Con su usuario se emite la factura: el diario de venta sale de la "
        "posición fiscal del usuario.",
    )
    jumillano_cae_error = fields.Text(
        string="Último error CAE", copy=False, readonly=True
    )
    jumillano_cae_attempts = fields.Integer(
        string="Intentos CAE", copy=False, readonly=True
    )

    # ---- confirmación de ventas de la app (el servicio las deja en borrador; se
    # confirman al cerrar el recorrido) ----
    def _jumillano_is_b_recorte(self):
        """La venta es de la compañía B del recorte (comprobante interno, el remito no
        se
        valida).
        """
        self.ensure_one()
        company = self.company_id
        main = company._jumillano_main_company()
        return main != company and main.jumillano_company_b_id == company

    def _prepare_confirmation_values(self):
        values = super()._prepare_confirmation_values()
        if self.jumillano_from_app:
            # Odoo pisa date_order con "ahora" al confirmar: la venta de la app conserva
            # la fecha de la visita,
            # que es la que usan el cierre y el esperado para agrupar el día.
            values.pop("date_order", None)
        return values

    def action_confirm(self):
        res = super().action_confirm()
        pending = self.filtered(
            lambda o: o.state == "sale" and o.jumillano_cae_state == "pending"
        )
        if pending:
            pending.sudo().write(
                {
                    "jumillano_cae_since": fields.Datetime.now(),
                    "jumillano_cae_user_id": self.env.user.id,
                }
            )
        return res

    # ---- 1.3: ventana de corrección de 15' + emisión WSFE ----
    @api.model
    def _jumillano_cron_emit_pending(self):
        """Emite la factura de las ventas de clientes c/factura (en A) pasada la
        ventana.

        Corre cada pocos minutos: además de la ventana, cumple el reintento automático
        si
        ARCA estaba caído (el trigger temporal de base_automation no reintenta).
        """
        params = self.env["ir.config_parameter"].sudo()
        window = int(params.get_param(CAE_WINDOW_PARAM, 15))
        max_attempts = int(params.get_param(CAE_MAX_ATTEMPTS_PARAM, 10))
        limit = fields.Datetime.now() - timedelta(minutes=window)
        orders = self.sudo().search(
            [
                ("jumillano_cae_state", "in", ("pending", "error")),
                ("state", "=", "sale"),
                ("jumillano_cae_since", "<=", limit),
                ("jumillano_cae_attempts", "<", max_attempts),
            ],
            order="id",
        )
        orders._jumillano_emit_invoice()
        return len(orders)

    def _jumillano_emit_invoice(self):
        testing = bool(getattr(modules.module, "current_test", None))
        # l10n_ar_eynes elige el diario de venta según el usuario (posición fiscal): se
        # factura
        # con el usuario configurado o, si no hay, con el que confirmó la venta (no con
        # el del cron).
        user_id = int(
            self.env["ir.config_parameter"].sudo().get_param(CAE_USER_PARAM, 0)
        )
        for order in self:
            invoicer = (
                self.env["res.users"].browse(user_id).exists()
                or order.jumillano_cae_user_id
                or order.create_uid
            )
            # La factura se arma con el usuario facturador, pero el estado del CAE se
            # registra con ``order`` (sudo): si ese usuario no ve las ventas, anotar el
            # error no debe cortar el cron.
            as_invoicer = order.with_user(invoicer).with_company(order.company_id)
            try:
                with self.env.cr.savepoint():
                    invoices = as_invoicer.invoice_ids.filtered(
                        lambda m: m.state == "draft"
                    )
                    if not invoices:
                        invoices = as_invoicer._create_invoices()
                    invoices.action_post()
            except Exception as exc:  # noqa: BLE001 - cualquier falla reintenta
                message = (
                    exc.args[0]
                    if isinstance(exc, UserError) and exc.args
                    else repr(exc)
                )
                order.sudo().write(
                    {
                        "jumillano_cae_state": "error",
                        "jumillano_cae_error": message,
                        "jumillano_cae_attempts": order.jumillano_cae_attempts + 1,
                    }
                )
            else:
                order.sudo().write(
                    {
                        "jumillano_cae_state": "done",
                        "jumillano_cae_error": False,
                        "jumillano_cae_attempts": order.jumillano_cae_attempts + 1,
                    }
                )
            if not testing:
                # Una factura ya emitida en ARCA no se puede revertir con el resto
                self.env.cr.commit()  # pylint: disable=invalid-commit
