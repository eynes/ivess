from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    # La vista del bloque "Dirección de Entrega" hereda de la ficha y usa los
    # campos delivery_*, que ya no existen: si queda en la base, Odoo la valida
    # antes de borrarla al final de la carga del módulo y falla la actualización.
    env = api.Environment(cr, SUPERUSER_ID, {})
    view = env.ref(
        "ivess_partner_custom.view_partner_form_direccion_entrega",
        raise_if_not_found=False,
    )
    if view:
        view.unlink()
