from odoo import fields, models

# Marca de contexto del servicio de alta. Es un objeto y no True para que no se
# pueda enviar en el contexto de una llamada externa (JSON solo manda valores).
CUSTOMER_INTAKE_SERVICE = object()


class ResPartner(models.Model):
    _inherit = "res.partner"

    intake_external_id = fields.Char(
        string="ID externo (middleware)",
        copy=False,
        readonly=True,
        help="ID de la peticion de la request del servicio de alta de clientes, usado para no duplicar"
        " clientes ante reintentos.",
    )

    external_salesperson_name = fields.Char(string="Vendedor externo", copy=False, readonly=True)
    external_salesperson_code = fields.Char(string="Código de vendedor externo", copy=False, readonly=True)

    _intake_external_id_uniq = models.Constraint(
        "UNIQUE(intake_external_id)",
        "Ya existe un contacto con ese ID externo.",
    )

    def _set_multicompany_account_fiscal_position(self, property_account_position_id):
        # l10n_ar_eynes copia la posicion fiscal a las demas companias y las
        # busca sin sudo: al usuario del servicio, que no las tiene todas, le
        # da AccessError. Solo en el alta del servicio se ejecuta con sudo.
        if self.env.context.get("ivess_customer_intake") is CUSTOMER_INTAKE_SERVICE:
            self = self.sudo()
        return super(ResPartner, self)._set_multicompany_account_fiscal_position(
            property_account_position_id
        )
