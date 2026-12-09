from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError


class JumillanoDeliveryRouteClosure(models.Model):
    """6.1 - Cierre de reparto por reparto+fecha: esperado vs rendido."""

    _name = "jumillano.delivery.route.closure"
    _description = "Cierre de reparto"
    _inherit = ["mail.thread"]
    _order = "date desc, id desc"

    _unique_route_date = models.Constraint(
        "UNIQUE(delivery_number_id, date)",
        "Ya existe un cierre para ese reparto y fecha.",
    )

    delivery_number_id = fields.Many2one(
        "delivery.route.number",
        string="Reparto",
        required=True,
        index=True,
        tracking=True,
    )
    date = fields.Date(
        string="Fecha", required=True, default=fields.Date.context_today, tracking=True
    )
    state = fields.Selection(
        [
            ("draft", "Borrador"),
            ("en_control", "En control de camión"),
            ("cerrado", "Cerrado"),
        ],
        string="Estado",
        default="draft",
        required=True,
        tracking=True,
    )
    company_a_id = fields.Many2one(
        "res.company",
        string="Compañía A",
        required=True,
        default=lambda self: self.env.company._jumillano_main_company(),
    )
    company_b_id = fields.Many2one(
        "res.company",
        string="Compañía B",
        required=True,
        default=lambda self: (
            self.env.company._jumillano_main_company().jumillano_company_b_id
        ),
    )
    is_feriado = fields.Boolean(
        string="Día no laborable",
        compute="_compute_is_feriado",
        store=True,
        readonly=False,
        help="3.1: se propone desde el calendario de feriados (ausencias globales de "
        "las compañías A/B); se puede corregir a mano. Si está marcado, el recorte "
        "no genera documentos.",
    )
    esperado_total = fields.Float(
        string="Esperado a depositar", readonly=True, tracking=True
    )
    rendido_total = fields.Float(string="Rendido", tracking=True)
    diferencia = fields.Float(compute="_compute_diferencia", store=True)
    recorte_order_ids = fields.Many2many(
        "sale.order",
        "jumillano_closure_recorte_order_rel",
        "closure_id",
        "order_id",
        string="OV del recorte (A)",
        readonly=True,
        copy=False,
    )
    vale_ids = fields.One2many("jumillano.recorte.vale", "closure_id", string="Vales")
    guia_sequence_code = fields.Char(
        string="Nº guía de carga", readonly=True, copy=False
    )
    guia_variant = fields.Selection(
        [("laborable", "Guía de carga"), ("feriado", "Guía de carga (feriados)")],
        compute="_compute_guia_variant",
    )

    @api.depends("delivery_number_id", "date")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = self.env._(
                "Cierre reparto %(n)s · %(d)s",
                n=rec.delivery_number_id.display_name or "-",
                d=rec.date or "",
            )

    @api.depends("esperado_total", "rendido_total")
    def _compute_diferencia(self):
        for rec in self:
            rec.diferencia = rec.rendido_total - rec.esperado_total

    @api.depends("date", "company_a_id", "company_b_id")
    def _compute_is_feriado(self):
        Leave = self.env["resource.calendar.leaves"].sudo()
        for rec in self:
            if not rec.date:
                rec.is_feriado = False
                continue
            start = fields.Datetime.to_datetime(rec.date)
            rec.is_feriado = bool(
                Leave.search_count(
                    [
                        ("resource_id", "=", False),
                        ("company_id", "in", (rec.company_a_id | rec.company_b_id).ids),
                        ("date_from", "<", start + timedelta(days=1)),
                        ("date_to", ">=", start),
                    ],
                    limit=1,
                )
            )

    @api.depends("is_feriado")
    def _compute_guia_variant(self):
        for rec in self:
            rec.guia_variant = "feriado" if rec.is_feriado else "laborable"

    def _day_orders(self, company=None):
        self.ensure_one()
        domain = [
            ("delivery_route_id.delivery_number_id", "=", self.delivery_number_id.id),
            ("date_order", ">=", fields.Datetime.to_datetime(self.date)),
            (
                "date_order",
                "<",
                fields.Datetime.to_datetime(self.date) + timedelta(days=1),
            ),
            ("state", "in", ("sale", "done")),
            # La OV de A del recorte repite parte de lo ya vendido en B: no suma dos
            # veces
            ("recorte_source_ids", "=", False),
        ]
        if company:
            domain.append(("company_id", "=", company.id))
        return self.env["sale.order"].sudo().search(domain)

    def action_compute_esperado(self):
        for rec in self:
            if rec.state != "draft":
                raise UserError(
                    self.env._(
                        "El esperado no se ajusta una vez iniciado el control de "
                        "camión."
                    )
                )
            rec.esperado_total = sum(rec._day_orders().mapped("amount_total"))

    def action_start_control(self):
        for rec in self:
            if rec.state != "draft":
                continue
            rec.action_compute_esperado()
            rec.state = "en_control"

    def action_run_recorte(self):
        """Dispara el cierre 2.2 desde este registro (un solo punto de entrada)."""
        self.ensure_one()
        wizard = self.env["jumillano.recorte.cierre.wizard"].create(
            {
                "closure_id": self.id,
                "delivery_number_id": self.delivery_number_id.id,
                "date": self.date,
                "company_a_id": self.company_a_id.id,
                "company_b_id": self.company_b_id.id,
                "is_feriado": self.is_feriado,
            }
        )
        return wizard.action_confirm()

    def action_close(self):
        for rec in self:
            if rec.state != "en_control":
                raise UserError(
                    self.env._("Iniciar el control de camión antes de cerrar.")
                )
            rec.state = "cerrado"
            if rec.diferencia:
                rec._create_vale()

    def _create_vale(self):
        self.ensure_one()
        partner = self.delivery_number_id._get_recorte_partner()
        if not partner:
            raise UserError(
                self.env._(
                    "El reparto no tiene partner de recorte ni conductor para imputar "
                    "el vale."
                )
            )
        vale = self.env["jumillano.recorte.vale"].create(
            {
                "closure_id": self.id,
                "company_id": self.company_a_id.id,
                "partner_id": partner.id,
                "amount": -self.diferencia,
            }
        )
        if (
            self.company_a_id._jumillano_main_company().jumillano_vale_journal_id
            and self.company_a_id._jumillano_main_company().jumillano_vale_account_id
        ):
            vale.action_post()
        return vale

    def write(self, vals):
        if "esperado_total" in vals and any(rec.state != "draft" for rec in self):
            raise UserError(
                self.env._(
                    "El esperado no se ajusta una vez iniciado el control de camión."
                )
            )
        return super().write(vals)

    def action_print_guia(self):
        self.ensure_one()
        if not self.guia_sequence_code:
            self.guia_sequence_code = (
                self.env["ir.sequence"].next_by_code("jumillano.guia.carga") or "/"
            )
        return self.env.ref("jumillano_recorte.action_report_guia_carga").report_action(
            self
        )

    def _guia_lines(self):
        """Cantidades a cargar por producto (OV del día del reparto)."""
        self.ensure_one()
        totals = {}
        for line in self._day_orders().order_line.filtered(
            lambda line: line.product_id and not line.display_type
        ):
            totals[line.product_id] = (
                totals.get(line.product_id, 0.0) + line.product_uom_qty
            )
        return list(totals.items())
