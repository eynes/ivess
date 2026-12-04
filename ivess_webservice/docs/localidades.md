# Servicio de localidades: `get_localities`

Devuelve la lista de localidades existentes.

## Índice

1. [Qué devuelve y para qué se usa](#qué-devuelve-y-para-qué-se-usa)
2. [URL, método y autenticación](#url-método-y-autenticación)
3. [Parámetros](#parámetros)
4. [Respuesta](#respuesta)
5. [Errores](#errores)

## Qué devuelve y para qué se usa

El servicio lee las localidades de Odoo (`res.city`) y las devuelve **todas**, sin filtrar, ordenadas por su id.

El servicio **solo lee**: no crea ni modifica nada en Odoo.

## URL, método y autenticación

```
POST https://<host-odoo>/json/2/ivess.localities.report/get_localities
```

Cuerpo: un objeto JSON vacío. Autenticación, cabeceras y formato de la petición: ver [Cómo se llama un servicio](api-json2.md#cómo-se-llama-un-servicio) y [Autenticación](api-json2.md#autenticación).

## Parámetros

El servicio **no acepta parámetros**. La petición debe enviarse con el cuerpo vacío. Si llega cualquier parámetro, responde con un error y no devuelve la lista (ver [Errores](#errores)).

## Respuesta

La respuesta es una **lista JSON** (un arreglo). Cada elemento es una localidad. Si no hay localidades cargadas, la respuesta es una lista vacía (`[]`).

| Clave | Tipo | Campo de Odoo | Descripción |
|---|---|---|---|
| `locality_id` | integer | `id` | Id de la localidad. |
| `name` | string | `name` | Nombre de la localidad. |
| `zip_code` | string o `false` | `zipcode` | Código postal de la localidad. `false` si no tiene. |

### Ejemplo

Los ejemplos se ejecutaron en stage el 03/12/2026, en fechas posteriores los datos podrian variar.

El body de la petición va vacío.

Respuesta:

```json
[
    {
        "locality_id": 1,
        "name": "Alem Leandro N. Avda.",
        "zip_code": "1001"
    },
    {
        "locality_id": 2,
        "name": "De Las Catalinas",
        "zip_code": "1001"
    },
    {
        "locality_id": 3,
        "name": "Del Libertador Avda.",
        "zip_code": "1001"
    },
...etc
]
```

## Errores

Si la petición trae algún parámetro, el servicio responde con HTTP 200 y `{"error": "<mensaje>"}`, y no devuelve la lista:

| Mensaje | Cuándo |
|---|---|
| `Este servicio no acepta parámetros. La request debe enviarse vacía.` | La petición trae cualquier clave en el cuerpo, aunque sea una que existe en otros servicios. |

Los errores HTTP de Odoo (autenticación, permisos, URL inexistente) son comunes a todos los servicios: ver [Errores HTTP de Odoo](api-json2.md#errores-http-de-odoo).
