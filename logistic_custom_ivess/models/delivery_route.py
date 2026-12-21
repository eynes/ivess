from markupsafe import Markup
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError
import logging
import math
from collections import defaultdict
from datetime import timedelta

_logger = logging.getLogger(__name__)


def _distancia_km(a, b):
    """Distancia en línea recta (haversine) entre dos (latitud, longitud)."""
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))

class DeliveryRoute(models.Model):
    _name = 'delivery.route'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'visit.schedule.mixin']
    _description = 'Delivery Route'
    _rec_name = 'name'

    # @api.onchange('delivery_person_id', 'truck_id')
    # def _onchange_delivery_person_id(self):
    #     if self.delivery_person_id and self.truck_id:
    #         if self.delivery_person_id not in self.truck_id.user_assigned_ids:
    #             self.delivery_person_id = False
    #             raise ValidationError(_("The delivery driver is not among the users assigned to this truck."))

    #     if self.delivery_route_line_ids and not self.create_from_wizard:
    #         self.delivery_route_line_ids.unlink()

    name = fields.Char(
        string="Name"
    )
    truck_id = fields.Many2one(
        'fleet.vehicle',
        string='Truck License Plate',
        # domain="allowed_truck_domain"
        # required=True
    )
    template_delivery_route_id = fields.Many2one(
        'template.delivery.route',
        string="Recorrido",
    )
    delivery_person_id = fields.Many2one(
        'res.users',
        string='Delivery Person',
        # domain="allowed_person_domain",
        # required=True
    )
    # allowed_person_domain = fields.Binary(compute='_compute_allowed_person')
    # allowed_truck_domain = fields.Binary(compute='_compute_allowed_truck')
    delivery_date = fields.Date(
        string='Delivery Date',
    )
    delivery_route_line_ids = fields.One2many(
        'delivery.route.line',
        'route_id',
        string='Clients to Visit'
    )
    delivery_type = fields.Selection(
        selection=[('universal', 'Universal'), ('common', 'Common')],
        string='Type',
        default='common',
        required=True,
    )
    state = fields.Selection(
        [
            ('draft', 'Draft'),
            ('sincronizado', 'Sincronizado'),
            ('in_progress', 'In Progress'),
            ('return_to_factory', 'Vuelta a fábrica'),
            ('closed', 'Closed')
        ],
        string='State',
        default='draft',
        tracking=True
    )
    create_from_wizard = fields.Boolean(
        string='Create from wizard',
    )
    delivery_number_override_id = fields.Many2one(
        'delivery.route.number',
        string='Reparto Override',
        copy=True,
    )
    delivery_number_id = fields.Many2one(
        'delivery.route.number',
        string="Reparto",
        compute='_compute_delivery_number_id',
        inverse='_inverse_delivery_number_id',
        store=True,
        tracking=True,
    )

    @api.depends('template_delivery_route_id.delivery_number_id', 'delivery_number_override_id')
    def _compute_delivery_number_id(self):
        for rec in self:
            rec.delivery_number_id = (
                rec.delivery_number_override_id
                or rec.template_delivery_route_id.delivery_number_id
            )

    def _inverse_delivery_number_id(self):
        for rec in self:
            rec.delivery_number_override_id = rec.delivery_number_id
    supervisor_id = fields.Many2one(
        'res.partner',
        string='Supervisor',
        related='delivery_number_id.supervisor_id',
        store=True,
        readonly=True,
    )
    supervisor_regional_id = fields.Many2one(
        'res.partner',
        string='Supervisor Regional',
        related='region_id.supervisor_id',
        store=True,
    )
    conductor_id = fields.Many2one(
        'res.partner',
        string='Conductor',
        related='delivery_number_id.conductor_id',
        store=True,
        readonly=True,
    )
    ayudante_id = fields.Many2one(
        'res.partner',
        string='Ayudante',
        related='delivery_number_id.ayudante_id',
        store=True,
        readonly=True,
    )
    region_id = fields.Many2one(
        'delivery.route.region',
        string='Regional',
        related='delivery_number_id.region_id',
        store=True,
        readonly=True,
    )
    allow_price_editing = fields.Boolean(
        string="Allow Price Editing",
        related="template_delivery_route_id.allow_price_editing",
        store=True,
    )
    allow_reordering = fields.Boolean(
        string="Allow reordering",
        related="template_delivery_route_id.allow_reordering",
        store=True,
    )
    allow_closing_with_rake = fields.Boolean(
        string="Allow closing with rake",
        related="template_delivery_route_id.allow_closing_with_rake",
        store=True,
    )
    allow_cash_sale = fields.Boolean(
        string='Allow Cash Sale',
        related="template_delivery_route_id.allow_cash_sale",
        store=True,
        tracking=True,
        help="Reflects the cash‑sale setting of the associated delivery number."
    )
    allow_manual_address = fields.Boolean(
        string='Allow Manual Address',
        related="template_delivery_route_id.allow_manual_address",
        store=True,
        tracking=True,
        # help="Reflects the cash‑sale setting of the associated delivery number."
    )
    message_general_ids = fields.Many2many(
        'delivery.route.number.message',
        string='Mensajes Generales',
        readonly=True,
    )

    # @api.depends('truck_id')
    # def _compute_allowed_person(self):
    #     for rec in self:
    #         if rec.truck_id:
    #             domain = [('id', 'in', rec.truck_id.user_assigned_ids.ids)]
    #         else:
    #             domain = []
    #         rec.allowed_person_domain = domain

    # @api.depends('delivery_person_id')
    # def _compute_allowed_truck(self):
    #     for rec in self:
    #         if rec.delivery_person_id:
    #             domain = [('user_assigned_ids', 'in', rec.delivery_person_id.id)]
    #         else:
    #             domain = []
    #         rec.allowed_truck_domain = domain

    @api.onchange('template_delivery_route_id')
    def _onchange_template_delivery_route_id(self):
        template = self.template_delivery_route_id
        if template:
            self.truck_id = template.truck_id
            self.delivery_route_line_ids = [(5, 0, 0)] + [
                (0, 0, {'client_id': line.client_id.id, 'sequence': line.sequence})
                for line in template.delivery_route_line_ids
            ]
        else:
            self.delivery_route_line_ids = [(5, 0, 0)]

    def _prepare_route_lines_from_template(self, template):
        """Prepara las líneas de la ruta copiándolas desde el template."""
        return [(0, 0, {
            'route_id': self.id,
            'client_id': line.client_id.id,
            'sequence': line.sequence,
            'origin': 'plantilla',
        }) for line in template.delivery_route_line_ids]

    @api.model_create_multi
    def create(self, vals_list):
        context = self.env.context
        for vals in vals_list:
            if vals.get('template_delivery_route_id') and not context.get('create_from_wizard'):
                template = self.env['template.delivery.route'].browse(vals['template_delivery_route_id'])
                if template:
                    # Asegúrate de que _prepare_route_lines_from_template devuelva
                    # el formato de comandos de Odoo: [(0, 0, {...}), (0, 0, {...})]
                    vals['delivery_route_line_ids'] = self._prepare_route_lines_from_template(template)
        return super().create(vals_list)

    def write(self, vals):
        for record in self:
            if 'template_delivery_route_id' in vals:
                if vals['template_delivery_route_id']:
                    template = self.env['template.delivery.route'].browse(vals['template_delivery_route_id'])
                    vals['delivery_route_line_ids'] = [(5, 0, 0)] + self._prepare_route_lines_from_template(template)
                else:
                    if 'truck_id' not in vals:
                        vals['truck_id'] = False
                    vals['delivery_route_line_ids'] = [(5, 0, 0)]  # Borra las líneas si se borra el template
        return super().write(vals)

    # def check_delivery_person(self):
    #     if self.delivery_person_id and self.truck_id:
    #         user = self.delivery_person_id
    #         return user not in self.truck_id.user_assigned_ids
    #     return False

    def unlink(self):
        raise UserError(_('Los recorridos no se pueden eliminar.'))

    def action_set_synchronized(self):
        self.state = 'sincronizado'

    def action_set_in_progress(self):
        # if not self.delivery_route_line_ids:
        #     raise UserError(_('To start the route, you should first assign clients to visit.'))
        if not self.delivery_date:
            raise UserError(_("To start a delivery route, you must first set the delivery date."))
        self.state = 'in_progress'

    def action_set_return_to_factory(self):
        for record in self:
            if record.state != 'in_progress':
                raise UserError(_("Solo se puede pasar a 'Vuelta a fábrica' un recorrido 'En Progreso'."))
            record.state = 'return_to_factory'

    def action_set_closed(self):
        for record in self:
            record._validate_state()
            # record._validate_rake_restriction()
            record.write({'state': 'closed'})
            # Confirma las ventas y valida los remitos en borrador de las
            # visitas. Un fallo no frena el cierre: queda en el chatter.
            record._post_close_errors_chatter(record._close_visit_documents())
            record._update_last_visit_dates()
            created, updated = record._generate_next_week_route()
            record._post_next_routes_chatter(created, updated)

    def _update_last_visit_dates(self):
        """Actualiza partner.distribution.last_visit_date por cada cliente
        visitado efectivamente en este recorrido (no rastrillo, no
        vacaciones). Debe correr después de cerrar (is_vacation ya
        congelado, ver _compute_is_vacation) y antes de generar el próximo
        recorrido, para que este último ya vea el last_visit_date al día."""
        self.ensure_one()
        template = self.template_delivery_route_id
        if not template or not self.delivery_date:
            return

        visited_clients = self.env['res.partner']
        for line in self.delivery_route_line_ids:
            # Un cliente puede tener varias visitas en el recorrido: se procesa una vez.
            if line.origin == 'rastrillo' or line.is_vacation or line.client_id in visited_clients:
                continue
            visited_clients |= line.client_id

            dist = line.client_id.distributions_ids.filtered(
                lambda d: d.distribution.id == template.id
            )[:1]
            if not dist:
                continue

            if dist.last_visit_date:
                expected_date = dist._compute_next_visit_date(
                    dist.last_visit_date, dist.frequency, dist.visit_day
                )
                if expected_date:
                    deviation = abs((self.delivery_date - expected_date).days)
                    if deviation > 2:
                        self.message_post(body=_(
                            "Desvío de frecuencia para %(partner)s: se esperaba la "
                            "próxima visita el %(expected)s (última visita %(last)s, "
                            "frecuencia %(freq)s), pero el recorrido se cerró el "
                            "%(actual)s (desvío de %(days)s día/s)."
                        ) % {
                            'partner': line.client_id.name,
                            'expected': expected_date.strftime('%d/%m/%Y'),
                            'last': dist.last_visit_date.strftime('%d/%m/%Y'),
                            'freq': dict(dist._fields['frequency'].selection).get(dist.frequency, dist.frequency),
                            'actual': self.delivery_date.strftime('%d/%m/%Y'),
                            'days': deviation,
                        })

            dist.last_visit_date = self.delivery_date

    def _post_next_routes_chatter(self, created, updated):
        lines = []
        for route in created.sorted('delivery_date'):
            lines.append(Markup('• %s (%s) — creada') % (route.name, route.delivery_date.strftime('%d/%m/%Y')))
        for route in updated.sorted('delivery_date'):
            lines.append(Markup('• %s (%s) — actualizada') % (route.name, route.delivery_date.strftime('%d/%m/%Y')))
        if lines:
            self.message_post(body=Markup('Rutas generadas al cerrar:<br/>') + Markup('<br/>').join(lines))

    def _generate_next_week_route(self):
        """Al cerrar la ruta, genera (o completa) el recorrido de la semana
        siguiente. Incluye a todo cliente de la plantilla cuya próxima fecha
        esperada (last_visit_date + frecuencia) ya llegó o pasó respecto a
        next_week_date (esto reprograma automáticamente a quien quedó
        vencido, p.ej. por vacaciones en su fecha exacta), o que nunca fue
        visitado (last_visit_date vacío -> se incluye siempre, criterio
        conservador)."""
        created = self.env['delivery.route']
        updated = self.env['delivery.route']

        if not self.template_delivery_route_id or not self.delivery_date:
            return created, updated

        template = self.template_delivery_route_id
        next_week_date = self._compute_next_visit_date(self.delivery_date, 'weekly', template.day)
        if not next_week_date:
            return created, updated

        distributions = self.env['partner.distribution'].search([
            ('distribution', '=', template.id),
        ])

        client_ids = []
        for dist in distributions:
            if not dist.partner_id:
                continue
            if not dist.last_visit_date:
                client_ids.append(dist.partner_id.id)
                continue
            expected_date = dist._compute_next_visit_date(
                dist.last_visit_date, dist.frequency, dist.visit_day
            )
            if expected_date and expected_date <= next_week_date:
                client_ids.append(dist.partner_id.id)

        if not client_ids:
            return created, updated

        existing_route = self.env['delivery.route'].search([
            ('delivery_date', '=', next_week_date),
            ('template_delivery_route_id', '=', template.id),
        ], limit=1)

        if existing_route:
            route = existing_route
            updated |= route
        else:
            route = self.env['delivery.route'].with_context(create_from_wizard=True).create({
                'name': "{} {}".format(template.name, next_week_date),
                'template_delivery_route_id': template.id,
                'delivery_date': next_week_date,
                'truck_id': self.truck_id.id,
                'delivery_number_id': template.delivery_number_id.id,
                'create_from_wizard': True,
            })
            created |= route

        existing_client_ids = route.delivery_route_line_ids.mapped('client_id').ids
        orden_plantilla = {line.client_id.id: line.sequence for line in template.delivery_route_line_ids}
        new_lines = [
            {
                'route_id': route.id,
                'client_id': cid,
                'sequence': orden_plantilla.get(cid, 10),
                'origin': 'plantilla',
                'visit_status_id': False,
                'no_purchase_reason_id': False,
            }
            for cid in client_ids
            if cid not in existing_client_ids
        ]
        if new_lines:
            self.env['delivery.route.line'].create(new_lines)

        return created, updated

    def _validate_state(self):
        if self.state not in ('in_progress', 'return_to_factory'):
            raise ValidationError(_("Solo se pueden cerrar recorridos 'En Progreso' o 'Vuelta a fábrica'."))

    def _validate_rake_restriction(self):
        if not self.allow_closing_with_rake:
            rake_partners = self.delivery_route_line_ids.mapped('client_id').filtered(lambda p: p.state == 'rake')
            rake_reasons = self.delivery_route_line_ids.mapped('no_purchase_reason_id').filtered(
                lambda r: r.is_rake
            )
            if rake_partners or rake_reasons:
                msg_lines = []
                if rake_partners:
                    names = ', '.join(rake_partners.mapped('name'))
                    msg_lines.append(_("Clients in 'Rake' state: %s") % names)
                if rake_reasons:
                    lines_info = ', '.join(
                        '%s (%s)' % (l.client_id.name, l.no_purchase_reason_id.reason)
                        for l in self.delivery_route_line_ids
                        if l.no_purchase_reason_id and l.no_purchase_reason_id.is_rake
                    )
                    msg_lines.append(_("Non-purchase reasons marked as 'Rake' in the following lines: %s") % lines_info)

                full_msg = _("The record cannot be closed due to the following:") + "\n- " + "\n- ".join(msg_lines)
                raise ValidationError(full_msg)

    def action_reset_to_draft(self):
        self.delivery_route_line_ids.write({
            'visit_status_id': False,
            'no_purchase_reason_id': False,
        })
        self.state = 'draft'

    def action_create_bis(self):
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'delivery.route.bis.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_route_id': self.id},
        }

    def action_ordenar_por_cercania(self):
        """Reordena las visitas (sequence) por cercanía, a pedido.

        - Las visitas marcadas "Fijo" y las de clientes sin coordenadas no se
          mueven: conservan su posición.
        - Las visitas con franja horaria van en el orden de su franja (la franja
          manda sobre la cercanía, minuta del 24/09/2026).
        - Las visitas sin franja se ubican entre ellas donde menos desvío
          agregan y, dentro de cada tramo, por cercanía desde el anterior.
        No es un optimizador de ruteo: no considera capacidad ni tiempos.
        """
        for route in self:
            if not route.allow_reordering:
                raise UserError(_('El reparto de este recorrido no permite reordenar las visitas.'))
            if route.state == 'closed':
                raise UserError(_('El recorrido está cerrado.'))
            lines = route.delivery_route_line_ids.sorted(lambda l: (l.sequence, l.id))
            if len(lines) < 2:
                continue
            ubicacion = {
                line.id: (line.client_id.partner_latitude, line.client_id.partner_longitude)
                for line in lines
                if line.client_id.partner_latitude or line.client_id.partner_longitude
            }
            quietas = lines.filtered(lambda l: l.orden_fijo or l.id not in ubicacion)
            movibles = lines - quietas
            con_franja = movibles.filtered(lambda l: l.visit_hour_from or l.visit_hour_to).sorted(
                lambda l: (l.visit_hour_from, l.visit_hour_to or 24.0, l.sequence)
            )
            sin_franja = movibles - con_franja

            planta = self.env.company.partner_id
            if planta.partner_latitude or planta.partner_longitude:
                inicio = (planta.partner_latitude, planta.partner_longitude)
            else:
                inicio = ubicacion[movibles[:1].id] if movibles else None

            # Tramos: inicio -> 1ª con franja -> ... -> última con franja -> (fin abierto).
            puntos = [inicio] + [ubicacion[l.id] for l in con_franja]
            tramos = [[] for _ in puntos]
            for line in sin_franja:
                p = ubicacion[line.id]

                def desvio(i):
                    a = puntos[i]
                    if i + 1 < len(puntos):
                        b = puntos[i + 1]
                        return _distancia_km(a, p) + _distancia_km(p, b) - _distancia_km(a, b)
                    return _distancia_km(a, p)

                tramos[min(range(len(puntos)), key=desvio)].append(line)

            orden = []
            for i, tramo in enumerate(tramos):
                actual = puntos[i]
                pendientes = list(tramo)
                while pendientes:
                    siguiente = min(pendientes, key=lambda l: _distancia_km(actual, ubicacion[l.id]))
                    orden.append(siguiente)
                    pendientes.remove(siguiente)
                    actual = ubicacion[siguiente.id]
                if i < len(con_franja):
                    orden.append(con_franja[i])

            # Las quietas conservan su lugar; el resto ocupa los demás lugares en orden.
            posiciones_libres = [pos for pos, line in enumerate(lines) if line not in quietas]
            final = list(lines)
            for pos, line in zip(posiciones_libres, orden):
                final[pos] = line
            for pos, line in enumerate(final, start=1):
                if line.sequence != pos:
                    line.sequence = pos
            route.message_post(body=_('Visitas ordenadas por cercanía (%s fijas o sin ubicación no se movieron).') % len(quietas))

    @api.model
    def cron_generate_routes_from_templates(self):
        """Crea rutas automáticamente para cada plantilla activa usando el wizard."""
        _logger.info("Cron - Generación automática de rutas de reparto el 1 de cada mes")
        today = fields.Date.context_today(self)
        month_start = today.replace(day=1)
        next_month = (month_start + timedelta(days=31)).replace(day=1)
        month_end = next_month - timedelta(days=1)

        templates = self.env['template.delivery.route'].search([])

        for template in templates:
            if not template.delivery_route_line_ids:
                continue
            wizard = self.env['delivery.route.mass.create.wizard'].sudo().create({
                'date_from': month_start,
                'date_to': month_end,
                'template_delivery_route_id': template.id,
            })
            wizard.action_generate_routes()

class DeliveryRouteLine(models.Model):
    _name = 'delivery.route.line'
    _description = 'Delivery Route Line'

    route_id = fields.Many2one(
        'delivery.route',
        string='Ruta',
        # required=True,
        ondelete='cascade',
        copy=False,
    )
    template_route_id = fields.Many2one(
        'template.delivery.route',
        string='Recorrido',
        # required=True,
        ondelete='cascade',
        copy=False,
    )
    client_id = fields.Many2one(
        'res.partner',
        string='Client',
        required=True,
        index=True,
    )
    customer_code = fields.Char(
        related="client_id.customer_code",
        store=True,
        readonly=True,
    )
    client_address = fields.Char(
        compute="_compute_address_client_id",
        string="Address",
        readonly=True,
        store=True,
    )
    visit_status_id = fields.Many2one(
        'visit.status',
        string='Visit Status',
    )
    no_purchase_reason_id = fields.Many2one(
        'no.purchase.reason',
        string="No purchase reason"
    )
    requires_reason = fields.Boolean(
        compute='_compute_requires_reason',
        store=True,
        string="Requires Reason"
    )
    parent_delivery_type = fields.Selection(
        related='route_id.delivery_type',
        store=True,
        readonly=True
    )
    allowed_client = fields.Many2many(
        comodel_name='res.partner',
        compute='_compute_allowed_client',
    )
    sequence = fields.Integer(
        string="Sequence",
        default=10
    )
    template_order = fields.Integer(
        string="Orden",
        compute='_compute_template_order',
        store=True,
        help="Orden del cliente en la plantilla cuando se generó la visita. Si"
        " después se cambia el orden en la plantilla, los recorridos ya"
        " generados no se tocan.",
    )

    possible_customer_withdrawal = fields.Boolean("Possible Withdrawal", tracking=True)
    reason_customer_withdrawal = fields.Many2one(
        'res.partner.category',
        domain=[('parent_id.name','=','Posible Baja')],
        string="Reason of Withdrawal", tracking=True
    )
    visit_hour_from = fields.Float(
        string='Hora de Visita Desde',
        related='client_id.visit_hour_from',
        store=True,
        readonly=True,
    )
    visit_hour_to = fields.Float(
        string='Hora de Visita Hasta',
        related='client_id.visit_hour_to',
        store=True,
        readonly=True,
    )
    effective_visit_hour = fields.Float(
        string='Hora Efectiva de Visita',
    )
    sale_order_id = fields.Many2one(
        'sale.order',
        string='SO Relacionada',
    )
    stock_picking_id = fields.Many2one(
        'stock.picking',
        string='Rem. Venta',
        help='Picking de salida con los productos que el repartidor vendio al cliente en esta visita.'
    )
    withdrawal_picking_id = fields.Many2one(
        'stock.picking',
        string='Rem. Retiro',
        help='Picking de entrada con los envases que el repartidor retiro del cliente en esta visita.',
    )
    replacement_out_picking_id = fields.Many2one(
        'stock.picking',
        string='Rem. Recambio ent.',
        help='Picking de salida con los envases que el repartidor entrego al cliente en el recambio de esta visita.',
    )
    replacement_in_picking_id = fields.Many2one(
        'stock.picking',
        string='Rem. Recambio ret.',
        help='Picking de entrada con los envases que el repartidor recupero del cliente en el recambio de esta visita.',
    )
    comodato_withdrawal_picking_id = fields.Many2one(
        'stock.picking',
        string='Rem. Comodato',
        help='Picking de entrada con los envases que el servicio retiro automaticamente del cliente '
             'por una venta en comodato en esta visita. Es distinto del retiro que informa la app.',
    )
    replacement_reason_id = fields.Many2one(
        'replacement.reason',
        string='Motivo de recambio',
        help='Motivo del recambio de envases de esta visita. Es uno solo por visita.',
    )
    cobranza_id = fields.Many2one(
        'account.payment.order',
        string='Cobranza',
        help='Cobro que la app registro en esta visita.',
        copy=False,
    )
    delivery_date = fields.Date(
        string='Fecha de Visita',
        related='route_id.delivery_date',
        store=True,
    )
    sale_amount_total = fields.Monetary(
        string='Importe del Pedido',
        related='sale_order_id.amount_total',
        currency_field='sale_currency_id',
    )
    sale_currency_id = fields.Many2one(
        related='sale_order_id.currency_id',
    )
    cobranza_ids = fields.Many2many(
        'account.payment.order',
        string='Cobranzas',
        compute='_compute_cobranza_ids',
    )
    total_cobrado = fields.Float(
        string='Total cobrado',
        digits='Account',
        compute='_compute_total_cobrado',
        help='Suma de las cobranzas de la visita. No cuenta las que están en borrador o anuladas.',
    )
    origin = fields.Selection(
        selection=[
            ('plantilla', 'Plantilla'),
            ('rastrillo', 'Rastrillo automático'),
            ('fuera_de_ruta', 'Pedido desde Odoo'),
            ('app_fuera_ruta', 'Repartidor: fuera de ruta'),
            ('app_revisita', 'Repartidor: revisita'),
            ('externo', 'Aplicación externa'),
        ],
        string='Origen',
    )
    orden_fijo = fields.Boolean(
        string='Fijo',
        help='El ordenamiento por cercanía no mueve esta visita de su lugar.',
    )
    forzar_rastrillo = fields.Boolean(
        string='Forzar Rastrillo',
        copy=False,
        help='Agrega al cliente al rastrillo de este recorrido aunque no sea'
        ' cliente importante ni tenga un motivo de no compra de rastrillo.',
    )
    is_vacation = fields.Boolean(
        string='Vacaciones',
        compute='_compute_is_vacation',
        store=True,
        copy=False,
    )
    vacation_date_from = fields.Date(
        string='Vacaciones Desde',
        related='client_id.date_from',
        store=True,
        readonly=False,
    )
    vacation_date_to = fields.Date(
        string='Vacaciones Hasta',
        related='client_id.date_to',
        store=True,
        readonly=False,
    )
    frequency = fields.Selection(
        selection=[
            ('weekly', 'Weekly'),
            ('biweekly', 'Biweekly'),
            ('monthly', 'Monthly'),
        ],
        string='Frecuencia',
        compute='_compute_frequency',
        store=True,
        readonly=True,
    )
    message_ids = fields.One2many(
        'partner.distribution.message',
        'route_line_id',
        string='Mensajes',
    )
    message_text = fields.Text(
        string='Mensaje',
        compute='_compute_message_text',
    )

    visit_date_hour = fields.Datetime(
        string="Fecha/Hora Visita",
        help="Fecha y hora en que se realizo la visita"
    )

    delivery_date_hour = fields.Datetime(
        string="Fecha/Hora Envio",
        help="Fecha y hora que envia el telefono, por si esta offline.",
    )

    longitude = fields.Char(
        string="Longitud",
    )

    latitude = fields.Char(
        string="Latitud",
    )

    meters = fields.Char(
        string="Metros",
        help="Se establece como -1 en caso de no haber podido ser calculado."
    )

    app_user = fields.Char(
        string="Usuario App",
        help="Usuario de la app que creo/actualizo esta linea."
    )


    @api.depends('message_ids', 'message_ids.message_text')
    def _compute_message_text(self):
        for rec in self:
            rec.message_text = rec.message_ids[:1].message_text if rec.message_ids else False

    def _is_client_on_vacation(self, delivery_date):
        """El cliente está de vacaciones para esa fecha si su estado es
        'holidays' y la fecha cae dentro de su rango date_from/date_to
        (los límites no definidos se consideran abiertos)."""
        self.ensure_one()
        partner = self.client_id
        if not delivery_date or partner.state != 'holidays':
            return False
        if partner.date_from and delivery_date < partner.date_from:
            return False
        if partner.date_to and delivery_date > partner.date_to:
            return False
        return True

    @api.depends(
        'client_id.state',
        'client_id.date_from',
        'client_id.date_to',
        'route_id.delivery_date',
        'route_id.state',
    )
    def _compute_is_vacation(self):
        """Se calcula en vivo (visible en cualquier estado del recorrido) para
        que se vea antes de cerrar. Una vez que el recorrido se cierra, queda
        congelado con el valor que tenía en ese momento, para trazabilidad y
        para el cálculo de frecuencia (RF-6)."""
        for rec in self:
            if rec.route_id and rec.route_id.state == 'closed':
                rec.is_vacation = rec.is_vacation
                continue
            rec.is_vacation = rec._is_client_on_vacation(rec.route_id.delivery_date)

    @api.depends(
        'client_id',
        'route_id.template_delivery_route_id',
        'template_route_id',
        'client_id.distributions_ids.distribution',
        'client_id.distributions_ids.frequency',
    )
    def _compute_frequency(self):
        for rec in self:
            template = rec.template_route_id or rec.route_id.template_delivery_route_id
            if not rec.client_id or not template:
                rec.frequency = False
                continue
            dist = rec.client_id.distributions_ids.filtered(
                lambda d: d.distribution.id == template.id
            )
            rec.frequency = dist[:1].frequency if dist else False

    @api.constrains('sequence', 'template_route_id', 'route_id')
    def _check_template_sequence_unique(self):
        """El orden de una plantilla no puede repetirse (T17813). Solo aplica a
        las líneas de plantilla: en un recorrido se puede ordenar a mano y
        'Ordenar por cercanía' reasigna posiciones sin esta restricción."""
        if self.env.context.get('defer_template_sequence_check'):
            # Escritura desde la plantilla (p. ej. arrastrar filas): el orden
            # pasa por estados intermedios repetidos; se valida al terminar.
            return
        template_lines = self.filtered(lambda l: l.template_route_id and not l.route_id)
        if not template_lines:
            return
        self.env['delivery.route.line'].flush_model(['sequence', 'template_route_id', 'route_id'])
        self.env.cr.execute("""
            SELECT t.name, drl.sequence, count(*)
              FROM delivery_route_line drl
              JOIN template_delivery_route t ON t.id = drl.template_route_id
             WHERE drl.route_id IS NULL
               AND drl.template_route_id IN %s
             GROUP BY t.name, drl.template_route_id, drl.sequence
            HAVING count(*) > 1
             ORDER BY t.name, drl.sequence
             LIMIT 5
        """, (tuple(template_lines.template_route_id.ids),))
        repeated = self.env.cr.fetchall()
        if repeated:
            detail = ', '.join(
                _('%(template)s: orden %(seq)s (%(n)s clientes)', template=name, seq=seq, n=n)
                for name, seq, n in repeated
            )
            raise ValidationError(_(
                'El orden de los clientes no puede repetirse dentro de una plantilla. %s',
                detail,
            ))

    @api.model
    def _renumber_template_lines(self, templates):
        """Deja el orden de cada plantilla consecutivo (1, 2, 3...) sin cambiar
        el orden relativo. Se usa al borrar clientes, para no dejar huecos
        (T17813)."""
        lines = self.search(
            [('template_route_id', 'in', templates.ids), ('route_id', '=', False)],
            order='template_route_id, sequence, id',
        )
        position = {}
        for line in lines:
            tid = line.template_route_id.id
            position[tid] = position.get(tid, 0) + 1
            if line.sequence != position[tid]:
                # Se renumera en pasos intermedios con repetidos transitorios.
                line.with_context(defer_template_sequence_check=True).sequence = position[tid]

    @api.model
    def _assign_template_sequences(self, vals_list):
        """Las líneas de plantilla nuevas sin orden propio (o con el 10 por
        defecto ya ocupado) toman el siguiente libre de su plantilla, que
        arranca en 1. Evita que todas queden en 10 (T17813)."""
        default = self._fields['sequence'].default(self)
        next_by_template = {}
        for vals in vals_list:
            template_id = vals.get('template_route_id')
            if not template_id or vals.get('route_id'):
                continue
            if template_id not in next_by_template:
                self.env.cr.execute(
                    "SELECT COALESCE(MAX(sequence), 0) FROM delivery_route_line"
                    " WHERE template_route_id = %s AND route_id IS NULL", (template_id,))
                next_by_template[template_id] = self.env.cr.fetchone()[0]
            if vals.get('sequence') in (None, False, default):
                next_by_template[template_id] += 1
                vals['sequence'] = next_by_template[template_id]
            else:
                next_by_template[template_id] = max(next_by_template[template_id], vals['sequence'])
        return vals_list

    @api.model_create_multi
    def create(self, vals_list):
        vals_list = self._assign_template_sequences([dict(vals) for vals in vals_list])
        recs = super().create(vals_list)

        for rec, vals in zip(recs, vals_list):
            reason = vals.get('reason_customer_withdrawal')
            if reason and rec.client_id:
                category = self.env['res.partner.category'].browse(reason)
                if category not in rec.client_id.category_id:
                    rec.client_id.write({
                        'category_id': [(4, category.id)]
                    })
        recs._handle_rake_line_creation()
        recs._sync_partner_distribution()
        return recs

    def write(self, vals):
        vacation_field_map = {'vacation_date_from': 'date_from', 'vacation_date_to': 'date_to'}
        super_vals = vals
        if vacation_field_map.keys() & vals.keys():
            # Estos dos campos son related+store al cliente. Si se dejan pasar
            # por el write() normal, el ORM propaga cada uno por separado con
            # una escritura propia sobre res.partner, lo que puede violar
            # transitoriamente la restricción date_from <= date_to (p.ej. al
            # escribir primero la nueva date_from mientras la date_to vieja
            # todavía es anterior). Por eso se escriben juntas, en un solo
            # write sobre el partner.
            partner_vals = {
                target: vals[field]
                for field, target in vacation_field_map.items()
                if field in vals
            }
            for rec in self.filtered('client_id'):
                rec.client_id.write(partner_vals)
            super_vals = {k: v for k, v in vals.items() if k not in vacation_field_map}

        # save previous reason
        old_data = {
            rec.id: {
                'old_reason': rec.reason_customer_withdrawal.id if rec.reason_customer_withdrawal else None
            } for rec in self
        }

        res = super().write(super_vals) if super_vals else True

        for rec in self:
            old_reason = old_data[rec.id]['old_reason']
            new_reason = rec.reason_customer_withdrawal
            partner = rec.client_id

            if vals.get('possible_customer_withdrawal') is False:
                rec.reason_customer_withdrawal = False
                if old_reason and old_reason in partner.category_id.ids:
                    partner.category_id = [(3, old_reason)]

            if vals.get('possible_customer_withdrawal') is True and new_reason:
                if new_reason.id not in partner.category_id.ids:
                    partner.category_id = [(4, new_reason.id)]

            if vals.get('reason_customer_withdrawal') and 'possible_customer_withdrawal' not in vals:
                if old_reason and old_reason in partner.category_id.ids:
                    partner.category_id = [(3, old_reason)]
                if new_reason and new_reason.id not in partner.category_id.ids:
                    partner.category_id = [(4, new_reason.id)]

        if 'no_purchase_reason_id' in vals or vals.get('forzar_rastrillo'):
            self._handle_rake_line_creation()

        if 'client_id' in vals or 'template_route_id' in vals:
            self._sync_partner_distribution()

        return res

    def _sync_partner_distribution(self):
        """Crea el partner.distribution correspondiente cuando una línea de
        plantilla (template_route_id, sin route_id) queda con un cliente
        asignado, para que quede reflejado en distributions_ids del partner."""
        if self.env.context.get('no_sync_distribution'):
            return
        for rec in self:
            if not rec.template_route_id or rec.route_id or not rec.client_id:
                continue
            existing = self.env['partner.distribution'].search([
                ('distribution', '=', rec.template_route_id.id),
                ('partner_id', '=', rec.client_id.id),
            ], limit=1)
            if not existing:
                self.env['partner.distribution'].create({
                    'distribution': rec.template_route_id.id,
                    'partner_id': rec.client_id.id,
                })

    def _handle_rake_line_creation(self):
        if self.env.context.get('_creating_rake_line'):
            return
        for rec in self:
            if rec.origin == 'rastrillo':
                continue
            # Automático: motivo de no compra de rastrillo, y cliente importante
            # si el motivo lo exige (rake_only_important). Forzado (minuta del
            # 01/10/2026): cualquier visita de un recorrido marcada con
            # "Forzar Rastrillo".
            reason = rec.no_purchase_reason_id
            automatico = reason.is_rake and (not reason.rake_only_important or rec.client_id.is_important_client)
            forzado = rec.forzar_rastrillo and rec.route_id
            if not (automatico or forzado):
                continue
            # Un cliente tiene como maximo 2 lineas por recorrido, de cualquier origen.
            if not rec.route_id or self.search_count([
                ('route_id', '=', rec.route_id.id),
                ('client_id', '=', rec.client_id.id),
            ]) >= 2:
                continue
            self.with_context(_creating_rake_line=True).create([{
                'route_id': rec.route_id.id,
                'template_route_id': rec.template_route_id.id,
                'client_id': rec.client_id.id,
                'sequence': rec.sequence,
                'possible_customer_withdrawal': rec.possible_customer_withdrawal,
                'reason_customer_withdrawal': rec.reason_customer_withdrawal.id,
                'effective_visit_hour': rec.effective_visit_hour,
                'sale_order_id': rec.sale_order_id.id,
                'stock_picking_id': rec.stock_picking_id.id,
                'withdrawal_picking_id': rec.withdrawal_picking_id.id,
                'replacement_out_picking_id': rec.replacement_out_picking_id.id,
                'replacement_in_picking_id': rec.replacement_in_picking_id.id,
                'comodato_withdrawal_picking_id': rec.comodato_withdrawal_picking_id.id,
                'replacement_reason_id': rec.replacement_reason_id.id,
                'cobranza_id': rec.cobranza_id.id,
                'origin': 'rastrillo',
            }])

    def unlink(self):
        templates = self.filtered(lambda l: l.template_route_id and not l.route_id).template_route_id
        res = self._unlink_route_lines()
        if templates and not self.env.context.get('defer_template_sequence_check'):
            self.env['delivery.route.line']._renumber_template_lines(templates)
        return res

    def _unlink_route_lines(self):
        for rec in self:
            reason = rec.reason_customer_withdrawal

            if reason and reason.id in rec.client_id.category_id.ids:
                rec.client_id.category_id = [(3, reason.id)]

            rec.route_message_post()

        if not self.env.context.get('no_sync_distribution'):
            template_lines = self.filtered(lambda r: r.template_route_id and not r.route_id)
            distributions_to_unlink = self.env['partner.distribution']
            for rec in template_lines:
                distributions_to_unlink |= self.env['partner.distribution'].search([
                    ('distribution', '=', rec.template_route_id.id),
                    ('partner_id', '=', rec.client_id.id),
                ])
            res = super().unlink()
            distributions_to_unlink.with_context(no_sync_distribution=True).unlink()
            return res

        return super().unlink()

    @api.onchange('possible_customer_withdrawal')
    def _onchange_possible_customer_withdrawal(self):
        if not self.possible_customer_withdrawal:
            self.reason_customer_withdrawal = False

    @api.depends('client_id.street', 'client_id.num', 'client_id.floor', 'client_id.apartment', 'client_id.city', 'client_id.state_id')
    def _compute_address_client_id(self):
        for record in self:
            if record.client_id:
                # Construimos la dirección de manera condicional
                address_parts = []
                if record.client_id.street:
                    address_part = record.client_id.street
                    if record.client_id.num:
                        address_part += " " + str(record.client_id.num)  # Concatenamos el número de la calle
                    address_parts.append(address_part)
                if record.client_id.floor:
                    address_parts.append("Piso " + str(record.client_id.floor))
                if record.client_id.apartment:
                    address_parts.append("Depto " + str(record.client_id.apartment))
                if record.client_id.city:
                    address_parts.append(record.client_id.city)
                if record.client_id.state_id:
                    address_parts.append(record.client_id.state_id.name)
                # Asignamos la dirección construida (se hace join de los componentes)
                record.client_address = ', '.join(address_parts) if address_parts else ''
            else:
                # Si no hay partner, dejamos el campo vacío
                record.client_address = ''

    @api.depends(
    'route_id',
    'template_route_id',
    'template_route_id.day',
    'parent_delivery_type',
    )
    def _compute_allowed_client(self):
        partner_obj = self.env['res.partner']
        for rec in self:
            rec.allowed_client = partner_obj.browse()
            if rec.template_route_id:
                rec.allowed_client = partner_obj.search([('visit_day', '=', rec.template_route_id.day)], limit=None)

    @api.depends('template_route_id', 'route_id.template_delivery_route_id', 'client_id')
    def _compute_template_order(self):
        # En la línea de la plantilla es su propio orden; en la del recorrido,
        # el de la línea de plantilla del mismo cliente al generarse. No
        # depende de 'sequence': es una foto, no se mueve si cambia la plantilla.
        route_lines = self.filtered('route_id')
        for rec in self - route_lines:
            rec.template_order = rec.sequence
        template_lines = self.env['delivery.route.line'].search([
            ('route_id', '=', False),
            ('template_route_id', 'in', route_lines.route_id.template_delivery_route_id.ids),
            ('client_id', 'in', route_lines.client_id.ids),
        ], order='sequence, id')
        order_by_key = {}
        for line in template_lines:
            order_by_key.setdefault((line.template_route_id.id, line.client_id.id), line.sequence)
        for rec in route_lines:
            rec.template_order = order_by_key.get(
                (rec.route_id.template_delivery_route_id.id, rec.client_id.id), 0)

    @api.depends(
        'visit_status_id',
        'visit_status_id.requires_reason'
    )
    def _compute_requires_reason(self):
        for rec in self:
            if rec.visit_status_id:
                rec.requires_reason = rec.visit_status_id.requires_reason
            else:
                rec.requires_reason = False

    @api.depends('client_id', 'delivery_date')
    def _compute_cobranza_ids(self):
        # Minuta del 01/10/2026: la visita no guarda vínculo con el cobro, así
        # que se muestran los recibos del cliente con la fecha de la visita.
        Recibo = self.env['account.payment.order']
        visitas = self.filtered(lambda l: l.client_id and l.delivery_date)
        (self - visitas).cobranza_ids = False
        recibos_por_visita = defaultdict(lambda: Recibo)
        if visitas:
            for recibo in Recibo.search([
                ('type', '=', 'receipt'),
                ('state', '!=', 'cancel'),
                ('partner_id', 'in', visitas.client_id.ids),
                ('date', 'in', list(set(visitas.mapped('delivery_date')))),
            ], order='id'):
                recibos_por_visita[recibo.partner_id.id, recibo.date] |= recibo
        for visita in visitas:
            visita.cobranza_ids = recibos_por_visita[visita.client_id.id, visita.delivery_date]

    @api.depends('cobranza_ids')
    def _compute_total_cobrado(self):
        # En account.payment.order el importe es "amount" (en la base figura como
        # "Tax Amount"): es el total de la orden y coincide con lo que acredita
        # su asiento en la cuenta a cobrar del cliente. No se almacena porque el
        # campo no es almacenado; el total del pie se suma sobre las visitas
        # que muestra la lista.
        for visita in self:
            visita.total_cobrado = sum(
                visita.cobranza_ids.filtered(lambda o: o.state not in ('draft', 'cancel')).mapped('amount')
            )

    def action_ver_cobranzas(self):
        self.ensure_one()
        recibos = self.cobranza_ids
        action = self.env['ir.actions.act_window']._for_xml_id(
            'l10n_ar_eynes.account_customer_payment_order_action')
        action.update(
            name=_('Cobranzas'),
            domain=[('id', 'in', recibos.ids)],
            context={'default_type': 'receipt', 'default_disable_retentions': True, 'create': False},
        )
        if len(recibos) == 1:
            action.update(
                res_id=recibos.id,
                views=[(view_id, tipo) for view_id, tipo in action['views'] if tipo == 'form'],
            )
        return action

    def _valid_field_parameter(self, field, name):
        return name == 'tracking' or super()._valid_field_parameter(field, name)

    def route_message_post(self):
        route = self.route_id
        if route:
            context_note = self.env.context.get('chatter_note', '')
            customer_name = self.client_id.name
            message = _("The customer %(customer)s was deleted ") % {'customer': customer_name}
            if context_note:
                message += context_note

            route.message_post(
                body=message,
            )
