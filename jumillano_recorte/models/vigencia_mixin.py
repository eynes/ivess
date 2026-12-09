from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class JumillanoVigenciaMixin(models.AbstractModel):
    """Vigencia hacia adelante (date_from / date_to) sobre una clave.

    Al crear una fila con date_from futura, cierra la vigente anterior de la
    misma clave (date_to = date_from - 1 día) sin tocar lo ya ejecutado.
    Reutilizable por 2.1 y 5.1. Los modelos definen ``_vigencia_keys``.
    """

    _name = "jumillano.vigencia.mixin"
    _description = "Mixin de vigencia hacia adelante"

    _vigencia_keys = []

    date_from = fields.Date(
        string="Vigente desde", required=True, default=fields.Date.context_today
    )
    date_to = fields.Date(string="Vigente hasta", help="Vacío = vigente.")

    def _vigencia_domain(self, vals):
        domain = []
        for key in self._vigencia_keys:
            value = vals.get(key)
            if isinstance(value, models.BaseModel):
                value = value.id
            domain.append((key, "=", value or False))
        return domain

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            date_from = fields.Date.to_date(
                vals.get("date_from")
            ) or fields.Date.context_today(self)
            previous = self.search(
                self._vigencia_domain(vals)
                + [
                    ("date_from", "<", date_from),
                    "|",
                    ("date_to", "=", False),
                    ("date_to", ">=", date_from),
                ]
            )
            previous.write({"date_to": date_from - timedelta(days=1)})
        return super().create(vals_list)

    @api.constrains("date_from", "date_to")
    def _check_vigencia_dates(self):
        for rec in self:
            if rec.date_to and rec.date_to < rec.date_from:
                raise ValidationError(
                    self.env._(
                        "'Vigente hasta' no puede ser anterior a 'Vigente desde'."
                    )
                )

    @api.constrains("date_from", "date_to")
    def _check_vigencia_overlap(self):
        for rec in self:
            vals = {key: rec[key] for key in self._vigencia_keys}
            domain = self._vigencia_domain(vals) + [("id", "!=", rec.id)]
            domain += [("date_from", "<=", rec.date_to)] if rec.date_to else []
            domain += ["|", ("date_to", "=", False), ("date_to", ">=", rec.date_from)]
            if self.search_count(domain):
                raise ValidationError(
                    self.env._(
                        "Ya existe una vigencia superpuesta para la misma clave."
                    )
                )
