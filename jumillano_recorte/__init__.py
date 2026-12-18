from . import models
from . import wizard


def post_init_hook(env):
    """1.2: migra el booleano prototipado en Studio al campo real «Requiere Factura»."""
    env.cr.execute(
        """
        SELECT 1 FROM information_schema.columns
         WHERE table_name = 'res_partner' AND column_name =
         'x_studio_requiere_comprobante'
        """
    )
    if env.cr.fetchone():
        env.cr.execute(
            """
            UPDATE res_partner SET requiere_comprobante = TRUE
             WHERE x_studio_requiere_comprobante AND NOT COALESCE(requiere_comprobante,
             FALSE)
            """
        )


def uninstall_hook(env):
    """Restaura la regla estándar de res.partner que el módulo reescribió."""
    rule = env.ref("base.res_partner_rule", raise_if_not_found=False)
    if rule:
        rule.domain_force = (
            "['|', '|', ('partner_share', '=', False), "
            "('company_id', 'parent_of', company_ids), ('company_id', '=', False)]"
        )
