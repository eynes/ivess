# Servicio de motivos de no compra: `get_no_purchase_reasons`

Devuelve la lista de motivos de no compra que el repartidor puede informar cuando una visita termina sin venta.

## Índice

1. [Qué devuelve y para qué se usa](#qué-devuelve-y-para-qué-se-usa)
2. [URL, método y autenticación](#url-método-y-autenticación)
3. [Parámetros](#parámetros)
4. [Respuesta](#respuesta)
5. [Errores](#errores)

## Qué devuelve y para qué se usa

El servicio lee los motivos de no compra de Odoo (`no.purchase.reason`) y los devuelve **todos**, sin filtrar, ordenados por su campo `order` de menor a mayor.

El id de cada motivo (`no_purchase_reason_id`) es el valor que la app manda en el parámetro `motivo_no_compra` de [`send_operation`](envio-movimientos-so.md#cabecera). El valor `0` está reservado: significa que la visita es una venta, y no corresponde a ningún motivo de esta lista.

El servicio **solo lee**: no crea ni modifica nada en Odoo.

**Lo que no informa.** Un motivo puede estar configurado en Odoo para generar un rastrillo automático. Esa configuración (`is_rake` y `rake_only_important`) no viaja en la respuesta: la app no sabe qué motivos generan rastrillo, lo decide Odoo al guardar la visita. Ver [La línea del recorrido](envio-movimientos-so.md#cabecera-la-línea-del-recorrido).

## URL, método y autenticación

```
POST https://<host-odoo>/json/2/ivess.no.purchase.reason.report/get_no_purchase_reasons
```

`<host-odoo>` es el host del Odoo al que se apunta (stage o producción).

Las cabeceras (`Authorization`, `Content-Type`, `X-Odoo-Database`) y el usuario del servicio son los mismos que en `send_operation`: ver [URL, método y autenticación](envio-movimientos-so.md#url-método-y-autenticación).

**Cuerpo:** un objeto JSON vacío.

## Parámetros

El servicio **no acepta parámetros**. La petición debe enviarse con el cuerpo vacío. Si llega cualquier parámetro, responde con un error y no devuelve la lista (ver [Errores](#errores)).

## Respuesta

La respuesta es una **lista JSON** (un arreglo), no un objeto como la de `send_operation`. Cada elemento es un motivo. Si no hay motivos cargados, la respuesta es una lista vacía (`[]`).

| Clave | Tipo | Campo de Odoo | Descripción |
|---|---|---|---|
| `no_purchase_reason_id` | integer | `id` | Id del motivo. Es el valor que se manda como `motivo_no_compra` en `send_operation`. |
| `reason` | string | `reason` | Texto del motivo, de hasta 50 caracteres. Es lo que se le muestra al repartidor. |
| `code` | string | `code` | Código del motivo. Es único: no hay dos motivos con el mismo código. |
| `order` | integer | `order` | Posición del motivo. Es única y define el orden de la lista. |

### Ejemplo

Los ejemplos se ejecutaron en stage el 02/12/2026, en fechas posteriores los datos podrian variar.

El body de la petición va vacio.

Respuesta:

```json
[
    {
        "no_purchase_reason_id": 2,
        "reason": "TIENE STOCK",
        "code": "1",
        "order": 1
    },
    {
        "no_purchase_reason_id": 3,
        "reason": "AUSENTE",
        "code": "2",
        "order": 2
    },
    {
        "no_purchase_reason_id": 4,
        "reason": "CLTE.DE BAJA",
        "code": "3",
        "order": 3
    },
    {
        "no_purchase_reason_id": 5,
        "reason": "RASTRILLO",
        "code": "4",
        "order": 4
    }
]
```

## Errores

| Tipo | Cómo se ve | Cuándo |
|---|---|---|
| **Error del servicio** | HTTP 200 con `{"error": "<mensaje>"}` | Llega algún parámetro. |
| **Error HTTP de Odoo** | HTTP 4xx o 5xx con el cuerpo de error de Odoo | Autenticación inválida, falta de permisos u otra excepción no controlada. Ver [Errores](envio-movimientos-so.md#errores). |

Mensaje del error del servicio:

| Mensaje | Cuándo |
|---|---|
| `Este servicio no acepta parámetros. La request debe enviarse vacía.` | La petición trae cualquier clave en el cuerpo, aunque sea una que existe en otros servicios. |
