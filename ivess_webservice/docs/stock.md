# Servicio de stock: `get_stock`

Devuelve el stock de productos que hay en el camión de una distribución.

## Índice

1. [Qué devuelve y para qué se usa](#qué-devuelve-y-para-qué-se-usa)
2. [URL, método y autenticación](#url-método-y-autenticación)
3. [Parámetros](#parámetros)
4. [Respuesta](#respuesta)
5. [Errores](#errores)

## Qué devuelve y para qué se usa

El servicio busca la plantilla de recorrido por su nombre (`template.delivery.route`), toma la ubicación de stock de su reparto y devuelve, por producto, la cantidad que hay en esa ubicación (`stock.quant`). Si hay varios registros de stock del mismo producto en la ubicación, suma las cantidades.

`distribution` es el **nombre de la distribución**: un string formado por el número de reparto seguido de una letra que indica el día de visita (`A` lunes, `B` martes, `C` miércoles, `D` jueves, `E` viernes, `F` sábado, `G` domingo). Por ejemplo, `1A`. No es el número entero que usan otros servicios.

Solo cuenta lo que está en esa ubicación, no en sus sububicaciones. El servicio no filtra por tipo de producto: devuelve todo producto que tenga stock registrado ahí.

El servicio **solo lee**: no crea ni modifica nada en Odoo.

## URL, método y autenticación

```
POST https://<host-odoo>/json/2/ivess.stock.report/get_stock
```

Cuerpo: un objeto JSON con el parámetro `distribution` al nivel raíz. Autenticación, cabeceras y formato de la petición: ver [Cómo se llama un servicio](api-json2.md#cómo-se-llama-un-servicio) y [Autenticación](api-json2.md#autenticación).

## Parámetros

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `distribution` | string | Sí | Nombre de la distribución, por ejemplo `1A`. Debe ser un string: un número se rechaza. |

El servicio no acepta otros parámetros: si llega otra clave, responde con un error y no devuelve el stock (ver [Errores](#errores)).

## Respuesta

La respuesta es una **lista JSON** (un arreglo). Cada elemento es un producto con stock en la ubicación del reparto. Si el reparto no tiene ubicación o la ubicación no tiene stock, la respuesta es una lista vacía (`[]`).

Los productos salen en el orden de su primer registro de stock en la ubicación.

| Clave | Tipo | Campo de Odoo | Descripción |
|---|---|---|---|
| `product_id` | integer | `product_id` | Id del producto (la variante, `product.product`). |
| `default_code` | string o `false` | `default_code` | Código del producto. `false` si no tiene. |
| `quantity` | number | `quantity` | Cantidad que hay en la ubicación: la suma de todos sus registros de stock. Puede ser cero o negativa. |

### Ejemplo

Los ejemplos se ejecutaron en stage el 03/12/2026, en fechas posteriores los datos podrian variar.

Body de la petición:

```json
{
    "distribution": "1A"
}
```

Respuesta:

```json
[
    {
        "product_id": 13798,
        "default_code": "20601469",
        "quantity": 9.0
    },
    {
        "product_id": 9616,
        "default_code": "EQFC-TEST",
        "quantity": -6.0
    },
    {
        "product_id": 8346,
        "default_code": "2000063N",
        "quantity": 13.0
    },
...etc
]
```

## Errores

Si el servicio rechaza la petición, responde con HTTP 200 y `{"error": "<mensaje>"}`, y no devuelve el stock. Los mensajes, en el orden en que se validan:

| Mensaje | Cuándo |
|---|---|
| `Parámetros no reconocidos: <lista>. Los parámetros aceptados son: distribution.` | La petición trae otra clave además de `distribution`. `<lista>` son las claves sobrantes, ordenadas alfabéticamente y separadas por coma. |
| `Se requiere el parámetro distribution.` | Falta `distribution` o su valor es `0`, `""`, `false`, `null` o una lista vacía. |
| `El parámetro 'distribution' debe ser una cadena de texto. Tipo recibido: <tipo>.` | `distribution` no es un string. `<tipo>` es el nombre del tipo en el servidor (`int`, `float`, `bool`, `list`, `dict`): ver [Tipos](api-json2.md#tipos). |
| `No existe ninguna distribución con el código '<distribution>'.` | No hay una plantilla de recorrido con ese nombre. |

Los errores HTTP de Odoo (autenticación, permisos, URL inexistente) son comunes a todos los servicios: ver [Errores HTTP de Odoo](api-json2.md#errores-http-de-odoo).
