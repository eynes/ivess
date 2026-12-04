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

El servicio **solo lee**: no crea ni modifica nada en Odoo.

## URL, método y autenticación

```
POST https://<host-odoo>/json/2/ivess.no.purchase.reason.report/get_no_purchase_reasons
```

Cuerpo: un objeto JSON vacío. Autenticación, cabeceras y formato de la petición: ver [Cómo se llama un servicio](api-json2.md#cómo-se-llama-un-servicio) y [Autenticación](api-json2.md#autenticación).

## Parámetros

El servicio **no acepta parámetros**. La petición debe enviarse con el cuerpo vacío. Si llega cualquier parámetro, responde con un error y no devuelve la lista (ver [Errores](#errores)).

## Respuesta

La respuesta es una **lista JSON** (un arreglo). Cada elemento es un motivo. Si no hay motivos cargados, la respuesta es una lista vacía (`[]`).

| Clave | Tipo | Campo de Odoo | Descripción |
|---|---|---|---|
| `no_purchase_reason_id` | integer | `id` | Id del motivo. |
| `reason` | string | `reason` | Texto del motivo, de hasta 50 caracteres. Es lo que se le muestra al repartidor. |
| `code` | string | `code` | Código del motivo. Es único: no hay dos motivos con el mismo código. |
| `order` | integer | `order` | Posición del motivo. Es única y define el orden de la lista. |
| `is_rake` | boolean | `is_rake` | `true` si es un motivo de rastrillo. |

### Ejemplo

Los ejemplos se ejecutaron en stage el 03/12/2026, en fechas posteriores los datos podrian variar.

El body de la petición va vacio.

Respuesta:

```json
[
    {
        "no_purchase_reason_id": 2,
        "reason": "TIENE STOCK",
        "code": "1",
        "order": 1,
        "is_rake": false
    },
    {
        "no_purchase_reason_id": 3,
        "reason": "AUSENTE",
        "code": "2",
        "order": 2,
        "is_rake": false
    },
    {
        "no_purchase_reason_id": 4,
        "reason": "CLTE.DE BAJA",
        "code": "3",
        "order": 3,
        "is_rake": false
    },
    {
        "no_purchase_reason_id": 5,
        "reason": "RASTRILLO",
        "code": "4",
        "order": 4,
        "is_rake": true
    }
]
```

## Errores

Si la petición trae algún parámetro, el servicio responde con HTTP 200 y `{"error": "<mensaje>"}`, y no devuelve la lista:

| Mensaje | Cuándo |
|---|---|
| `Este servicio no acepta parámetros. La request debe enviarse vacía.` | La petición trae cualquier clave en el cuerpo, aunque sea una que existe en otros servicios. |

Los errores HTTP de Odoo (autenticación, permisos, URL inexistente) son comunes a todos los servicios: ver [Errores HTTP de Odoo](api-json2.md#errores-http-de-odoo).
