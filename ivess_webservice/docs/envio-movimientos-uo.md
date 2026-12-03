# Servicio de movimientos: `update_operation`

Modifica una visita ya registrada con `send_operation`: reemplaza el contenido de la orden de venta y de los remitos de envases que siguen en borrador.

## Índice

1. [Qué hace](#qué-hace)
2. [URL y método](#url-y-método)
3. [Parámetros](#parámetros)
4. [Respuesta](#respuesta)
5. [Errores](#errores)
6. [Qué crea o modifica en Odoo cada parámetro](#qué-crea-o-modifica-en-odoo-cada-parámetro)

Este documento solo describe lo propio de `update_operation`. Lo que comparte con `send_operation` (ítems, errores de parámetros) se enlaza al [documento de `send_operation`](envio-movimientos-so.md) en lugar de repetirse. Lo común a todos los servicios (autenticación, tipos, errores HTTP) está en [api-json2.md](api-json2.md).

## Qué hace

Corrige una visita que el repartidor ya envió, mientras su recorrido sigue **en progreso**. La visita se identifica con el `route_line_id` que devolvió `send_operation`.

**Es un reemplazo completo, no un delta.** El servicio deja la visita exactamente como la describe la petición:

- lo que llega **reemplaza** el contenido del documento en borrador (el documento conserva su id);
- lo que **no llega se borra**: si la visita tenía un retiro y la petición no trae `item_retiro`, el remito de retiro se elimina;
- lo que no existía y ahora llega se **crea**.

Por eso la petición debe traer **todos** los ítems que la visita tiene que tener al final, no solo los que cambian.

Qué **no** modifica:

| Dato | Por qué |
|---|---|
| Cabecera de la visita (fecha, horas, coordenadas, usuario, `motivo_no_compra`) | No se reciben. |
| Cliente | Es el de la visita original. |
| Cobranza | Este servicio no la crea ni la modifica. |

Cuándo usarlo y cuándo no:

- Para **corregir** una visita ya registrada (cantidades, series, un retiro que faltaba o sobraba): `update_operation`.
- Para registrar una visita **nueva**: `send_operation`. Un reintento de `send_operation` con otros datos no corrige nada: devuelve lo ya registrado.

Cuándo se rechaza: si la visita ya no se puede modificar. Es el caso de un recorrido que dejó de estar en progreso, una orden de venta con factura o confirmada, o remitos que ya no están en borrador. El detalle está en [Errores](#errores).

Todas las validaciones se hacen **antes de escribir** en la base. Si una falla, el servicio responde con un error y no modifica nada. Una vez que empieza a escribir, un remito que no se puede reemplazar no corta la operación: queda como estaba y se informa como `warning` en la respuesta.

## URL y método

```
POST https://<host-odoo>/json/2/ivess.operation.delivery/update_operation
```

La autenticación, las cabeceras, los tipos y los errores HTTP son comunes a todos los servicios: ver [api-json2.md](api-json2.md).

**Cuerpo:** ejemplo mínimo válido para una visita de no compra, que le borra los documentos en borrador (en una visita de venta falta `item_venta`):

```json
{
  "route_line_id": 2734,
  "nro_reparto": 1
}
```

Los valores de este ejemplo son ilustrativos. La descripción de cada parámetro está en la sección siguiente.

**Forma de la respuesta:** si salió bien, trae `"success": true` y los ids vigentes. Si una validación del servicio falló, trae `{"error": "<mensaje>"}` con HTTP 200 y no se modificó nada. Los detalles están en [Respuesta](#respuesta) y [Errores](#errores).

## Parámetros

Reglas generales:

- Los tipos (`integer`, `string`, `array`, etc.) son los de JSON: ver [Tipos](api-json2.md#tipos).

### Cabecera

| Parámetro | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `route_line_id` | integer | Sí | Id de la visita a modificar: el `route_line_id` que devolvió `send_operation`. |
| `nro_reparto` | integer | Sí | Número del reparto (`aguas_idreparto`). Debe ser el reparto al que pertenece la visita. |

No hay más parámetros de cabecera.

### Ítems

Son los mismos que en `send_operation`, con las mismas reglas de cada campo (tipos, series, tipo de envase, rangos). Acá solo cambia **cuándo aplican**:

| Parámetro | Obligatorio | Descripción |
|---|---|---|
| `item_venta` | Solo si la visita es una **venta** | Ver [Venta](envio-movimientos-so.md#venta-item_venta). En una visita de no compra no aplica. |
| `item_retiro` | No | Ver [Retiro de envases](envio-movimientos-so.md#retiro-de-envases-item_retiro). |
| `item_recambio` | No | Ver [Recambio de envases](envio-movimientos-so.md#recambio-de-envases-item_recambio-y-recambio_motivo). |
| `recambio_motivo` | Sí, si llega `item_recambio` | Mismo documento. Sin `item_recambio` no aplica. |

Los valores de `venta_tipo_envase`, `retiro_tipo_envase` y `recambio_tipo_envase` se describen en [Tipo de envase](envio-movimientos-so.md#tipo-de-envase). El retiro automático por venta en comodato también aplica: ver [Venta en comodato](envio-movimientos-so.md#venta-en-comodato-retiro-automático). Acá se recalcula con la venta que llega.

### Qué visita es de venta

El servicio no recibe `motivo_no_compra`: lo toma de la visita.

- La visita es una **venta** si no tiene motivo de no compra. Entonces `item_venta` es obligatorio.
- La visita es una **no compra** si tiene motivo. Entonces `item_venta` no aplica.

No se puede pasar una visita de venta a no compra ni al revés con este servicio.

### Qué se rechaza y qué se borra

| Si la petición... | Resultado |
|---|---|
| Trae `item_venta` en una visita de no compra | Error: `item_venta` es un parámetro no reconocido. |
| No trae `item_venta` en una visita de venta | Error: falta `item_venta`. |
| Trae `item_retiro` o `item_recambio` **vacío** (`[]`) | Error: se considera faltante. |
| **No trae** `item_retiro` (o lo manda en `null`) | Se **borra** el remito de retiro en borrador de la visita, si lo había. |
| **No trae** `item_recambio` (o lo manda en `null`) | Se **borran** los dos remitos de recambio en borrador y se limpia el motivo de recambio. |
| Trae `recambio_motivo` sin `item_recambio` | Error: `recambio_motivo` no aplica sin `item_recambio`. |
| Trae cabecera de `send_operation` (`usuario_reparto`, `fecha_operacion`, `hora_atencion`, `hora_envio`, `codigo_cliente`, `motivo_no_compra`, `longitud`, `latitud`, `metros`, `fuera_ruta`) | Error: parámetros no reconocidos. |
| Trae cobranza (`cobrado`, `detalle_valores`, `numero_recibo`) | Error: parámetros no reconocidos. |

### Combinaciones válidas

| Visita | `item_venta` | `item_retiro` | `item_recambio` + `recambio_motivo` |
|---|---|---|---|
| Venta | Obligatorio | Opcional | Opcional |
| No compra | No aplica | Opcional | Opcional |

La petición siempre lleva `route_line_id` y `nro_reparto`.

## Respuesta

La respuesta usa el mismo armado que la de `send_operation`, pero **sin la cobranza** y **sin reintento**. Describe cómo quedó la visita después de la modificación.

### Respuesta exitosa

| Clave | Tipo | Cuándo aparece |
|---|---|---|
| `success` | boolean | Siempre, en `true`. |
| `route_line_id` | integer | Siempre. Es el mismo que llegó en la petición. |
| `sale_order_id` | integer | Si la visita es una venta (llegó `item_venta`). Es la orden de venta que quedó. |
| `withdrawal_picking_id` | integer o `false` | Si llegó `item_retiro`. |
| `comodato_withdrawal_picking_id` | integer o `false` | Si la venta que llegó genera retiro automático por comodato. |
| `replacement_out_picking_id` | integer o `false` | Si llegó `item_recambio`: remito de salida (envase entregado). |
| `replacement_in_picking_id` | integer o `false` | Si llegó `item_recambio`: remito de entrada (envase recibido). |
| `warning` | string | Solo si algún remito no se pudo reemplazar o crear. |

No existen en esta respuesta `payment_order_id`, `payment_order_validated` ni `retry`: el servicio no toca la cobranza y no tiene reintento.

**Solo vienen los documentos que quedaron.** Si la respuesta no trae `withdrawal_picking_id`, la visita quedó sin retiro.

### Qué id devuelve cada documento

| Situación del documento antes | Qué pasa | Id en la respuesta |
|---|---|---|
| Existía en borrador | Se le reemplaza el contenido | **El mismo** que tenía |
| No existía | Se crea | Uno nuevo |
| Estaba cancelado | Se ignora y se crea otro | Uno nuevo |
| Existía y el parámetro no llegó | Se borra | No aparece |

### Id en `false`

Igual que en `send_operation` (ver [Id en `false`](envio-movimientos-so.md#id-en-false)): si **no se pudo crear** un remito nuevo, la clave viene en `false` y se informa en `warning`.

Si el remito ya existía y **no se pudo reemplazar**, la clave trae **su id de siempre**: el reemplazo se deshace y el remito queda con el contenido que tenía antes. La respuesta no distingue este caso del éxito salvo por el `warning`.

### Advertencias (`warning`)

Son los mismos mensajes que en `send_operation` para el retiro, el retiro por comodato y el recambio (ver [Advertencias](envio-movimientos-so.md#advertencias-warning)).

Los mensajes dicen "No se pudo **crear**...", aunque se estuviera reemplazando un remito existente.

### Ejemplos

Los ejemplos se ejecutaron en stage el 02/12/2026, en fechas posteriores los datos podrian variar.

#### Ejemplo 1: modificar una venta (nuevas cantidades y sin retiro)

Petición sobre la visita `2731`, una venta que tenía un retiro de envases. Trae `item_venta` con la cantidad y precios nuevos pero **no trae `item_retiro`**: el remito de retiro en borrador se borra.

```json
{
  "route_line_id": 2731,
  "nro_reparto": 1,
  "item_venta": [
    {
      "venta_cod_producto": "2000063N",
      "venta_precio": 3200,
      "venta_cantidad": 3
    }
  ]
}
```

Respuesta: trae la orden de venta, que conserva su id, y no trae `withdrawal_picking_id`. La visita quedó sin retiro.

```json
{
  "success": true,
  "route_line_id": 2731,
  "sale_order_id": 110
}
```

#### Ejemplo 2: agregar un recambio a una no compra

Petición sobre la visita `2735`, una no compra sin recambio. Trae `item_recambio` con su `recambio_motivo`. Como no hay `item_venta`, la visita sigue siendo una no compra.

```json
{
  "route_line_id": 2735,
  "nro_reparto": 1,
  "recambio_motivo": 1,
  "item_recambio": [
    {
      "recambio_cod_producto": "20601502",
      "recambio_cantidad": 2,
      "recambio_tipo_envase": "P"
    }
  ]
}
```

Respuesta: los dos remitos del recambio son nuevos, por eso traen ids nuevos.

```json
{
  "success": true,
  "route_line_id": 2735,
  "replacement_out_picking_id": 4427,
  "replacement_in_picking_id": 4428
}
```

## Errores

Una llamada puede terminar de las mismas tres formas que en `send_operation` (ver [Errores](envio-movimientos-so.md#errores)):

| Tipo | Cómo se ve | Qué pasó con los datos |
|---|---|---|
| **Error del servicio** | HTTP 200 con `{"error": "<mensaje>"}` | **No se modificó nada.** |
| **Advertencia** | HTTP 200 con `"success": true` y `warning` | La modificación se aplicó. Un documento que falló quedó como estaba. Ver [Advertencias](#advertencias-warning). |
| **Error HTTP de Odoo** | HTTP 4xx o 5xx con el cuerpo de error de Odoo | **No se modificó nada**: la transacción completa se deshace. |

### Cómo reaccionar

- **Error del servicio:** hay algo que corregir en la petición o en el estado de la visita. Nada cambió, así que se puede reenviar corregida.
- **Advertencia:** la modificación ya se aplicó, salvo el remito que falló, que conserva su contenido anterior. Hay que avisar a quien corresponda para que lo revise.
- **Error HTTP, o ninguna respuesta:** se puede reenviar **la misma petición**. A diferencia de `send_operation`, acá reenviar es seguro sin necesidad de un reintento: el servicio reemplaza el contenido por lo que llega, así que repetir la misma petición deja la visita igual.

### Orden de validación

El servicio valida en este orden y responde con el **primer error** que encuentra:

1. La **cabecera** (`route_line_id` y `nro_reparto`).
2. El **reparto**: su ubicación y el reparto asociado.
3. La **visita**: que exista, que se pueda modificar y que sus documentos sigan en borrador.
4. Los **parámetros desconocidos**.
5. Los **parámetros del caso** (ítems y `recambio_motivo`).
6. El **motivo de recambio**.
7. Los **ítems contra la base** (productos, series, envases del cliente).

Un parámetro desconocido recién se informa cuando la visita ya pasó los controles del paso 3. Si la visita no se puede modificar, ese es el error que se ve, aunque la petición también traiga parámetros que no corresponden.

### Errores de parámetros

Tienen el mismo formato, categorías y prioridades que en `send_operation`: ver [Errores de parámetros](envio-movimientos-so.md#errores-de-parámetros), incluido el detalle de cada ítem. La equivalencia de nombres de tipo (`int`, `str`, `list`, etc.) está en [Tipos](api-json2.md#tipos).

Los de la cabecera propia son estos:

| Mensaje | Cuándo |
|---|---|
| `Faltan parametros obligatorios: route_line_id` | Falta `route_line_id` o `nro_reparto` (ausente, `null`, `""` o `[]`). Se listan los que falten. |
| `Tipo invalido en parametros: route_line_id (int)` | `route_line_id` o `nro_reparto` no es un entero. |
| `Parametros no reconocidos: <parametros>` | Llega una clave que este servicio no acepta. Ver [Qué se rechaza y qué se borra](#qué-se-rechaza-y-qué-se-borra). |
| `Faltan parametros obligatorios: item_venta` | La visita es una venta y no llega `item_venta`. |
| `Parametros no aplicables: recambio_motivo (sin item_recambio)` | Llega `recambio_motivo` sin `item_recambio`. |

### Errores de negocio

Se devuelven como `{"error": "<mensaje>"}` con HTTP 200. Los valores variables van entre `<...>`.

**Reparto y visita**

| Mensaje | Cuándo |
|---|---|
| `No existe ubicacion asociada al nro de reparto provisto.` | Ninguna ubicación tiene ese `nro_reparto`. |
| `No existe reparto asociado a la ubicacion del nro de reparto provisto.` | La ubicación existe, pero no tiene un reparto asociado. |
| `No existe la visita con id: <route_line_id>` | `route_line_id` no existe. |
| `La visita <route_line_id> es un rastrillo: se modifica la visita original.` | El `route_line_id` es el de una línea de rastrillo. Hay que mandar el de la visita que lo generó. |
| `La visita <route_line_id> no pertenece al reparto <nro_reparto>.` | La visita es de otro reparto. |
| `La visita <route_line_id> no tiene una visita registrada.` | La línea existe en el recorrido pero nunca se registró una visita: para eso está `send_operation`. |
| `El recorrido de la visita <route_line_id> no esta en progreso.` | El recorrido ya se cerró (o todavía no se inició). |

**Documentos que ya no se pueden modificar**

Solo se reemplaza lo que sigue en borrador. Se revisan en este orden:

| Mensaje | Cuándo |
|---|---|
| `El pedido <orden> tiene factura.` | La orden de venta tiene una factura que no está cancelada. |
| `El pedido <orden> ya esta confirmado.` | La orden de venta no está en borrador, enviada ni cancelada. |
| `Los remitos <remitos> ya no estan en borrador.` | Algún remito de la visita (retiro, comodato, recambio o los de la orden de venta) está confirmado, asignado o validado. Se listan los nombres. |

Los documentos **cancelados no bloquean**: se ignoran y se crea uno nuevo.

**Motivo de recambio, productos, series y envases**

Son los mismos que en `send_operation` (ver [Errores de negocio](envio-movimientos-so.md#errores-de-negocio)), porque se validan con el mismo código:

| Mensaje | Cuándo |
|---|---|
| `No existe motivo de recambio con id: <id>` | Hay `item_recambio` y `recambio_motivo` no existe. |
| `La ubicacion del reparto <nro_reparto> no pertenece a ningun almacen.` | Problema de configuración del reparto. |
| `No existen productos con los codigos: <codigos>` | Algún producto de la venta no existe o no se vende desde la app. |
| `No existen productos de <retiro / recambio / retiro o recambio> con los codigos: <codigos>` | Algún producto del retiro o del recambio no existe. |
| `El producto <codigo> tiene mas de un componente retornable en su lista de materiales.` | Un kit mal configurado. |
| `No existen numeros de serie: <serie (codigo)>, ...` | Una serie de la venta o del envase entregado en el recambio no existe. |
| `Series entregadas ya asignadas a un cliente: <serie (cliente)>, ...` | Una serie del envase entregado ya pertenece a un cliente. |

Además, los errores de parámetros que se detectan después de consultar la base (tipo de envase, productos que no son envases, series y disponibilidad de envases del cliente) siguen el formato de [Errores de parámetros](envio-movimientos-so.md#errores-de-parámetros).

### Errores HTTP de Odoo

Son los comunes a todos los servicios: ver [Errores HTTP de Odoo](api-json2.md#errores-http-de-odoo). Si falla el reemplazo de la orden de venta, la llamada termina con uno de ellos: ver [Si un documento falla](#si-un-documento-falla).

## Qué crea o modifica en Odoo cada parámetro

Una llamada **no crea una visita**: trabaja sobre los documentos de una visita que ya existe. Reemplaza el contenido de los que siguen en borrador, crea los que faltaban y borra los que ya no llegan. Nada se confirma ni se valida: todo queda en **borrador**.

| Parámetros | Qué hace con lo que llega |
|---|---|
| `item_venta` | Reemplaza las líneas de la orden de venta (`sale.order`) en borrador. Si no hay una vigente, la crea. |
| `item_retiro` | Reemplaza los movimientos del remito de retiro (`stock.picking`) en borrador. Si no hay, lo crea. |
| Venta en comodato | Se recalcula con la venta que llega y reemplaza o crea su remito. |
| `item_recambio` y `recambio_motivo` | Reemplaza los movimientos de los dos remitos de recambio en borrador y guarda el motivo. Los que faltan, los crea. |

Qué pasa con lo que **no** llega: ver [Qué se rechaza y qué se borra](#qué-se-rechaza-y-qué-se-borra).

### La línea del recorrido

Se escribe la línea de la visita (`delivery.route.line`, la del `route_line_id`) y **solo** sus campos de documentos:

| Campo | Qué guarda |
|---|---|
| `sale_order_id` | La orden de venta vigente (en una venta). |
| `withdrawal_picking_id` | El remito de retiro, o vacío si ya no hay. |
| `comodato_withdrawal_picking_id` | El remito del retiro automático por comodato, o vacío. |
| `replacement_out_picking_id` | El remito de salida del recambio, o vacío. |
| `replacement_in_picking_id` | El remito de entrada del recambio, o vacío. |
| `replacement_reason_id` | El motivo de recambio, o vacío si no llegó `item_recambio`. |

Lo que no se toca: `visit_date_hour`, `delivery_date_hour`, `longitude`, `latitude`, `meters`, `app_user`, `no_purchase_reason_id`, `origin`, `cobranza_id` y `stock_picking_id` (este último se completa [al cerrar el recorrido](envio-movimientos-so.md#al-cerrar-el-recorrido)).

### Venta: `item_venta`

- Si la visita ya tiene una orden de venta **en borrador o enviada**, se conserva la orden (y su id) y se **reemplazan todas sus líneas** (`sale.order.line`) por las que llegan. Las líneas anteriores se eliminan. El cliente, el almacén y el recorrido de la orden no cambian.
- Si no tiene orden, o la que tenía está **cancelada**, se crea una orden nueva, igual que en `send_operation`.
- Cada ítem escribe los mismos campos de la línea que en `send_operation`: ver [Venta](envio-movimientos-so.md#venta-item_venta-1).

### Retiro y retiro automático por comodato

- Si ya existe el remito en **borrador**, se conserva el remito (y su id) y se **reemplazan todos sus movimientos** (`stock.move`) por los que llegan. El tipo de operación, el cliente y las ubicaciones del remito no cambian. Las series se vuelven a asignar.
- Si no existe, o está **cancelado**, se crea uno nuevo.
- Los campos de cada movimiento son los mismos que en `send_operation`: ver [Retiro](envio-movimientos-so.md#retiro-item_retiro) y [Venta en comodato](envio-movimientos-so.md#venta-en-comodato-retiro-automático-1).
- El retiro automático por comodato no se informa: lo calcula el servicio con la venta que llega. Si antes había y ahora la venta ya no lo genera, se borra su remito.

### Recambio: `item_recambio`

Se tratan los dos remitos (salida y entrada) por separado, con la misma regla de reemplazo, creación o borrado. Si uno falla, el otro se procesa igual. Los campos son los de [Recambio](envio-movimientos-so.md#recambio-item_recambio).

### Qué pasa con lo que se borra

Los remitos que se borran son siempre **borradores**: nunca tuvieron movimiento de stock. Se borran después de actualizar la línea, así que ningún campo queda apuntando a un documento que ya no existe.

Un documento **cancelado** no se borra ni se reutiliza: simplemente deja de estar enlazado a la visita, y si hace falta se crea uno nuevo.

### El rastrillo

Si la visita tiene un motivo de rastrillo o está forzada como rastrillo, la línea de rastrillo del mismo cliente en el recorrido copia los documentos de la visita original. Por eso se escriben **los mismos campos de documentos** (los de la tabla de arriba) también en esas líneas, incluidos los documentos nuevos.

### Si un documento falla

- **Remitos:** cada uno se procesa por separado. Si el reemplazo falla, se deshace y el remito queda con el contenido que tenía; la respuesta lo informa en `warning`. Si era un remito nuevo y falla su creación, no se crea y la línea queda sin él.
- **Orden de venta:** no tiene este amparo. Si falla, la llamada termina con error HTTP y se deshace completa.

Hasta el cierre del recorrido la visita se puede seguir modificando. Cuando el recorrido se cierra, las órdenes se confirman y los remitos se validan (ver [Al cerrar el recorrido](envio-movimientos-so.md#al-cerrar-el-recorrido)), y este servicio ya no puede modificarla.
