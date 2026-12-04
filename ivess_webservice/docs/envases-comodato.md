# Servicio de envases en comodato y prestados: `get_container_loans`

Devuelve los envases que un cliente, o los clientes de una distribución, tienen en comodato o prestados.

## Índice

1. [Qué devuelve y para qué se usa](#qué-devuelve-y-para-qué-se-usa)
2. [URL, método y autenticación](#url-método-y-autenticación)
3. [Parámetros](#parámetros)
4. [Respuesta](#respuesta)
5. [Errores](#errores)

## Qué devuelve y para qué se usa

El servicio lee los envases de los clientes (`water.container`) que están **prestados** o **en comodato** y cuyo producto es retornable. Los agrupa por cliente. Los envases en estado `asignado` no se devuelven.

Se consulta por **un** cliente o por **una** distribución, nunca por los dos a la vez:

- `customer_code`: el código del cliente. Devuelve los envases de ese cliente.
- `distribution`: el nombre de la distribución, un string formado por el número de reparto seguido de una letra que indica el día de visita (`A` lunes, `B` martes, `C` miércoles, `D` jueves, `E` viernes, `F` sábado, `G` domingo). Por ejemplo, `1A`. Devuelve los envases de los clientes asignados a esa distribución.

El servicio **solo lee**: no crea ni modifica nada en Odoo.

## URL, método y autenticación

```
POST https://<host-odoo>/json/2/ivess.container.loan.report/get_container_loans
```

Cuerpo: un objeto JSON con **uno** de los dos parámetros al nivel raíz. Autenticación, cabeceras y formato de la petición: ver [Cómo se llama un servicio](api-json2.md#cómo-se-llama-un-servicio) y [Autenticación](api-json2.md#autenticación).

## Parámetros

Hay que enviar **uno solo** de los dos. Un valor vacío (`""`) cuenta como no enviado.

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `customer_code` | string | Condicional | Código del cliente. Obligatorio si no se envía `distribution`. |
| `distribution` | string | Condicional | Nombre de la distribución, por ejemplo `1A`. Obligatorio si no se envía `customer_code`. |

Los dos deben ser strings: un número se rechaza. El servicio no acepta otros parámetros: si llega otra clave, responde con un error y no devuelve los envases (ver [Errores](#errores)).

## Respuesta

La respuesta es una **lista JSON** (un arreglo). Cada elemento es un cliente que tiene envases, y los clientes salen ordenados por `customer_code`. Si el cliente o la distribución no tienen envases prestados ni en comodato, la respuesta es una lista vacía (`[]`): un cliente sin envases no aparece.

| Clave | Tipo | Campo de Odoo | Descripción |
|---|---|---|---|
| `customer_code` | string | `customer_code` | Código del cliente. |
| `containers` | array of object | — | Envases del cliente. Los envases de un mismo cliente no tienen un orden garantizado. |

### Envase

| Clave | Tipo | Campo de Odoo | Descripción |
|---|---|---|---|
| `product_id` | integer | `id` (de `water.container`) | Id del envase del cliente. **No es el id del producto**: es el id del registro del envase. |
| `default_code` | string o `false` | `default_code` (de la plantilla del producto) | Código del producto. `false` si no tiene. |
| `quantity` | number | `quantity` | Cantidad de envases: unidades entregadas menos unidades devueltas. Puede ser `0`. |
| `state` | string | `state` | Estado del envase: `prestado` o `en_comodato`. |
| `return_date` | string o `false` | `return_date` | Fecha (`YYYY-MM-DD`) de entrega del recorrido más antiguo, no cerrado, que incluye al cliente. Puede ser una fecha pasada si ese recorrido sigue abierto. `false` si el cliente no está en ningún recorrido no cerrado. |

### Ejemplo

Los ejemplos se ejecutaron en stage el 03/12/2026, en fechas posteriores los datos podrian variar.

**Por distribución.** Body de la petición:

```json
{
    "distribution": "1A"
}
```

Respuesta:

```json
[
    {
        "customer_code": "247825",
        "containers": [
            {
                "product_id": 60,
                "default_code": "2000003N",
                "quantity": 1.0,
                "state": "en_comodato",
                "return_date": "2027-01-04"
            }
        ]
    },
    {
        "customer_code": "INV-00001",
        "containers": [
            {
                "product_id": 69,
                "default_code": "2000003N",
                "quantity": 1.0,
                "state": "en_comodato",
                "return_date": "2027-01-04"
            },
            {
                "product_id": 18,
                "default_code": "20601502",
                "quantity": 1.0,
                "state": "prestado",
                "return_date": "2027-01-04"
            }
        ]
    },
    {
        "customer_code": "INV-00002",
        "containers": [
            {
                "product_id": 70,
                "default_code": "11104653N",
                "quantity": 0.0,
                "state": "en_comodato",
                "return_date": "2027-01-04"
            }
        ]
    },
    {
        "customer_code": "INV-00004",
        "containers": [
            {
                "product_id": 56,
                "default_code": "11104653N",
                "quantity": 1.0,
                "state": "en_comodato",
                "return_date": false
            }
        ]
    },
    {
        "customer_code": "INV-00005",
        "containers": [
            {
                "product_id": 13,
                "default_code": "20601483",
                "quantity": 0.0,
                "state": "en_comodato",
                "return_date": "2027-01-04"
            }
        ]
    },
    {
        "customer_code": "INV-00017",
        "containers": [
            {
                "product_id": 20,
                "default_code": "20601488",
                "quantity": 1.0,
                "state": "prestado",
                "return_date": "2026-10-28"
            },
            {
                "product_id": 11,
                "default_code": "20601502",
                "quantity": 6.0,
                "state": "prestado",
                "return_date": "2026-10-28"
            }
        ]
    }
]
```

**Por cliente.** Body de la petición:

```json
{
    "customer_code": "INV-00001"
}
```

Respuesta:

```json
[
    {
        "customer_code": "INV-00001",
        "containers": [
            {
                "product_id": 18,
                "default_code": "20601502",
                "quantity": 1.0,
                "state": "prestado",
                "return_date": "2027-01-04"
            },
            {
                "product_id": 69,
                "default_code": "2000003N",
                "quantity": 1.0,
                "state": "en_comodato",
                "return_date": "2027-01-04"
            }
        ]
    }
]
```

## Errores

Si el servicio rechaza la petición, responde con HTTP 200 y `{"error": "<mensaje>"}`, y no devuelve los envases. Los mensajes, en el orden en que se validan:

| Mensaje | Cuándo |
|---|---|
| `Parámetros no reconocidos: <lista>. Los parámetros aceptados son: customer_code, distribution.` | La petición trae otra clave además de `customer_code` y `distribution`. `<lista>` son las claves sobrantes, ordenadas alfabéticamente y separadas por coma. |
| `Se requiere al menos uno de los siguientes parámetros: customer_code, distribution.` | No se envía ninguno de los dos, o los dos vienen vacíos. |
| `Los parámetros customer_code y distribution son mutuamente excluyentes. Envíe solo uno de ellos.` | Se envían los dos con valor. |
| `El parámetro '<parámetro>' debe ser una cadena de texto. Tipo recibido: <tipo>.` | `customer_code` o `distribution` no es un string. `<tipo>` es el nombre del tipo en el servidor (`int`, `float`, `bool`, `list`, `dict`): ver [Tipos](api-json2.md#tipos). |
| `No existe ningún cliente con el código '<customer_code>'.` | Se envió `customer_code` y no hay un cliente con ese código. |
| `No existe ninguna distribución con el código '<distribution>'.` | Se envió `distribution` y no hay una distribución con ese nombre. |

Los errores HTTP de Odoo (autenticación, permisos, URL inexistente) son comunes a todos los servicios: ver [Errores HTTP de Odoo](api-json2.md#errores-http-de-odoo).
