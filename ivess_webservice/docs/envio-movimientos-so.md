# Servicio de movimientos: `send_operation`

Registra la visita de un reparto a un cliente: una venta o un motivo de no compra, con o sin retiro de envases, recambio de envases y cobranza.

## Índice

1. [Qué hace](#qué-hace)
2. [URL, método y autenticación](#url-método-y-autenticación)
3. [Parámetros](#parámetros)
4. [Respuesta](#respuesta)
5. [Errores](#errores)
6. [Qué crea o modifica en Odoo cada parámetro](#qué-crea-o-modifica-en-odoo-cada-parámetro)

## Qué hace

Cada llamada registra **una visita** del repartidor a un cliente, dentro del recorrido en progreso de su reparto. La visita puede ser:

- una **venta** (`motivo_no_compra` en `0`), con los productos en `item_venta`;
- una **no compra** (`motivo_no_compra` con el id de un motivo).

En ambos casos se puede informar además, de forma opcional, un **retiro** de envases (`item_retiro`), un **recambio** de envases (`item_recambio`) y una **cobranza** (`cobrado`). Estos tres nunca van solos: acompañan a una venta o a una no compra.

Qué queda en Odoo después de la llamada:

| Documento | Estado en que queda |
|---|---|
| Orden de venta | **Borrador**. No se confirma. |
| Remitos de retiro, retiro por comodato y recambio | **Borrador**. No se confirman ni se validan. |
| Cobranza | Se crea. El efectivo se valida; el cheque y la retención quedan en borrador. |
| Línea del recorrido | Se escribe la línea de la visita, o se crea una si no existe. |

La orden de venta y los remitos en borrador **se confirman y validan al cerrar el recorrido**. Hasta entonces se pueden modificar con [`update_operation`](envio-movimientos-uo.md).

Todas las validaciones se hacen **antes de escribir** en la base. Si una validación falla, el servicio responde con un error y no crea nada. Una vez que empieza a escribir, los fallos de retiro, recambio o cobranza no cortan la visita: se informan como `warning` en la respuesta.

Un reintento de una visita ya registrada (mismo cliente, misma `fecha_operacion` y misma `hora_atencion`) no duplica nada: responde con el estado actual de la visita y `retry: true`.

## URL, método y autenticación

```
POST https://<host-odoo>/json/2/ivess.operation.delivery/send_operation
```

`<host-odoo>` es el host del Odoo al que se apunta (stage o producción). El servicio se expone a través de la API JSON-2 de Odoo.

**Cabeceras:**

| Cabecera | Valor | Obligatoria |
|---|---|---|
| `Authorization` | `Bearer <API key>` | Sí |
| `Content-Type` | `application/json` | Sí |
| `X-Odoo-Database` | nombre de la base | Solo si el servidor tiene más de una base |

**Usuario:** el servicio se consume con el usuario "Servicios Web Ivess Usuario" (login `ivess_wb_user`, grupo `Ivess Webservice User`) y su API key.

**Cuerpo:** un objeto JSON con los parámetros al nivel raíz, sin envolverlos en otro objeto. Ejemplo mínimo de una no compra:

```json
{
  "usuario_reparto": "...",
  "fecha_operacion": "2026-12-01",
  "nro_reparto": 1,
  "hora_atencion": "0930",
  "hora_envio": "0931",
  "codigo_cliente": "...",
  "motivo_no_compra": 3,
  "longitud": "...",
  "latitud": "...",
  "metros": 12,
  "fuera_ruta": false
}
```

Los valores de este ejemplo son ilustrativos. La descripción de cada parámetro está en la sección siguiente.

**Forma de la respuesta:** el servicio devuelve un objeto JSON. Si salió bien, trae `"success": true` y los ids de lo creado. Si una validación del servicio falló, trae `{"error": "<mensaje>"}` con HTTP 200. Un fallo que el servicio no controla (por ejemplo, una excepción de Odoo al crear un documento) sale como error HTTP de la API JSON-2, y en ese caso no se guarda nada de la llamada. Los detalles están en [Respuesta](#respuesta) y [Errores](#errores).

## Parámetros

Reglas generales:

- Un parámetro obligatorio que llega ausente, en `null`, como texto vacío (`""`) o como lista vacía (`[]`) se informa como faltante.
- Un parámetro que el servicio no conoce se rechaza: `Parametros no reconocidos`. Vale también para las claves de cada ítem.
- Los tipos se validan de forma estricta, según la tabla de [Tipos](#tipos).
- Las listas `item_retiro`, `item_recambio` y el parámetro `cobrado` en `null` equivalen a no enviarlos.

### Tipos

Las tablas usan los tipos de JSON:

| Tipo | Qué se acepta | Ejemplo |
|---|---|---|
| `string` | Texto entre comillas. | `"0930"` |
| `integer` | Número entero, **sin decimales**. | `12` |
| `number` | Número entero o decimal. | `12`, `12.5` |
| `boolean` | `true` o `false`. | `false` |
| `array of string` | Lista de strings. | `["A1", "A2"]` |
| `array of object` | Lista de objetos, uno por ítem. | `[{...}, {...}]` |

### Cabecera

Todos son obligatorios.

| Parámetro | Tipo | Valores posibles |
|---|---|---|
| `usuario_reparto` | string | Usuario de la app que registra la visita. Se guarda tal cual. |
| `fecha_operacion` | string | Fecha en formato `YYYY-MM-DD`. Con el reparto, identifica el recorrido en progreso. |
| `nro_reparto` | integer | Número de reparto (`aguas_idreparto` de la ubicación del reparto). |
| `hora_atencion` | string | Hora de la visita, formato `HHMM`, hora de Argentina (por ejemplo `0930`). Con el cliente, identifica la visita: es la clave del reintento. |
| `hora_envio` | string | Hora en que la app envía la visita, formato `HHMM`, hora de Argentina. |
| `codigo_cliente` | string | Código del cliente (`customer_code`). |
| `motivo_no_compra` | integer | `0`: la visita es una venta. Cualquier otro valor: id de un motivo de no compra (ver servicio `Motivos de no compra`). |
| `longitud` | string | Longitud donde se registró la visita. |
| `latitud` | string | Latitud donde se registró la visita. |
| `metros` | number | Distancia en metros entre la visita y el cliente. Si la app no pudo calcularla puede enviar `null` o `0`: ambos se guardan como `-1`. El parámetro debe estar presente. |
| `fuera_ruta` | boolean | `true`: el cliente no está en el recorrido y la visita se crea como fuera de ruta. `false`: el cliente está en el recorrido; la visita ocupa su línea libre, o se registra como revisita si ya fue visitado. |

### Venta: `item_venta`

Tipo `array of object`. Obligatoria si `motivo_no_compra` es `0`. Con cualquier otro motivo, `item_venta` no se acepta (se informa como parámetro no reconocido). Cada ítem lleva:

| Parámetro del ítem | Tipo | Obligatorio | Valores posibles |
|---|---|---|---|
| `venta_cod_producto` | string | Sí | Código del producto (`default_code`). Debe ser un producto que se vende desde la app (ver servicio `Productos`). |
| `venta_cantidad` | integer | Sí | Mayor que 0. |
| `venta_precio` | number | Sí | Precio unitario absoluto, mayor o igual que 0. |
| `venta_tipo_envase` | string | Condicional | `V` o `P` (ver [Tipo de envase](#tipo-de-envase)). Obligatorio si el producto es un envase retornable. No se admite en cualquier otro producto. |
| `venta_series` | array of string | Condicional | Números de serie, uno por unidad. Obligatoria si el producto tiene seguimiento por serie, y su largo tiene que ser igual a `venta_cantidad`. Cada serie tiene que existir en Odoo. No se admite en productos sin seguimiento por serie. No puede repetir series. |

### Retiro de envases: `item_retiro`

Tipo `array of object`. Opcional. Si se envía, no puede ser una lista vacía. Acompaña a una venta o a una no compra. Retira envases que el cliente ya tiene.

| Parámetro del ítem | Tipo | Obligatorio | Valores posibles |
|---|---|---|---|
| `retiro_cod_producto` | string | Sí | Código de un producto que sea un envase (retornable o frío/calor). No hace falta que el producto se venda desde la app: se retira lo que el cliente tiene, aunque ya no se venda. Si es un kit, ver [Tipo de envase](#tipo-de-envase). |
| `retiro_cantidad` | integer | Sí | Mayor que 0. No puede superar lo que el cliente tiene en ese producto y estado. |
| `retiro_tipo_envase` | string | Condicional | `V` o `P`. Obligatorio si el envase es retornable común. No se admite en un frío/calor. |
| `retiro_series` | array of string | Condicional | Una por unidad. Obligatoria si el producto tiene seguimiento por serie (equipos frío/calor). Cada serie tiene que ser un envase o equipo del cliente. |

### Recambio de envases: `item_recambio` y `recambio_motivo`

Tipo `array of object`. Opcional. Si se envía, no puede ser una lista vacía y exige `recambio_motivo`. Acompaña a una venta o a una no compra. El cliente entrega un envase y recibe otro del mismo producto.

| Parámetro | Tipo | Obligatorio | Valores posibles |
|---|---|---|---|
| `recambio_motivo` | integer | Sí, si hay `item_recambio` | Id de un motivo de recambio (ver servicio `Motivos de recambio`). Sin `item_recambio`, no se admite. |

| Parámetro del ítem | Tipo | Obligatorio | Valores posibles |
|---|---|---|---|
| `recambio_cod_producto` | string | Sí | Código de un envase que admita recambio. No hace falta que el producto se venda desde la app. Si es un kit, ver [Tipo de envase](#tipo-de-envase). |
| `recambio_cantidad` | integer | Sí | Mayor que 0. |
| `recambio_tipo_envase` | string | Condicional | `V` o `P`. Obligatorio si el envase es retornable común. No se admite en un frío/calor. |
| `recambio_series_entregado` | array of string | Condicional | Series del envase que el repartidor **entrega** al cliente. Una por unidad, obligatoria si el producto tiene seguimiento por serie. Cada serie tiene que existir y no estar asignada a ningún cliente. La cantidad de series debe coincidir con `recambio_cantidad`. |
| `recambio_series_recibido` | array of string | Condicional | Series del envase que el repartidor **recibe** del cliente. Una por unidad, obligatoria si el producto tiene seguimiento por serie. Cada serie tiene que ser un envase del cliente, en el estado informado. La cantidad de series debe coincidir con `recambio_cantidad`. |

Una misma serie no puede aparecer en dos listas de la misma llamada: ni en `recambio_series_entregado` y `recambio_series_recibido`, ni en `retiro_series` y `recambio_series_recibido`, ni en `venta_series` y `recambio_series_entregado`.

### Cobranza

Opcional. Acompaña a una venta o a una no compra.

| Parámetro | Tipo | Obligatorio | Valores posibles |
|---|---|---|---|
| `cobrado` | number | No | Importe cobrado, mayor que 0. Su presencia activa la cobranza. |
| `detalle_valores` | integer | Sí, si hay `cobrado` | `1`: efectivo. `2`: cheque. `3`: retención. Sin `cobrado`, no se admite. |
| `numero_recibo` | string | No | Número de recibo, solo dígitos. Si se envía, el cobro se registra en el talonario de cobranzas del reparto con ese número. Sin `cobrado`, no se admite. |

### Tipo de envase

`venta_tipo_envase`, `retiro_tipo_envase` y `recambio_tipo_envase` indican en qué condición está el envase del cliente:

| Valor | Estado del envase en Odoo |
|---|---|
| `V` | `en_comodato` |
| `P` | `prestado` |

- Es obligatorio para los envases retornables comunes y no se admite en el resto.
- Los envases frío/calor no llevan tipo: quedan siempre en estado `asignado`.
- En un producto compuesto - **kit** (por ejemplo, un botellón), el tipo se evalúa sobre el componente envase retornable del kit. Se envía el código del kit, no el del envase, y el estado se aplica al movimiento del envase. El movimiento del agua queda sin estado.
- Lo del kit vale para la venta, el retiro y el recambio: si en `item_retiro` o `item_recambio` llega el código de un kit, el movimiento y el estado son del envase retornable del kit.

### Venta en comodato: retiro automático

Cuando un ítem de venta cumple las tres condiciones siguientes, el servicio genera además, por su cuenta, el **retiro de los envases vacíos** que el cliente tiene en comodato:

- `venta_tipo_envase` es `V`;
- el producto es un envase retornable común (no frío/calor);
- el producto no tiene seguimiento por serie.

El retiro automático:

- se registra en un remito de retiro **aparte** del que informa la app (`item_retiro`), para distinguirlos, y queda en borrador. Su id vuelve en `comodato_withdrawal_picking_id`;
- retira, por cada producto vendido en comodato, la cantidad menor entre lo que se vendió y los envases en comodato que el cliente tiene, descontando lo que la misma llamada ya retira;
- tiene prioridad lo explícito: `item_retiro` y lo recibido en `item_recambio` se descuentan primero, así el retiro automático nunca pide más de lo que el cliente tiene;
- si el cliente no tiene envases en comodato (por ejemplo, en su primera venta), no se crea nada.

La app no manda nada para esto: se activa solo con la venta en comodato.

### Combinaciones válidas

| Bloque | Cuándo se puede enviar |
|---|---|
| `item_venta` | Solo con `motivo_no_compra = 0`, y entonces es obligatorio. |
| `item_retiro` | Con una venta o con una no compra. Nunca solo. |
| `item_recambio` y `recambio_motivo` | Con una venta o con una no compra. Nunca solos. `recambio_motivo` va siempre junto con `item_recambio`. |
| `cobrado`, `detalle_valores` y `numero_recibo` | Con una venta o con una no compra. Nunca solos. `detalle_valores` exige `cobrado`; `numero_recibo` también. |

Se pueden combinar libremente entre sí: una venta con retiro, recambio y cobranza a la vez, una no compra con cobranza, etc.

El retiro, lo recibido del recambio y el retiro automático por comodato salen del mismo stock de envases del cliente. Por eso la validación **suma** sus cantidades por producto y estado, y el total no puede superar lo que el cliente tiene.

## Respuesta

Si la llamada se procesó, el servicio responde un objeto con `"success": true` y el id de cada documento que se creó. Si una validación falló, responde `{"error": "<mensaje>"}`: ver [Errores](#errores).

### Respuesta exitosa

| Clave | Tipo | Aparece cuando | Qué es |
|---|---|---|---|
| `success` | boolean | Siempre | Siempre `true`. |
| `route_line_id` | integer | Siempre | Id de la línea del recorrido (`delivery.route.line`) donde quedó registrada la visita. |
| `sale_order_id` | integer | Hay venta - `item_venta` | Id de la orden de venta, en borrador. |
| `withdrawal_picking_id` | integer o `false` | Hay retiro - `item_retiro` | Id del remito de retiro, en borrador. |
| `comodato_withdrawal_picking_id` | integer o `false` | La venta en comodato genera [retiro automático](#venta-en-comodato-retiro-automático) | Id del remito de retiro automático por comodato, en borrador. |
| `replacement_out_picking_id` | integer o `false` | Hay recambio - `item_recambio` | Id del remito de salida del recambio (el envase que se entrega al cliente), en borrador. |
| `replacement_in_picking_id` | integer o `false` | Hay recambio - `item_recambio` | Id del remito de entrada del recambio (el envase que se recibe del cliente), en borrador. |
| `payment_order_id` | integer o `false` | Hay cobranza - `cobrado` | Id de la cobranza (`account.payment.order`). |
| `payment_order_validated` | boolean | Hay cobranza - `cobrado` | `true` si la cobranza quedó validada. Ver [Cobranza](#cobranza-validada-o-en-borrador). |
| `warning` | string | Algo no fatal falló | Los problemas que no cortaron la visita, separados por `; `. Ver [Advertencias](#advertencias-warning). |

Una clave que no corresponde a la llamada no viene en la respuesta: sin `item_retiro` no hay `withdrawal_picking_id`.

Todos los documentos creados por el servicio, salvo la cobranza en efectivo, quedan en **borrador**: la orden de venta y los remitos se confirman y validan al cerrar el recorrido.

### Ejemplos

Los ejemplos se ejecutaron en stage el 02/12/2026, en fechas posteriores los datos podrian variar.

#### Ejemplo 1: venta con retiro, recambio y cobranza

Petición: una venta de un envase retornable en comodato (`venta_tipo_envase` en `V`), el retiro del mismo producto, el recambio de un equipo frío/calor (sin tipo de envase, con las series entregada y recibida) y una cobranza en efectivo (`detalle_valores` en `1`). Con `metros` en `0`, la visita se guarda con `-1`.

```json
{
  "usuario_reparto": "fhasenclever",
  "fecha_operacion": "2026-12-28",
  "nro_reparto": 1,
  "hora_atencion": "1037",
  "hora_envio": "1045",
  "codigo_cliente": "INV-00002",
  "motivo_no_compra": 0,
  "longitud": "-33.2",
  "latitud": "-21.6",
  "metros": 0,
  "fuera_ruta": false,
  "item_venta": [
    {
      "venta_cod_producto": "20601597",
      "venta_cantidad": 1,
      "venta_precio": 4200,
      "venta_tipo_envase": "V"
    }
  ],
  "item_retiro": [
    {
      "retiro_cod_producto": "20601597",
      "retiro_cantidad": 1,
      "retiro_tipo_envase": "V"
    }
  ],
  "recambio_motivo": 1,
  "item_recambio": [
    {
      "recambio_cod_producto": "EQFC-TEST",
      "recambio_cantidad": 1,
      "recambio_series_entregado": ["0000002"],
      "recambio_series_recibido": ["PRUEBA-EYNES-01"]
    }
  ],
  "cobrado": 5850,
  "detalle_valores": 1
}
```

Respuesta: trae el id de cada documento creado. Aparece `comodato_withdrawal_picking_id` porque la venta fue en comodato (ver [retiro automático](#venta-en-comodato-retiro-automático)), y `payment_order_validated` en `true` porque la cobranza fue en efectivo.

```json
{
  "success": true,
  "route_line_id": 2729,
  "sale_order_id": 108,
  "withdrawal_picking_id": 4421,
  "comodato_withdrawal_picking_id": 4422,
  "replacement_out_picking_id": 4423,
  "replacement_in_picking_id": 4424,
  "payment_order_id": 9411,
  "payment_order_validated": true
}
```

#### Ejemplo 2: no compra

Petición: una no compra, solo con la cabecera.

```json
{
  "usuario_reparto": "fhasenclever",
  "fecha_operacion": "2027-01-04",
  "nro_reparto": 1,
  "hora_atencion": "1037",
  "hora_envio": "1045",
  "codigo_cliente": "INV-00006",
  "motivo_no_compra": 3,
  "longitud": "-46.11",
  "latitud": "-67.23",
  "metros": 1,
  "fuera_ruta": false
}
```

Respuesta: no hay documentos que informar. Solo `route_line_id`, la línea donde quedó la visita.

```json
{
  "success": true,
  "route_line_id": 2734
}
```

### Lo que la respuesta no trae

- **El remito de la venta.** La orden de venta queda en borrador y no tiene remito: se genera cuando la orden se confirma, al cerrar el recorrido. El remito queda vinculado a la línea del recorrido, no se informa en esta respuesta.
- **Indicadores de confirmación o validación** de órdenes de venta y remitos (por ejemplo, si la orden está confirmada). Nada se confirma ni se valida al enviar; el único indicador es `payment_order_validated`, de la cobranza.

### Id en `false`

Si un remito de retiro, de retiro automático o de recambio no se pudo crear, su clave **sigue en la respuesta con valor `false`**, y el motivo viaja en `warning`. Lo mismo vale para `payment_order_id` si la cobranza no se pudo crear.

La visita se registra igual: la línea del recorrido y todo lo que sí se pudo crear quedan guardados, y solo lo que falló se deshace.

### Cobranza validada o en borrador

`payment_order_validated` depende del tipo de valor cobrado (`detalle_valores`):

| `detalle_valores` | `payment_order_validated` | `warning` |
|---|---|---|
| `1` (efectivo) | `true` | No |
| `1` (efectivo), pero el período contable está cerrado o falla la validación | `false` (la cobranza queda en borrador) | Sí |
| `2` (cheque) | `false` (queda en borrador por diseño, para completar los datos del cheque) | No |
| `3` (retención) | `false` (queda en borrador por diseño, para completar los datos de la retención) | No |

### Advertencias (`warning`)

Son problemas que ocurren **después** de empezar a escribir y que no cortan la visita. El `warning` junta todos los que hayan ocurrido, separados por `; `. El `<detalle>` es el mensaje del error que dio Odoo.

| Mensaje | Qué pasó |
|---|---|
| `No se pudo crear el retiro de envases: <detalle>` | Falló el remito de `item_retiro`. |
| `No se pudo crear el retiro automatico por venta en comodato: <detalle>` | Falló el remito del retiro automático por comodato. |
| `No se pudo crear el picking de recambio (entrega): <detalle>` | Falló el remito de salida del recambio. |
| `No se pudo crear el picking de recambio (retiro): <detalle>` | Falló el remito de entrada del recambio. |
| `No se pudo crear la cobranza: <detalle>` | Falló la creación de la cobranza. |
| `No se pudo validar la cobranza (quedo en borrador): <detalle>` | La cobranza en efectivo se creó pero no se pudo validar. |

Cuando una cobranza en efectivo no se valida por el **período contable** del diario, el `<detalle>` de la última advertencia es uno de estos mensajes, y la cobranza queda en borrador:

| `<detalle>` | Cuándo |
|---|---|
| `El diario '<diario>' no tiene fecha de cierre establecida.` | El diario no tiene configurada su fecha de cierre. |
| `La fecha de la operacion (<dd-mm-aaaa>) es anterior a la fecha de cierre del diario '<diario>' (<dd-mm-aaaa>).` | La `fecha_operacion` cae en un período que el diario ya cerró. |

La orden de venta no genera advertencias propias: si falla su creación, la llamada termina con un error HTTP de Odoo y no se guarda nada (ver [Errores](#errores)).

### Reintento

Si la app repite una llamada de una visita que ya está registrada (mismo cliente, y misma `fecha_operacion` y `hora_atencion` en el recorrido), el servicio **no escribe nada** y responde con el estado actual de la visita:

- `success` en `true` y `retry` en `true`;
- `route_line_id`;
- los ids que la línea tiene hoy (`sale_order_id`, los remitos, `payment_order_id` y `payment_order_validated`), solo los que existen;
- nunca trae `warning`.

Como se arma con lo que hay guardado, la respuesta a un reintento refleja lo que sucedió después: por ejemplo, un `payment_order_validated` puede cambiar si la cobranza se validó entre medio.

**Lo único que se compara es esa clave.** El resto de la petición no se mira: aunque la segunda llamada traiga otro motivo, otros ítems u otras coordenadas, se devuelve lo ya registrado y no se aplica nada de lo nuevo. Para corregir una visita ya registrada se usa [`update_operation`](envio-movimientos-uo.md).

El servicio valida los parámetros y busca el reparto, el cliente, el motivo y el recorrido en progreso **antes** de detectar el reintento. Un reintento con un cuerpo inválido, o con el recorrido ya cerrado, responde con un error y no con `retry`.

#### Ejemplo de reintento

Petición: la misma visita del [ejemplo 1](#ejemplo-1-venta-con-retiro-recambio-y-cobranza) (mismo cliente, misma fecha y misma `hora_atencion`), pero esta vez enviada como una no compra y con otras coordenadas.

```json
{
  "usuario_reparto": "fhasenclever",
  "fecha_operacion": "2026-12-28",
  "nro_reparto": 1,
  "hora_atencion": "1037",
  "hora_envio": "1045",
  "codigo_cliente": "INV-00002",
  "motivo_no_compra": 3,
  "longitud": "-11.07",
  "latitud": "-71.32",
  "metros": 2,
  "fuera_ruta": false
}
```

Respuesta: se devuelve la venta ya registrada, con sus mismos ids y `retry: true`. El motivo de no compra de esta segunda llamada no se aplicó.

```json
{
  "success": true,
  "retry": true,
  "route_line_id": 2729,
  "sale_order_id": 108,
  "withdrawal_picking_id": 4421,
  "comodato_withdrawal_picking_id": 4422,
  "replacement_out_picking_id": 4423,
  "replacement_in_picking_id": 4424,
  "payment_order_id": 9411,
  "payment_order_validated": true
}
```

## Errores

Una llamada puede terminar de tres formas distintas. Conviene que la app las distinga:

| Tipo | Cómo se ve | Qué pasó con los datos |
|---|---|---|
| **Error del servicio** | HTTP 200 con `{"error": "<mensaje>"}` | **No se guardó nada.** Todas las validaciones del servicio ocurren antes de escribir. |
| **Advertencia** | HTTP 200 con `"success": true` y `warning` | La visita **sí se registró**. Solo se deshizo lo que falló. Ver [Advertencias](#advertencias-warning). |
| **Error HTTP de Odoo** | HTTP 4xx o 5xx con el cuerpo de error de Odoo | **No se guardó nada**: la transacción completa se deshace. |

### Cómo reaccionar

- **Error del servicio:** hay algo que corregir en la petición o en la configuración del reparto. Nada quedó registrado, así que se puede reenviar corregida.
- **Advertencia:** la visita ya está registrada. No hay que reenviarla: reenviar devolvería el reintento con `retry: true`, sin rehacer lo que falló. Hay que avisar a quien corresponda para que revise lo que no se pudo crear.
- **Error HTTP, o ninguna respuesta (por ejemplo, un corte de red):** se puede reenviar **la misma petición**. Si la visita se había registrado, el servicio responde con `retry: true` y lo ya creado; si no, la registra. Ver [Reintento](#reintento).

### Errores de parámetros

Son los errores de la forma de la petición. Tienen este formato:

```
<Categoría>: <detalle>, <detalle>
```

Por ejemplo: `Faltan parametros obligatorios: usuario_reparto, hora_envio`.

**Orden de validación.** Se valida en tres pasos y se responde con el primer error que aparezca:

1. La **cabecera** (los 11 parámetros). Si falla, se responde solo con eso.
2. Los **parámetros desconocidos** de la raíz de la petición.
3. Los **parámetros del caso**: `item_venta`, `item_retiro`, `item_recambio`, `recambio_motivo` y la cobranza.

**Prioridad entre categorías.** Dentro de un mismo paso se informa **una sola categoría**, la primera de esta tabla que tenga detalles, con todos sus detalles juntos. Cuando se corrige esa categoría pueden aparecer las siguientes.

| Prioridad | Categoría | Cuándo |
|---|---|---|
| 1 | `Parametros no reconocidos` | Hay una clave que el servicio no conoce, en la raíz o dentro de un ítem. |
| 2 | `Faltan parametros obligatorios` | Un parámetro obligatorio llega ausente, en `null`, `""` o `[]`. |
| 3 | `Tipo invalido en parametros` | Un parámetro llega con un tipo incorrecto. |
| 4 | `Parametros no aplicables` | Llega un parámetro que no corresponde a esa llamada. |
| 5 | `Valor invalido en parametros` | El tipo es correcto, pero el valor no está permitido. |

**Formato del detalle.** Los ítems llevan su posición, que empieza en 0: `item_venta[0].venta_cantidad` es la cantidad del primer ítem de venta. Entre paréntesis va la causa o lo que se esperaba.

`Faltan parametros obligatorios`

| Detalle | Cuándo |
|---|---|
| `usuario_reparto` | Falta un parámetro de la raíz. |
| `item_venta[0].venta_cantidad` | Falta una clave obligatoria de un ítem. |
| `item_venta[0].venta_tipo_envase (20601597 es retornable)` | Falta el tipo de envase de un producto retornable. |
| `item_venta[0].venta_series (X tiene seguimiento por serie)` | Falta la lista de series de un producto con seguimiento por serie. Aplica igual a `retiro_series`, `recambio_series_entregado` y `recambio_series_recibido`. |

`Tipo invalido en parametros`

El tipo esperado se muestra con el nombre del servidor, no con el de JSON:

| En el mensaje | Tipo JSON |
|---|---|
| `str` | `string` |
| `int` | `integer` |
| `int/float` | `number` |
| `bool` | `boolean` |
| `list` | `array` |
| `dict` | `object` |

| Detalle | Cuándo |
|---|---|
| `nro_reparto (int)` | Un parámetro de la raíz o de un ítem tiene un tipo incorrecto. |
| `item_venta[0] (dict)` | Un ítem de la lista no es un objeto. |
| `item_venta[0].venta_tipo_envase (str)` | El tipo de envase no es texto. |
| `item_venta[0].venta_series (list)` | Las series no son una lista. |
| `item_venta[0].venta_series[1] (str)` | Una serie no es texto o está vacía. |

`Parametros no aplicables`

| Detalle | Cuándo |
|---|---|
| `recambio_motivo (sin item_recambio)` | Llega `recambio_motivo` sin `item_recambio`. |
| `detalle_valores (sin cobrado)` | Llega `detalle_valores` sin `cobrado`. |
| `numero_recibo (sin cobrado)` | Llega `numero_recibo` sin `cobrado`. |
| `item_venta[0].venta_tipo_envase (X no admite tipo de envase)` | Se informa el tipo de envase de un producto que no lo admite. Aplica igual a retiro y recambio. |
| `item_venta[0].venta_series (X no tiene seguimiento por serie)` | Se informan series de un producto que no tiene seguimiento por serie. Aplica igual a retiro y recambio. |

`Valor invalido en parametros`

| Detalle | Cuándo |
|---|---|
| `cobrado (> 0)` | El importe no es mayor que 0. |
| `detalle_valores (1/2/3)` | El valor no es 1, 2 ni 3. |
| `numero_recibo (solo digitos)` | El número de recibo tiene caracteres que no son dígitos. |
| `item_venta[0].venta_tipo_envase (V/P)` | El tipo de envase no es `V` ni `P`. Aplica igual a retiro y recambio. |
| `item_venta[0].venta_cantidad (> 0)` | La cantidad no es mayor que 0. Aplica igual a retiro y recambio. |
| `item_venta[0].venta_precio (>= 0)` | El precio es negativo. |
| `item_venta[0].venta_series (una serie por unidad: cantidad entera igual a 2 series)` | La cantidad de series no coincide con la cantidad del ítem. Aplica igual a retiro y recambio. |
| `item_venta[0].venta_series (A1 repetida)` | Una serie está repetida. Aplica igual a retiro y recambio. |
| `item_retiro[0].retiro_cod_producto (X no es un envase)` | El producto de un retiro o recambio no es un envase. |
| `item_recambio[0].recambio_cod_producto (X no admite recambio)` | El producto no admite recambio. |
| `recambio_series_entregado (A1 esta en recambio_series_entregado y en recambio_series_recibido)` | Una misma serie está en dos listas de la petición. |
| `item_retiro[0].retiro_series (A1 no es un envase del cliente)` | Una serie a retirar no pertenece al cliente. Aplica igual a `recambio_series_recibido`. |
| `item_retiro[0].retiro_series (A1 esta en estado prestado y se informo en_comodato)` | La serie está en un estado distinto del informado. |
| `retiro_cantidad (20601597 en estado en_comodato: se sacan 3, el cliente tiene 2)` | Se piden más envases de los que el cliente tiene en ese producto y estado. Las cantidades del retiro, del recambio recibido y del retiro automático por comodato se suman; si hay varios campos, se muestran unidos con `+`. |

Los errores de tipo de envase, productos que no son envases, series y disponibilidad del cliente tienen el mismo formato que los de parámetros, pero se detectan **después de consultar la base**, junto con los errores de la siguiente sección.

### Errores de negocio

Se devuelven como `{"error": "<mensaje>"}` con HTTP 200, después de validar los parámetros y antes de escribir. Los valores variables van entre `<...>`.

**Formato, reparto, cliente y recorrido**

| Mensaje | Cuándo |
|---|---|
| `Formato invalido: fecha_operacion debe ser YYYY-MM-DD y hora_atencion, hora_envio HHMM.` | La fecha o una de las horas no tiene el formato esperado. |
| `No existe ubicacion asociada al nro de reparto provisto.` | Ninguna ubicación tiene ese `nro_reparto`. |
| `No existe reparto asociado a la ubicacion del nro de reparto provisto.` | La ubicación existe, pero no tiene un reparto asociado. |
| `No existe cliente con el codigo: <codigo>` | `codigo_cliente` no existe. |
| `No existe motivo de no compra con id: <id>` | `motivo_no_compra` es distinto de `0` y no existe. |
| `No existe motivo de recambio con id: <id>` | Hay `item_recambio` y `recambio_motivo` no existe. |
| `No existe recorrido en progreso para el reparto <nro_reparto> en la fecha <fecha_operacion>` | No hay un recorrido en progreso de ese reparto para esa fecha. Si ya se cerró, tampoco se puede enviar. |

**Línea del recorrido**

| Mensaje | Cuándo |
|---|---|
| `El cliente <codigo> ya tiene linea en el recorrido; no puede enviarse como fuera de ruta.` | `fuera_ruta` es `true`, pero el cliente ya está en el recorrido. |
| `El cliente <codigo> no pertenece al recorrido del reparto <nro_reparto>.` | `fuera_ruta` es `false`, pero el cliente no está en el recorrido. |
| `El cliente <codigo> ya tiene visita y revisita en el recorrido del reparto <nro_reparto>.` | El cliente ya tiene la visita y su revisita: no admite una tercera. |

**Productos, series y envases**

| Mensaje | Cuándo |
|---|---|
| `La ubicacion del reparto <nro_reparto> no pertenece a ningun almacen.` | Hay venta, retiro o recambio y la ubicación del reparto no tiene almacén. Es un problema de configuración. |
| `No existen productos con los codigos: <codigos>` | Algún producto de la venta no existe o no se vende desde la app. |
| `No existen productos de <retiro / recambio / retiro o recambio> con los codigos: <codigos>` | Algún producto del retiro o del recambio no existe. |
| `El producto <codigo> tiene mas de un componente retornable en su lista de materiales.` | Un kit está mal configurado: tiene más de un envase retornable. |
| `No existen numeros de serie: <serie (codigo)>, ...` | Una serie de la venta o del envase entregado en el recambio no existe en Odoo. |
| `Series entregadas ya asignadas a un cliente: <serie (cliente)>, ...` | Una serie del envase entregado en el recambio ya pertenece a un cliente. |

**Cobranza**

| Mensaje | Cuándo |
|---|---|
| `El reparto <nro_reparto> no tiene talonario de cobranzas configurado para registrar la cobranza.` | Llega `numero_recibo` y el reparto no tiene talonario de cobranzas. |
| `El reparto <nro_reparto> no tiene diario del reparto configurado para registrar la cobranza.` | No llega `numero_recibo` y el reparto no tiene diario. |
| `Ya existe una cobranza con el numero <numero_recibo> en el diario <diario>.` | Ese número de recibo ya se usó en el diario. |
| `El reparto <nro_reparto> no tiene diario de efectivo configurado.` | `detalle_valores` es `1` y el reparto no tiene diario de efectivo. |
| `No existe un diario de cheques de terceros para registrar la cobranza.` | `detalle_valores` es `2` y no hay diario de cheques. |
| `No existe un impuesto de retencion de venta con cuenta para registrar la cobranza.` | `detalle_valores` es `3` y no hay impuesto de retención configurado. |

## Qué crea o modifica en Odoo cada parámetro

Una llamada escribe en la línea del recorrido de la visita y, según lo que se envíe, crea una orden de venta, hasta cuatro remitos y una cobranza. Salvo la cobranza en efectivo, todo queda en **borrador**.

| Parámetros | Qué crea o modifica | Estado en que queda |
|---|---|---|
| Cabecera | Línea del recorrido (`delivery.route.line`): se escribe la línea libre del cliente o se crea una nueva | No aplica |
| `item_venta` | Orden de venta (`sale.order`) con una línea (`sale.order.line`) por ítem | Borrador |
| `item_retiro` | Remito de entrada (`stock.picking`) con sus movimientos (`stock.move`) | Borrador |
| Venta en comodato | Remito de entrada aparte, generado por el servicio | Borrador |
| `item_recambio` | Dos remitos: uno de salida y uno de entrada | Borrador |
| `cobrado` | Cobranza (`account.payment.order`) | Validada si es efectivo; borrador si es cheque o retención |

Cada documento creado queda enlazado a la línea del recorrido, y su id vuelve en la [respuesta](#respuesta).

### Cabecera: la línea del recorrido

**Parámetros que solo buscan registros.** No se guardan: sirven para encontrar sobre qué trabajar.

| Parámetro | Qué busca |
|---|---|
| `nro_reparto` | La ubicación del reparto (`stock.location`, por `aguas_idreparto`) y, desde ella, el reparto (`delivery.route.number`) y su almacén. |
| `fecha_operacion` | Junto con el reparto, el recorrido (`delivery.route`) **en progreso** de ese día. |
| `codigo_cliente` | El cliente (`res.partner`, por `customer_code`). |

**Parámetros que se guardan en la línea del recorrido** (`delivery.route.line`):

| Parámetro | Campo | Notas |
|---|---|---|
| `fecha_operacion` y `hora_atencion` | `visit_date_hour` (Fecha/Hora Visita) | Se convierte de hora de Argentina a UTC. Es la clave del [reintento](#reintento). |
| `fecha_operacion` y `hora_envio` | `delivery_date_hour` (Fecha/Hora Envío) | Misma conversión. |
| `longitud` | `longitude` | Texto, tal cual llega. |
| `latitud` | `latitude` | Texto, tal cual llega. |
| `metros` | `meters` | Se guarda como texto. Con `null` o `0` se guarda `-1`. |
| `usuario_reparto` | `app_user` | Texto, tal cual llega. |
| `motivo_no_compra` | `no_purchase_reason_id` | Con `0` (venta) queda vacío. Ver la nota sobre el rastrillo. |
| `recambio_motivo` | `replacement_reason_id` | Solo si hay `item_recambio`. |
| `fuera_ruta` | `origin` | Solo cuando el servicio **crea** la línea: `true` guarda `app_fuera_ruta` y `false` guarda `app_revisita`. Si usa una línea que ya existía, su origen no cambia. |

**Qué línea se escribe.** El servicio busca las líneas del cliente en el recorrido, sin contar los rastrillos:

- Si el cliente tiene una línea que **todavía no tiene ninguna visita registrada**, escribe esa. Es el caso de un cliente que ya estaba en el recorrido.
- Si no, **crea una línea nueva**, al final del recorrido: una visita fuera de ruta si el cliente no tenía líneas, o una revisita si ya tenía una visita registrada.

Los documentos creados se enlazan en la línea: `sale_order_id`, `withdrawal_picking_id`, `comodato_withdrawal_picking_id`, `replacement_out_picking_id`, `replacement_in_picking_id` y `cobranza_id`. El remito de la venta (`stock_picking_id`) no se completa acá: se completa [al cerrar el recorrido](#al-cerrar-el-recorrido).

**Nota sobre el rastrillo.** Si `motivo_no_compra` es un motivo de rastrillo, Odoo puede crear además una línea de rastrillo (`origin` en `rastrillo`), que copia los documentos de la visita. No la crea el servicio sino la propia línea al guardar el motivo. Solo ocurre si el motivo lo permite (según el cliente sea importante o no) y si el cliente tiene menos de dos líneas en el recorrido.

### Venta: `item_venta`

Se crea **una orden de venta** (`sale.order`) por llamada, con una línea por ítem. La orden queda en **borrador**: no se confirma.

Orden de venta:

| Campo | Valor |
|---|---|
| `partner_id` | El cliente. |
| `warehouse_id` | El almacén de la ubicación del reparto. |
| `delivery_route_id` | El recorrido en progreso. |

Cada ítem crea una línea (`sale.order.line`):

| Parámetro | Campo | Notas |
|---|---|---|
| `venta_cod_producto` | `product_id` | El producto vendido. Si es un kit, la línea es la del kit. |
| `venta_cantidad` | `product_uom_qty` | La cantidad de producto vendida. |
| `venta_precio` | `price_unit` | Precio absoluto. Guardamos tal cual el precio recibido por request. |
| `venta_tipo_envase` | `container_state` | `V` guarda `en_comodato` y `P` guarda `prestado`. En un kit, el estado lo decide el envase retornable del kit. Queda vacío si el producto no lleva estado. |
| `venta_series` | `serial_lot_ids` | Los números de serie (`stock.lot`) del ítem. |

### Retiro: `item_retiro`

Se crea **un remito de entrada** (`stock.picking`) que lleva los envases del cliente al camión, en **borrador**. No se confirma ni se valida.

| Campo del remito | Valor |
|---|---|
| `picking_type_id` | El tipo de operación de entrada del almacén del reparto. |
| `partner_id` | El cliente. |
| `location_id` | La ubicación del cliente. |
| `location_dest_id` | La ubicación del reparto (el camión). |

Cada producto y estado de envase genera un movimiento (`stock.move`):

| Parámetro | Campo del movimiento | Notas |
|---|---|---|
| `retiro_cod_producto` | `product_id` | Si es un kit, el movimiento es el del envase retornable. |
| `retiro_cantidad` | `product_uom_qty` | Los ítems del mismo producto y estado se **suman** en un solo movimiento. |
| `retiro_tipo_envase` | `container_state` | `en_comodato` o `prestado`. Un mismo producto con distinto estado genera movimientos separados. |
| `retiro_series` | `lot_ids` | Los números de serie retirados. |

### Venta en comodato: retiro automático

El [retiro automático](#venta-en-comodato-retiro-automático) crea otro remito de entrada, con la misma forma que el del retiro. Se guarda en `comodato_withdrawal_picking_id`, con `container_state` en `en_comodato` y la cantidad que calcula el servicio.

### Recambio: `item_recambio`

Se crean **dos remitos** (`stock.picking`), cada uno en **borrador**. Si uno falla, el otro se crea igual.

| Remito | Campo de la línea | Va de... a... | Tipo de operación |
|---|---|---|---|
| Salida: el envase que se entrega | `replacement_out_picking_id` | Camión → cliente | Salida del almacén |
| Entrada: el envase que se recibe | `replacement_in_picking_id` | Cliente → camión | Entrada del almacén |

| Parámetro | Campo del movimiento | Notas |
|---|---|---|
| `recambio_cod_producto` | `product_id` | |
| `recambio_cantidad` | `product_uom_qty` | Se suman los ítems del mismo producto y estado. |
| `recambio_tipo_envase` | `container_state` | Igual que en el retiro. |
| `recambio_series_entregado` | `requested_lot_ids` (remito de salida) | No va en `lot_ids`: con `lot_ids` el movimiento reservaría el stock y dejaría de estar en borrador. Las series quedan **solicitadas**; se reservan al cerrar el recorrido. |
| `recambio_series_recibido` | `lot_ids` (remito de entrada) | Las series que se reciben del cliente. |

### Cobranza

Se crea **una cobranza** (`account.payment.order`, tipo recibo), sin facturas imputadas: queda como pago a cuenta.

| Campo | Valor |
|---|---|
| `partner_id` | El cliente. |
| `journal_id` | Con `numero_recibo`, el talonario de cobranzas del reparto. Sin él, el diario del reparto. |
| `date` | `fecha_operacion`. |
| `disable_retentions` | `true`: se evita el cálculo automático de retenciones. |
| `number` | Solo con `numero_recibo`: el número tal cual llega. Además se avanza la secuencia del diario para que el próximo número automático no lo repita. |

Según `detalle_valores`, la cobranza lleva una única línea, con el importe de `cobrado`:

| `detalle_valores` | Línea de la cobranza | Estado en que queda |
|---|---|---|
| `1` (efectivo) | `payment_mode_line_ids`: el diario de efectivo del reparto, el importe y la fecha. | **Validada** (genera el asiento contable). Si el período contable está cerrado o falla la validación, queda en borrador con una nota. |
| `2` (cheque) | `third_party_check_receipt_ids`: un cheque de terceros con número `00000000`, formato físico, el importe y la fecha de recepción. | **Borrador**, con una nota en el chatter: los datos del cheque quedan pendientes de completar. |
| `3` (retención) | `retention_ids`: el impuesto de retención de venta, su cuenta, el importe, la fecha, y número de certificado `PENDIENTE`. | **Borrador**, con una nota en el chatter: los datos de la retención quedan pendientes de completar. |

### Al cerrar el recorrido

Nada de la orden de venta ni de los remitos se confirma ni se valida al enviar. Eso ocurre cuando se cierra el recorrido (`action_set_closed`), en este orden:

1. **Órdenes de venta:** se confirman, su remito de salida se pasa al camión y se valida. El remito queda vinculado a la línea (`stock_picking_id`).
2. **Entregas del recambio** (remitos de salida): se reservan y se validan, después de las ventas.
3. **Retiros, retiros por comodato y recibidos del recambio** (remitos de entrada): se validan en orden de visita.

Al validar los remitos se actualizan los envases del cliente (`water.container`). Un fallo, por ejemplo falta de stock, deja ese documento como estaba y queda registrado en el chatter del recorrido, con el documento y el error. No frena a los demás documentos ni el cierre.

Hasta el cierre, la visita se puede modificar con [`update_operation`](envio-movimientos-uo.md).
