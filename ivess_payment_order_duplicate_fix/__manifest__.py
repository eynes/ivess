{
    "name": "Ivess Payment Order Duplicate Fix",
    "version": "19.0.0.0.1",
    "summary": "Evita números de asiento duplicados al duplicar órdenes de pago",
    "description": """
        Al duplicar una orden de pago validada, la copia heredaba la marca
        "ya validada" (posted_before). Por eso no consumía la secuencia del
        diario y la validación siguiente fallaba con un número de asiento
        duplicado. Con este módulo la marca no se copia.
    """,
    "author": "Eynes",
    "category": "Accounting",
    "depends": [
        "l10n_ar_eynes",
    ],
    "data": [],
    "installable": True,
    "auto_install": False,
    "license": "LGPL-3",
}
