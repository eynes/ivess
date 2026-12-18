import logging

from odoo import SUPERUSER_ID, api
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

CALLE = ("street", "street2", "num", "floor", "door", "apartment")
ZONA = ("city", "city_id", "state_id", "zip", "country_id")


def migrate(cr, version):
    cr.execute(
        "SELECT 1 FROM information_schema.columns"
        " WHERE table_name = 'res_partner' AND column_name = 'delivery_street'"
    )
    if not cr.fetchone():
        return
    env = api.Environment(cr, SUPERUSER_ID, {"active_test": False})
    Partner = env["res.partner"]

    # Todos los que tienen algo de dirección de entrega: se les recalcula
    # direccion_completa para sacarle el "Entrega: ...".
    cr.execute(
        "SELECT id FROM res_partner"
        " WHERE delivery_partner_id IS NOT NULL OR COALESCE(delivery_street, '') != ''"
    )
    con_entrega = Partner.browse([r[0] for r in cr.fetchall()])

    # Los que tienen calle de entrega distinta de la del contacto.
    cr.execute(
        """
        SELECT id, delivery_street, delivery_street2, delivery_num, delivery_floor,
               delivery_door, delivery_apartment, delivery_city, delivery_city_id,
               delivery_state_id, delivery_zip, delivery_country_id
          FROM res_partner
         WHERE COALESCE(delivery_street, '') != ''
           AND (COALESCE(delivery_street, ''), COALESCE(delivery_street2, ''),
                COALESCE(delivery_num, ''), COALESCE(delivery_floor, ''),
                COALESCE(delivery_door, ''), COALESCE(delivery_apartment, ''),
                COALESCE(NULLIF(delivery_city, ''), city, ''),
                COALESCE(NULLIF(delivery_zip, ''), zip, ''))
               IS DISTINCT FROM
               (COALESCE(street, ''), COALESCE(street2, ''), COALESCE(num, ''),
                COALESCE(floor, ''), COALESCE(door, ''), COALESCE(apartment, ''),
                COALESCE(city, ''), COALESCE(zip, ''))
        """
    )
    movidos = Partner
    for row in cr.dictfetchall():
        partner = Partner.browse(row["id"])
        anterior = partner._texto_direccion("")
        vals = {f: row["delivery_" + f] or False for f in CALLE}
        vals.update({f: row["delivery_" + f] for f in ZONA if row["delivery_" + f]})
        partner.write(vals)  # de a uno: el write de l10n_ar_eynes no acepta varios
        partner.message_post(
            body="Se unificó la dirección del contacto: la dirección de entrega pasó a"
            " ser la dirección del contacto. Dirección anterior: %s" % (anterior or "-")
        )
        movidos |= partner

    env.add_to_compute(Partner._fields["direccion_completa"], con_entrega)
    con_entrega.flush_recordset(["direccion_completa"])

    # El write de la calle deja las coordenadas en 0: se vuelven a calcular.
    try:
        movidos.with_context(force_geo_localize=True).geo_localize()
    except UserError as error:
        _logger.warning("ivess_partner_custom: no se pudo geolocalizar: %s", error)
    sin_coord = movidos.filtered(
        lambda p: not p.partner_latitude and not p.partner_longitude
    )
    _logger.info(
        "ivess_partner_custom: %s contactos pasaron a la dirección de entrega;"
        " sin coordenadas: %s", len(movidos), sin_coord.ids,
    )
