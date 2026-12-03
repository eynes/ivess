# Servicio de talonarios: `get_talonarios`

Devuelve los talonarios (remitos, recibos y órdenes de reparación) que el repartidor usa en un reparto, con el próximo número de cada uno.

## Índice

1. [Qué devuelve y para qué se usa](#qué-devuelve-y-para-qué-se-usa)
2. [URL, método y autenticación](#url-método-y-autenticación)
3. [Parámetros](#parámetros)
4. [Respuesta](#respuesta)
5. [Errores](#errores)

## Qué devuelve y para qué se usa

El servicio busca el reparto por su número (`delivery.route.number`) y devuelve sus talonarios en tres grupos, siempre en este orden: remitos, recibos y órdenes de reparación.

`distribution` es el **número de reparto**: un entero, el campo `number` del reparto.

El servicio **solo lee**: no crea ni modifica nada en Odoo.

## URL, método y autenticación

```
POST https://<host-odoo>/json/2/ivess.talonarios.report/get_talonarios
```

Cuerpo: un objeto JSON con el parámetro `distribution` al nivel raíz. Autenticación, cabeceras y formato de la petición: ver [Cómo se llama un servicio](api-json2.md#cómo-se-llama-un-servicio) y [Autenticación](api-json2.md#autenticación).

## Parámetros

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `distribution` | integer | Sí | Número del reparto. Debe ser un entero: un string (`"1"`), un decimal (`1.0`) o un booleano se rechazan. |

El servicio no acepta otros parámetros: si llega otra clave, responde con un error y no devuelve los talonarios (ver [Errores](#errores)).

## Respuesta

La respuesta es un **objeto JSON** (no una lista).

| Clave | Tipo | Descripción |
|---|---|---|
| `distribution` | integer | El número de reparto que se pidió. |
| `talonarios` | array of object | Un elemento por talonario. Lista vacía (`[]`) si el reparto no tiene talonarios. |

### Talonario

| Clave | Tipo | Campo de Odoo | Descripción |
|---|---|---|---|
| `talonario_id` | integer | `id` | Id del talonario. |
| `type` | string | — | Tipo de talonario: `remito`, `recibo` u `orden_reparacion`. |
| `prefix` | string o `false` | `prefix` o `code` | Prefijo del talonario. `false` si no tiene. |
| `next_number` | integer | `number_next_actual` o `sequence_number_next` | Próximo número que se va a usar. |

Qué es cada talonario según su `type`:

| `type` | Modelo de Odoo | Campo del reparto | `prefix` | `next_number` |
|---|---|---|---|---|
| `remito` | `ir.sequence` | `remittance_sequence_ids` | `prefix` | `number_next_actual` |
| `recibo` | `account.journal` | `collection_journal_ids` | `code` del diario | `sequence_number_next` |
| `orden_reparacion` | `ir.sequence` | `repair_order_sequence_ids` | `prefix` | `number_next_actual` |

`talonario_id` es el id del registro de Odoo de su tipo, y los remitos, los recibos y las órdenes de reparación son registros de modelos distintos. Por eso **dos talonarios de distinto `type` pueden tener el mismo `talonario_id`**: un talonario se identifica por `type` y `talonario_id` juntos.

### Ejemplo

Los ejemplos se ejecutaron en stage el 03/12/2026, en fechas posteriores los datos podrian variar.

Petición:

```json
{
   "distribution": 1
}
```

Respuesta:

```json
{
    "distribution": 1,
    "talonarios": [
        {
            "talonario_id": 1344,
            "type": "remito",
            "prefix": "REM",
            "next_number": 1
        },
        {
            "talonario_id": 394,
            "type": "recibo",
            "prefix": "BJU",
            "next_number": 192076
        },
        {
            "talonario_id": 1345,
            "type": "orden_reparacion",
            "prefix": "OR",
            "next_number": 1
        }
    ]
}
```

## Errores

Si el servicio rechaza la petición, responde con HTTP 200 y `{"error": "<mensaje>"}`, y no devuelve los talonarios. Los mensajes, en el orden en que se validan:

| Mensaje | Cuándo |
|---|---|
| `Parámetros no reconocidos: <lista>. Los parámetros aceptados son: distribution.` | La petición trae otra clave además de `distribution`. `<lista>` son las claves sobrantes, ordenadas alfabéticamente y separadas por coma. |
| `Se requiere el parámetro distribution.` | Falta `distribution` o su valor es `0`, `""`, `false`, `null` o una lista vacía. |
| `El parámetro 'distribution' debe ser un entero. Tipo recibido: <tipo>.` | `distribution` no es un entero. `<tipo>` es el nombre del tipo en el servidor (`str`, `float`, `bool`, `list`, `dict`): ver [Tipos](api-json2.md#tipos). |
| `No existe un reparto con el número '<n>'.` | No hay un reparto con ese número. |

Los errores HTTP de Odoo (autenticación, permisos, URL inexistente) son comunes a todos los servicios: ver [Errores HTTP de Odoo](api-json2.md#errores-http-de-odoo).
