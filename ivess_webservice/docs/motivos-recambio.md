# Servicio de motivos de recambio: `get_replacement_reasons`

Devuelve la lista de motivos de recambio que el repartidor puede informar cuando cambia un envase al cliente.

## Índice

1. [Qué devuelve y para qué se usa](#qué-devuelve-y-para-qué-se-usa)
2. [URL, método y autenticación](#url-método-y-autenticación)
3. [Parámetros](#parámetros)
4. [Respuesta](#respuesta)
5. [Errores](#errores)

## Qué devuelve y para qué se usa

El servicio lee los motivos de recambio de Odoo (`replacement.reason`) y los devuelve **todos**, sin filtrar, ordenados por su campo `sequence` de menor a mayor.

El servicio **solo lee**: no crea ni modifica nada en Odoo.

## URL, método y autenticación

```
POST https://<host-odoo>/json/2/ivess.replacement.reason.report/get_replacement_reasons
```

Cuerpo: un objeto JSON vacío. Autenticación, cabeceras y formato de la petición: ver [Cómo se llama un servicio](api-json2.md#cómo-se-llama-un-servicio) y [Autenticación](api-json2.md#autenticación).

## Parámetros

El servicio **no acepta parámetros**. La petición debe enviarse con el cuerpo vacío. Si llega cualquier parámetro, responde con un error y no devuelve la lista (ver [Errores](#errores)).

## Respuesta

La respuesta es una **lista JSON** (un arreglo). Cada elemento es un motivo. Si no hay motivos cargados, la respuesta es una lista vacía (`[]`).

| Clave | Tipo | Campo de Odoo | Descripción |
|---|---|---|---|
| `replacement_reason_id` | integer | `id` | Id del motivo. |
| `reason` | string | `reason` | Texto del motivo, de hasta 50 caracteres. Es lo que se le muestra al repartidor. |
| `code` | string | `code` | Código del motivo. Es único: no hay dos motivos con el mismo código. |
| `sequence` | integer | `sequence` | Posición del motivo. Es única y define el orden de la lista. |

### Ejemplo

Los ejemplos se ejecutaron en stage el 03/12/2026, en fechas posteriores los datos podrian variar.

El body de la petición va vacío.

Respuesta:

```json
[
    {
        "replacement_reason_id": 1,
        "reason": "feo olor",
        "code": "1",
        "sequence": 1
    }
]
```

## Errores

Si la petición trae algún parámetro, el servicio responde con HTTP 200 y `{"error": "<mensaje>"}`, y no devuelve la lista:

| Mensaje | Cuándo |
|---|---|
| `Este servicio no acepta parámetros. La request debe enviarse vacía.` | La petición trae cualquier clave en el cuerpo, aunque sea una que existe en otros servicios. |

Los errores HTTP de Odoo (autenticación, permisos, URL inexistente) son comunes a todos los servicios: ver [Errores HTTP de Odoo](api-json2.md#errores-http-de-odoo).
