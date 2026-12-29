# -*- coding: utf-8 -*-

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError
from dateutil.rrule import rrule, WEEKLY
from datetime import datetime, timedelta


WEEKDAY_MAPPING = {
    'monday': 0,
    'tuesday': 1,
    'wednesday': 2,
    'thursday': 3,
    'friday': 4,
    'saturday': 5,
    'sunday': 6
}

class DeliveryRouteMassCreateWizard(models.TransientModel):
    _name = 'delivery.route.mass.create.wizard'
    _inherit = ['visit.schedule.mixin']
    _description = 'Wizard to mass create delivery routes'

    date_from = fields.Date(string="Fecha Desde", required=True)
    date_to = fields.Date(string="Fecha Hasta", required=True)
    template_delivery_route_id = fields.Many2one('template.delivery.route', string="Plantilla", required=True)

    def _validate_dates(self):
        """Valida que la fecha de inicio (date_from) no sea mayor que la fecha de fin (date_to).
            Si la fecha de inicio es posterior a la fecha de fin, lanza un error de validación.
        """
        for record in self:
            if record.date_from and record.date_to and record.date_from > record.date_to:
                raise ValidationError(_("The Start Date must be less than or equal to the End Date."))

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        """Verifica que las fechas sean válidas cuando se guarde el registro."""
        self._validate_dates()

    @api.onchange('date_from', 'date_to')
    def _onchange_dates(self):
        self._validate_dates()

    def route_exists(self, date, template_delivery_route_id):
        from datetime import date as date_type
        if not isinstance(date, date_type):
            date = date.date()
        return self.env['delivery.route'].search_count([
            ('delivery_date', '=', date),
            ('template_delivery_route_id', '=', template_delivery_route_id)
        ])

    def prepare_vals_delivery_route(self, date):
        """Prepara los valores necesarios para crear una nueva ruta de entrega.
        Args:
            date (date): Fecha de la entrega.
        Returns:
            dict: Diccionario con los valores para la creación de la ruta.
        """
        return {
            'name': "{} {}".format(self.template_delivery_route_id.name, date),
            'template_delivery_route_id': self.template_delivery_route_id.id,
            'delivery_date': date,
            'truck_id': self.template_delivery_route_id.truck_id.id,
            'delivery_number_id': self.template_delivery_route_id.delivery_number_id.id,
            # 'allow_price_editing': self.template_delivery_route_id.allow_price_editing,
            # 'allow_reordering': self.template_delivery_route_id.allow_reordering,
            'create_from_wizard': True,
        }

    def get_dates(self, assigned_weekday_index):
        """Genera una lista de fechas dentro del rango seleccionado, filtrando por el día de la semana asignado.
        Args:
            assigned_weekday_index (int): Índice del día de la semana (0=Lunes, 6=Domingo).
        Returns:
            list[datetime]: Lista de fechas en las que ocurren las entregas.
        """
        return list(
            rrule(
                WEEKLY, 
                dtstart=self.date_from, 
                until=self.date_to, 
                byweekday=assigned_weekday_index
            )
        )

    def action_generate_routes(self):
        """Genera rutas de reparto en función del período seleccionado y el día de la semana asignado.
        - Verifica si hay clientes asignados al modelo de ruta de entrega.
        - Obtiene todas las fechas dentro del rango que coincidan con el día de la semana especificado.
        - Crea las rutas de entrega.
        - Asigna los clientes a visitar en las rutas generadas.
        Returns:
            dict: Acción para abrir la vista de las rutas generadas.
        """
        self.ensure_one()
        template_route = self.template_delivery_route_id
        assigned_weekday = template_route.day 
        customers_to_visit = template_route.delivery_route_line_ids
        
        if not customers_to_visit:
            raise ValidationError(_("No customers to visit in the selected Delivery Assignment."))

        assigned_weekday_index = WEEKDAY_MAPPING.get(assigned_weekday)
        if assigned_weekday_index is None:
            raise ValidationError(_("Invalid day of the week in the Delivery Assignment."))

        # Genera todas las fechas en el rango que coincidan con el día de la semana
        dates = self.get_dates(assigned_weekday_index)
        if not dates:
            raise ValidationError(_("The selected date range does not contain any occurrence of the template's weekday."))

        created_routes = self.env['delivery.route']
        for current_date in dates:
            date = current_date.date()
            data = self.prepare_vals_delivery_route(date=date)
            if self.route_exists(date, data.get('template_delivery_route_id')):
                continue
            delivery_route = self.env['delivery.route'].with_context({'create_from_wizard': True}).create(data)
            created_routes |= delivery_route

        self.set_client_to_visit(created_routes)

        # Mostrar todas las rutas del template en el rango, no solo las nuevas
        all_routes = self.env['delivery.route'].search([
            ('template_delivery_route_id', '=', template_route.id),
            ('delivery_date', '>=', self.date_from),
            ('delivery_date', '<=', self.date_to),
        ])

        return {
            'type': 'ir.actions.act_window',
            'name': _('Recorridos Generados'),
            'res_model': 'delivery.route',
            'view_mode': 'list,form',
            'domain': [('id', 'in', all_routes.ids)],
            'target': 'current',
        }

    def set_client_to_visit(self, created_routes):
        """Asigna los clientes a las rutas generadas según su próxima fecha
        esperada de visita (partner.distribution.last_visit_date +
        frecuencia), con el mismo criterio que
        delivery.route._generate_next_week_route. Si el cliente nunca fue
        visitado (last_visit_date vacío), se lo incluye en todas las fechas
        candidatas del rango (criterio conservador).
        Args:
            created_routes (recordset): Conjunto de rutas de entrega creadas.
        """
        self.ensure_one()
        template = self.template_delivery_route_id
        route_dates = sorted(route.delivery_date for route in created_routes)
        if not route_dates:
            return

        distributions = self.env['partner.distribution'].search([
            ('distribution', '=', template.id),
        ])

        lines_to_create = []
        for dist in distributions:
            client = dist.partner_id
            if not client:
                continue

            candidates = [date for date in route_dates if dist._allows_visit_on(date)]
            if not dist.last_visit_date:
                selected_dates = candidates
            else:
                selected_dates = []
                cursor_date = dist.last_visit_date
                for candidate in candidates:
                    expected = dist._compute_next_visit_date(
                        cursor_date, dist.frequency, dist.visit_day
                    )
                    if expected and expected <= candidate:
                        selected_dates.append(candidate)
                        cursor_date = candidate

            for route in created_routes.filtered(lambda r: r.delivery_date in selected_dates):
                rastrillo_exists = any(
                    l.client_id.id == client.id and l.origin == 'rastrillo'
                    for l in route.delivery_route_line_ids
                )
                if not rastrillo_exists:
                    lines_to_create.append({
                        'route_id': route.id,
                        'client_id': client.id,
                        'sequence': dist.route_line_id.sequence if dist.route_line_id else 10,
                        'origin': 'plantilla',
                        'visit_status_id': False,
                        'no_purchase_reason_id': False,
                    })

        if lines_to_create:
            self.env['delivery.route.line'].create(lines_to_create)