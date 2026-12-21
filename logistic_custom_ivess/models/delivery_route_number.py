from odoo import _, api, models, fields
from odoo.exceptions import ValidationError


class DeliveryRouteNumberCategory(models.Model):
    _name = 'delivery.route.number.category'
    _description = 'Delivery Route Number Category'

    name = fields.Char(string="Nombre", required=True)


class DeliveryRouteNumber(models.Model):
    _name = 'delivery.route.number'
    _description = 'Delivery Route Number'
    _rec_name = 'number'

    _unique_delivery_route_number = models.Constraint(
        'UNIQUE(number)',
        'The delivery route number must be unique.',
    )
    _unique_location_id = models.Constraint(
        'UNIQUE(location_id)',
        'Esa ubicación ya está vinculada a otro reparto.',
    )

    def _get_default_number(self):
        last_route = self.search([], order='number desc', limit=1)
        return last_route.number + 1 if last_route else 1

    number = fields.Integer(
        string="Number",
        default=_get_default_number
    )
    truck_id = fields.Many2one(
       'fleet.vehicle',
       string='Truck License Plate',
    )
    allow_price_editing = fields.Boolean(string="Allow Price Editing")
    allow_free_of_charge = fields.Boolean(string="Allow Free Of Charge")
    allow_reordering = fields.Boolean(
        string="Enable Reordering",
        help="Enables reordering of customers in delivery routes.",
    )
    allow_previous_price = fields.Boolean(string='Allow Previous Price')
    allow_sale_without_stock = fields.Boolean(string='Allow sale without stock')
    allow_closing_with_rake = fields.Boolean(string='Allow closing with rake')
    is_technical_delivery = fields.Boolean(string="Is Technical Delivery", default=False)
    allow_cash_sale = fields.Boolean(
        string='Allow Cash Sale',
        required=True,
        tracking=True,
        default=False,
        help="If checked, this delivery number permits sales paid in cash."
    )
    allow_manual_address = fields.Boolean(
        string='Allow Manual Address',
        default=True,
        help="If checked, customers can enter a manual address for this delivery."
    )
    remittance_sequence_ids = fields.Many2many(
        'ir.sequence',
        'delivery_route_number_remittance_seq_rel',
        'route_number_id',
        'sequence_id',
        string='Remittance Booklets',
    )
    collection_journal_ids = fields.Many2many(
        'account.journal',
        'delivery_route_number_collection_journal_rel',
        'route_number_id',
        'journal_id',
        string='Collection Booklets',
        domain=[('type', 'in', ['receipt'])],
    )
    repair_order_sequence_ids = fields.Many2many(
        'ir.sequence',
        'delivery_route_number_repair_seq_rel',
        'route_number_id',
        'sequence_id',
        string='Repair Orders Booklets',
    )
    route_number_journal_id = fields.Many2one(
        'account.journal',
        string='Route Number Journal',
        domain=[('type', 'in', ['receipt'])],
    )
    cash_journal_id = fields.Many2one(
        'account.journal',
        string='Diario de efectivo',
        domain=[('type', '=', 'cash')],
        help='Diario de efectivo donde se registran las cobranzas en efectivo que informa la app en este reparto.',
    )
    region_id = fields.Many2one(
        'delivery.route.region',
        string='Región',
    )
    license_plate = fields.Char(
        string='Patente',
        related='truck_id.license_plate',
        store=True,
        readonly=True,
    )
    supervisor_id = fields.Many2one(
        'res.partner',
        string='Supervisor',
    )
    conductor_id = fields.Many2one(
        'res.partner',
        string='Conductor',
    )
    ayudante_id = fields.Many2one(
        'res.partner',
        string='Ayudante',
    )
    category_id = fields.Many2one(
        'delivery.route.number.category',
        string='Categoría',
    )
    location_id = fields.Many2one(
        'stock.location',
        string='Ubicación',
    )

    date_from = fields.Date(
        string='Fecha Desde',
    )
    date_to = fields.Date(
        string='Fecha Hasta',
    )

    @api.constrains('allow_previous_price', 'date_from', 'date_to')
    def _check_date_from_to_required(self):
        for record in self:
            if record.allow_previous_price and not (record.date_from and record.date_to):
                raise ValidationError(
                    "Debe completar 'Fecha Desde' y 'Fecha Hasta' cuando 'Permitir precio anterior' está habilitado."
                )

    def _get_target_route(self):
        self.ensure_one()
        number_id = self._origin.id
        today = fields.Date.today()
        route = self.env['delivery.route'].search([
            ('delivery_number_id', '=', number_id),
            ('state', 'in', ('in_progress', 'return_to_factory')),
        ], order='delivery_date desc', limit=1)
        if route:
            return route
        return self.env['delivery.route'].search([
            ('delivery_number_id', '=', number_id),
            ('state', 'in', ('draft', 'sincronizado')),
            ('delivery_date', '>=', today),
        ], order='delivery_date asc', limit=1)

    # helper para servicios web ivess
    def _get_booklets_data(self):
        self.ensure_one()
        return {
            'remittances': [{
                'id': sequence.id,
                'prefix': sequence.prefix,
                'next_number': sequence.number_next_actual,
            } for sequence in self.remittance_sequence_ids],
            'collections': [{
                'id': journal.id,
                'prefix': journal.code,
                'next_number': journal.sequence_number_next,
            } for journal in self.collection_journal_ids],
            'repair_orders': [{
                'id': sequence.id,
                'prefix': sequence.prefix,
                'next_number': sequence.number_next_actual,
            } for sequence in self.repair_order_sequence_ids],
        }


class DeliveryRouteNumberMessage(models.Model):
    _name = 'delivery.route.number.message'
    _description = 'Mensaje General por Reparto'

    delivery_route_number_ids = fields.Many2many(
        'delivery.route.number',
        string='Reparto',
    )
    route_ids = fields.Many2many(
        'delivery.route',
        string='Recorrido',
        readonly=True,
    )
    message_text = fields.Text(
        string='Mensaje',
        required=True,
    )
    apply_to_all = fields.Boolean(
        string='Todos / Aplicar a todos',
    )

    @api.constrains('apply_to_all', 'delivery_route_number_ids')
    def _check_delivery_route_number_ids(self):
        for record in self:
            if not record.apply_to_all and not record.delivery_route_number_ids:
                raise ValidationError(_(
                    "Debe seleccionar al menos un reparto o marcar 'Todos / Aplicar a todos'."
                ))


