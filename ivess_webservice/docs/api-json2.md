# API JSON-2 de Odoo: convenciones generales

Los servicios de `ivess_webservice` se exponen a través de la API JSON-2 de Odoo. Este documento reúne lo que es común a todos: cómo se llama un servicio, cómo se autentica, qué tipos se usan, qué forma tienen las respuestas y qué errores devuelve Odoo. Los documentos de cada servicio describen solo lo propio de ese servicio.

## Índice

1. [Servicios documentados](#servicios-documentados)
2. [Cómo se llama un servicio](#cómo-se-llama-un-servicio)
3. [Autenticación](#autenticación)
4. [Tipos](#tipos)
5. [Forma de la respuesta](#forma-de-la-respuesta)
6. [Errores HTTP de Odoo](#errores-http-de-odoo)

## Servicios documentados

| Servicio | Documento |
|---|---|
| `send_operation`: registra una visita | [envio-movimientos-so.md](envio-movimientos-so.md) |
| `update_operation`: modifica una visita ya registrada | [envio-movimientos-uo.md](envio-movimientos-uo.md) |
| `get_no_purchase_reasons`: motivos de no compra | [motivos-no-compra.md](motivos-no-compra.md) |
| `get_replacement_reasons`: motivos de recambio | [motivos-recambio.md](motivos-recambio.md) |
| `get_products`: productos | [productos.md](productos.md) |
| `get_registration_channels`: canales de alta | [canales-alta.md](canales-alta.md) |
| `get_fiscal_positions`: regímenes | [regimenes.md](regimenes.md) |
| `get_localities`: localidades | [localidades.md](localidades.md) |
| `get_talonarios`: talonarios de un reparto | [talonarios.md](talonarios.md) |
| `get_stock`: stock del camión de una distribución | [stock.md](stock.md) |
| `get_fc_stock_in_truck`: equipos frío/calor en el camión | [stock-fc-camion.md](stock-fc-camion.md) |
| `get_container_loans`: envases en comodato y prestados | [envases-comodato.md](envases-comodato.md) |

## Cómo se llama un servicio

Todos los servicios se llaman igual:

```
POST https://<host-odoo>/json/2/<modelo>/<método>
```

- `<host-odoo>` es el host del Odoo al que se apunta (stage o producción).
- `<modelo>` y `<método>` identifican el servicio. Cada documento indica los suyos.
- El método HTTP es siempre `POST`. Cualquier otro método responde con un error 404.
- El cuerpo es un objeto JSON con los parámetros del servicio **al nivel raíz**, sin envolverlos en otro objeto. Un servicio sin parámetros recibe el cuerpo vacío.

## Autenticación

**Cabeceras.** Estas son las que hay que completar para probar cualquiera de los servicios:

| Cabecera | Valor | Descripción |
|---|---|---|
| `Host` | `<host-odoo>` | El nombre del servidor al que te conectás. |
| `Authorization` | `Bearer <API key>` | La API key del usuario del servicio. |
| `Content-Type` | `application/json` | El formato del cuerpo de la petición. |
| `X-Odoo-Database` | nombre de la base | La base de datos a la que se apunta. Hace falta solo si el servidor tiene más de una base. |

**Usuario:** los servicios se consumen con el usuario "Servicios Web Ivess Usuario" (login `ivess_wb_user`, grupo `Ivess Webservice User`) y su API key.

## Tipos

Las tablas de parámetros y de respuesta usan los tipos de JSON. Los tipos se validan de forma estricta.

| Tipo | Qué se acepta | Ejemplo |
|---|---|---|
| `string` | Texto entre comillas. | `"0930"` |
| `integer` | Número entero, **sin decimales**. | `12` |
| `number` | Número entero o decimal. | `12`, `12.5` |
| `boolean` | `true` o `false`. | `false` |
| `array of string` | Lista de strings. | `["A1", "A2"]` |
| `array of object` | Lista de objetos, uno por ítem. | `[{...}, {...}]` |

**Nombres de tipo en los mensajes de error.** Cuando un servicio rechaza un parámetro por su tipo, el mensaje muestra el nombre del servidor y no el de JSON:

| En el mensaje | Tipo JSON |
|---|---|
| `str` | `string` |
| `int` | `integer` |
| `int/float` | `number` |
| `bool` | `boolean` |
| `list` | `array` |
| `dict` | `object` |

## Forma de la respuesta

La respuesta es siempre JSON. Su forma depende del servicio:

- Un **objeto**, en los servicios que registran o modifican algo (`send_operation`, `update_operation`) y en algunos servicios de consulta.
- Una **lista**, en la mayoría de los servicios de consulta (`get_*`). Si no hay datos, la lista es vacía (`[]`).

Cada documento de servicio indica cuál de las dos formas devuelve.

Cuando el propio servicio rechaza una petición, responde con **HTTP 200** y este cuerpo:

```json
{"error": "<mensaje>"}
```

Es un rechazo de las validaciones del servicio: **no se guardó ni se modificó nada**. Los mensajes de cada servicio están en su documento.

## Errores HTTP de Odoo

Si ocurre un fallo que el servicio no controla, o la petición no llega a ejecutar el servicio, Odoo responde con un código HTTP 4xx o 5xx. En esos casos **la transacción completa se deshace**: no se guardó ni se modificó nada.

| Código | Cuándo |
|---|---|
| `400` | El cuerpo no es un JSON válido. |
| `401` | Falta la cabecera `Authorization: Bearer <API key>`, o la API key es inválida. |
| `403` | El usuario no tiene permisos sobre el modelo o los registros que el servicio necesita, o la API key pertenece a otro usuario que el de la sesión. |
| `404` | La URL no existe: el modelo no existe, el método no existe o no es público, el método HTTP no es `POST`, o se busca un registro que ya no existe. |
| `422` | Una regla de negocio de Odoo rechazó la operación y el servicio no la controla, o los parámetros no coinciden con los que el método admite. |
| `500` | Cualquier otro error no controlado. |

El cuerpo del error trae un objeto JSON con las claves `name` (tipo de excepción), `message` (descripción), `arguments`, `context` y `debug` (traza del error en el servidor).

Cuando una llamada termina con un error HTTP, o no se recibe ninguna respuesta (por ejemplo, por un corte de red), la reacción adecuada depende del servicio: se indica en el documento de cada uno.
