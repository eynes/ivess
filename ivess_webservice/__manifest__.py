{
    "name": "Ivess Webservice",
    "version": "19.0.0.0.5",
    "summary": "Integración con el middleware de Ivess vía JSON-2 API",
    "description": """
        Expone los servicios consumidos por el middleware de Ivess
        mediante métodos @api.model llamados a través de la External
        JSON-2 API de Odoo, y centraliza la notificación Odoo → middleware
        en los flujos bidireccionales.
    """,
    "author": "Eynes",
    "category": "Tools",
    "depends": [
        "base",
        "base_address_extended",
        "mrp",
        "l10n_ar_eynes",
        "helpdesk_maint_custom",
        "logistic_custom_ivess",
        "custom_ivess_product",
        "ivess_partner_custom",
        "pricelist_custom",
        "aguas_fc_integration",
        "account_import_clearance",
    ],
    "data": [
        "data/ir_sequence.xml",
        "security/ivess_webservice_security.xml",
        "security/ir.model.access.csv",
        "views/res_partner.xml",
    ],
    "demo": [],
    "installable": True,
    "auto_install": False,
    "license": "LGPL-3",
}
