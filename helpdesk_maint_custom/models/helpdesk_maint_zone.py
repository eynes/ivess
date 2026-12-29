# Copyright 2026 Eynes
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html).
from odoo import fields, models


class HelpdeskMaintZone(models.Model):
    _name = "helpdesk.maint.zone"
    _description = "Maintenance Ticket Zone"
    _order = "sequence, name"

    name = fields.Char(required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)

    _name_uniq = models.Constraint("unique(name)", "The zone name must be unique.")
