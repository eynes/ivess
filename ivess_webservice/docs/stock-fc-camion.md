# Servicio de stock de equipos frío/calor en el camión: `get_fc_stock_in_truck`

Devuelve los equipos frío/calor que hay en el camión de un reparto, con su número de serie.

## Índice

1. [Qué devuelve y para qué se usa](#qué-devuelve-y-para-qué-se-usa)
2. [URL, método y autenticación](#url-método-y-autenticación)
3. [Parámetros](#parámetros)
4. [Respuesta](#respuesta)
5. [Errores](#errores)

## Qué devuelve y para qué se usa

El servicio busca el reparto por su número (`delivery.route.number`), toma su ubicación de stock y devuelve los equipos frío/calor que tienen stock en esa ubicación: los productos marcados como "Es Frio/Calor" (`is_frio_calor`) con cantidad mayor a cero. Devuelve un elemento por cada combinación distinta de código de producto y número de serie.

`distribution` es el **número de reparto**: un entero, el campo `number` del reparto. No es el nombre de la distribución que usan otros servicios.

Solo cuenta lo que está en esa ubicación, no en sus sububicaciones.

El servicio **solo lee**: no crea ni modifica nada en Odoo.

## URL, método y autenticación

```
POST https://<host-odoo>/json/2/ivess.fc.stock.in.truck.report/get_fc_stock_in_truck
```

Cuerpo: un objeto JSON con el parámetro `distribution` al nivel raíz. Autenticación, cabeceras y formato de la petición: ver [Cómo se llama un servicio](api-json2.md#cómo-se-llama-un-servicio) y [Autenticación](api-json2.md#autenticación).

## Parámetros

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `distribution` | integer | Sí | Número del reparto. Debe ser un entero: un string (`"1"`), un decimal (`1.0`) o un booleano se rechazan. |

El servicio no acepta otros parámetros: si llega otra clave, responde con un error y no devuelve los equipos (ver [Errores](#errores)).

## Respuesta

La respuesta es una **lista JSON** (un arreglo). Cada elemento es un equipo, identificado por su código y su número de serie. Si en la ubicación no hay equipos frío/calor con stock, la respuesta es una lista vacía (`[]`).

El servicio no devuelve cantidades: la cantidad de equipos es la cantidad de elementos de la lista. Los elementos salen en el orden de su primer registro de stock en la ubicación.

| Clave | Tipo | Campo de Odoo | Descripción |
|---|---|---|---|
| `default_code` | string o `false` | `default_code` (de la plantilla) | Código del producto. `false` si no tiene. |
| `other_attributes` | object | — | Atributos del equipo. Por ahora trae solo `lot_number`. |

### `other_attributes`

| Clave | Tipo | Campo de Odoo | Descripción |
|---|---|---|---|
| `lot_number` | string o `false` | `name` (del lote) | Número de serie del equipo. `false` si el stock no tiene lote. |

### Ejemplo

Los ejemplos se ejecutaron en stage el 03/12/2026, en fechas posteriores los datos podrian variar.

Body de la petición:

```json
{
    "distribution": 1
}
```

Respuesta:

```json
[
    {
        "default_code": "EQFC-TEST",
        "other_attributes": {
            "lot_number": "SN-C-TEST"
        }
    },
    {
        "default_code": "EQFC-TEST",
        "other_attributes": {
            "lot_number": "PRUEBA-EYNES-01"
        }
    }
]
```

## Errores

Si el servicio rechaza la petición, responde con HTTP 200 y `{"error": "<mensaje>"}`, y no devuelve los equipos. Los mensajes, en el orden en que se validan:

| Mensaje | Cuándo |
|---|---|
| `Parámetros no reconocidos: <lista>. El único parámetro aceptado es: distribution.` | La petición trae otra clave además de `distribution`. `<lista>` son las claves sobrantes, ordenadas alfabéticamente y separadas por coma. |
| `Se requiere el parámetro distribution.` | Falta `distribution` o su valor es `0`, `""`, `false`, `null` o una lista vacía. |
| `El parámetro 'distribution' debe ser un entero. Tipo recibido: <tipo>.` | `distribution` no es un entero. `<tipo>` es el nombre del tipo en el servidor (`str`, `float`, `bool`, `list`, `dict`): ver [Tipos](api-json2.md#tipos). |
| `No existe un reparto con el código '<distribution>'.` | No hay un reparto con ese número. |
| `El reparto '<distribution>' no tiene una ubicación de stock asignada.` | El reparto existe pero no tiene ubicación de stock cargada. |

Los errores HTTP de Odoo (autenticación, permisos, URL inexistente) son comunes a todos los servicios: ver [Errores HTTP de Odoo](api-json2.md#errores-http-de-odoo).
