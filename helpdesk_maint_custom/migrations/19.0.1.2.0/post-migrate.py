# Copyright 2026 Eynes
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html).
import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Copia la selección `line` al many2one `zone_id`.

    Cada zona inicial tiene el xml_id `zone_<valor de line>`.
    """
    cr.execute(
        """
        UPDATE helpdesk_ticket t
           SET zone_id = d.res_id
          FROM ir_model_data d
         WHERE d.module = 'helpdesk_maint_custom'
           AND d.model = 'helpdesk.maint.zone'
           AND d.name = 'zone_' || t.line
           AND t.zone_id IS NULL
        """
    )
    _logger.info("Zona asignada a %s tickets", cr.rowcount)
