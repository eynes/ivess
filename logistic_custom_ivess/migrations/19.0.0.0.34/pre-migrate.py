import logging

_logger = logging.getLogger(__name__)

VALID_ORIGINS = (
    'plantilla',
    'rastrillo',
    'fuera_de_ruta',
    'app_fuera_ruta',
    'app_revisita',
    'externo',
)


def migrate(cr, version):
    """T18328 O.1: delivery.route.line.origin pasa de Char a Selection.

    La columna sigue siendo varchar, pero ahora el ORM solo acepta las claves
    de la lista. Se normaliza lo que se pueda (espacios, mayúsculas, vacío) y
    lo que no coincida con ninguna clave queda en NULL, informado en el log."""
    # Un valor como ' Plantilla ' pasa a 'plantilla'; '' pasa a NULL.
    cr.execute("""
        UPDATE delivery_route_line
           SET origin = NULLIF(lower(btrim(origin)), '')
         WHERE origin IS NOT NULL
           AND origin IS DISTINCT FROM NULLIF(lower(btrim(origin)), '')
    """)
    _logger.info("T18328 O.1: %s líneas con origen normalizado.", cr.rowcount)

    # Lo que sigue sin coincidir con las claves nuevas: informar y vaciar.
    cr.execute("""
        SELECT origin, COUNT(*)
          FROM delivery_route_line
         WHERE origin IS NOT NULL
           AND origin NOT IN %s
         GROUP BY origin
         ORDER BY origin
    """, (VALID_ORIGINS,))
    for origin, count in cr.fetchall():
        _logger.warning(
            "T18328 O.1: origen desconocido %r en %s líneas de delivery_route_line; queda vacío.",
            origin, count,
        )
    cr.execute("""
        UPDATE delivery_route_line
           SET origin = NULL
         WHERE origin IS NOT NULL
           AND origin NOT IN %s
    """, (VALID_ORIGINS,))
