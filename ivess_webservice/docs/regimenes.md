# Servicio de regímenes: `get_fiscal_positions`

Devuelve la lista de regímenes activos con los que se puede clasificar a un cliente.

## Índice

1. [Qué devuelve y para qué se usa](#qué-devuelve-y-para-qué-se-usa)
2. [URL, método y autenticación](#url-método-y-autenticación)
3. [Parámetros](#parámetros)
4. [Respuesta](#respuesta)
5. [Errores](#errores)

## Qué devuelve y para qué se usa

El servicio lee los regímenes de Odoo (`account.fiscal.position`) que están **activos** y a los que el usuario del servicio tiene acceso. Los devuelve ordenados por su campo `sequence` de menor a mayor y, a igual `sequence`, por id.

El servicio **solo lee**: no crea ni modifica nada en Odoo.

## URL, método y autenticación

```
POST https://<host-odoo>/json/2/ivess.fiscal.position.report/get_fiscal_positions
```

Cuerpo: un objeto JSON vacío. Autenticación, cabeceras y formato de la petición: ver [Cómo se llama un servicio](api-json2.md#cómo-se-llama-un-servicio) y [Autenticación](api-json2.md#autenticación).

## Parámetros

El servicio **no acepta parámetros**. La petición debe enviarse con el cuerpo vacío. Si llega cualquier parámetro, responde con un error y no devuelve la lista (ver [Errores](#errores)).

## Respuesta

La respuesta es una **lista JSON** (un arreglo). Cada elemento es un régimen. Si no hay regímenes activos, la respuesta es una lista vacía (`[]`).

| Clave | Tipo | Campo de Odoo | Descripción |
|---|---|---|---|
| `fiscal_position_id` | integer | `id` | Id del régimen. |
| `name` | string | `name` | Nombre del régimen. |
| `afip_code` | integer | `afip_code` | Código del régimen en AFIP. `0` si no tiene código cargado. |
| `supplier_denomination` | string | `supplier_denomination` | Denominación del régimen. Valores posibles: `a`, `b`, `c`, `e`, `m`, `ana`, `oc` y `not_defined` (sin definir). |

### Ejemplo

Los ejemplos se ejecutaron en stage el 03/12/2026, en fechas posteriores los datos podrian variar.

El body de la petición va vacío.

Respuesta:

```json
[
    {
        "fiscal_position_id": 7,
        "name": "IVA Responsable Inscripto",
        "afip_code": 1,
        "supplier_denomination": "a"
    },
    {
        "fiscal_position_id": 8,
        "name": "IVA Responsable Inscripto (Otros Comprobantes)",
        "afip_code": 1,
        "supplier_denomination": "oc"
    },
    {
        "fiscal_position_id": 11,
        "name": "IVA Sujeto Exento",
        "afip_code": 4,
        "supplier_denomination": "c"
    },
    {
        "fiscal_position_id": 12,
        "name": "IVA Sujeto Exento (Otros Comprobantes)",
        "afip_code": 4,
        "supplier_denomination": "oc"
    },
...etc
]
```

## Errores

Si la petición trae algún parámetro, el servicio responde con HTTP 200 y `{"error": "<mensaje>"}`, y no devuelve la lista:

| Mensaje | Cuándo |
|---|---|
| `Este servicio no acepta parámetros. La request debe enviarse vacía.` | La petición trae cualquier clave en el cuerpo, aunque sea una que existe en otros servicios. |

Los errores HTTP de Odoo (autenticación, permisos, URL inexistente) son comunes a todos los servicios: ver [Errores HTTP de Odoo](api-json2.md#errores-http-de-odoo).
