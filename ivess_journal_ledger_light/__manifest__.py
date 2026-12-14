{
    "name": "Ivess Journal Ledger Light",
    "version": "19.0.1.0.0",
    "summary": "Libro Diario (OCA) por tandas: evita que el worker muera por memoria",
    "description": """
        El reporte Journal Ledger de account_financial_report carga en memoria
        todos los asientos y apuntes del rango (todas las columnas de
        account.move) y hace un search de impuestos por cada apunte. Con
        cientos de miles de apuntes, el worker supera limit_memory_hard
        (signal 9). Este módulo procesa por tandas, trae solo las columnas
        necesarias, invalida el caché entre tandas y resuelve los impuestos
        con una única búsqueda. El resultado del reporte es el mismo.

        También reemplaza por SQL _ivess_get_summarized_payment_ids
        (ivess_accounting_summary), que con "Listar asientos resumen" cargaba
        todas las conciliaciones de la compañía en Python.

        Tamaño de tanda: parámetro de sistema
        ivess_journal_ledger_light.chunk_size (default 5000).
    """,
    "author": "Eynes",
    "category": "Accounting",
    "depends": [
        "account_financial_report",
        "l10n_ar_journal_ledger",
        "ivess_accounting_summary",
    ],
    "data": [],
    "installable": True,
    "auto_install": False,
    "license": "LGPL-3",
}
