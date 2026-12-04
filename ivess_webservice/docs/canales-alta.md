# Servicio de canales de alta: `get_registration_channels`

Devuelve la lista de canales de alta que se pueden asignar a un cliente.

## Índice

1. [Qué devuelve y para qué se usa](#qué-devuelve-y-para-qué-se-usa)
2. [URL, método y autenticación](#url-método-y-autenticación)
3. [Parámetros](#parámetros)
4. [Respuesta](#respuesta)
5. [Errores](#errores)

## Qué devuelve y para qué se usa

El servicio lee los canales de alta de Odoo (`registration.channel`) y los devuelve **todos**, sin filtrar, ordenados por su id.

El servicio **solo lee**: no crea ni modifica nada en Odoo.

## URL, método y autenticación

```
POST https://<host-odoo>/json/2/ivess.registration.channel.report/get_registration_channels
```

Cuerpo: un objeto JSON vacío. Autenticación, cabeceras y formato de la petición: ver [Cómo se llama un servicio](api-json2.md#cómo-se-llama-un-servicio) y [Autenticación](api-json2.md#autenticación).

## Parámetros

El servicio **no acepta parámetros**. La petición debe enviarse con el cuerpo vacío. Si llega cualquier parámetro, responde con un error y no devuelve la lista (ver [Errores](#errores)).

## Respuesta

La respuesta es una **lista JSON** (un arreglo). Cada elemento es un canal. Si no hay canales cargados, la respuesta es una lista vacía (`[]`).

| Clave | Tipo | Campo de Odoo | Descripción |
|---|---|---|---|
| `registration_channel_id` | integer | `id` | Id del canal de alta. |
| `name` | string | `name` | Nombre del canal. |

### Ejemplo

Los ejemplos se ejecutaron en stage el 03/12/2026, en fechas posteriores los datos podrian variar.

El body de la petición va vacío.

Respuesta:

```json
[
    {
        "registration_channel_id": 2,
        "name": "REPARTO"
    },
    {
        "registration_channel_id": 3,
        "name": "RECOMENDADO"
    },
    {
        "registration_channel_id": 4,
        "name": "DIGITAL"
    },
    {
        "registration_channel_id": 5,
        "name": "ENCARGADO DE EDIFICIO"
    },
    {
        "registration_channel_id": 6,
        "name": "MAIL/WHATSAPP/LLAMADOS"
    },
    {
        "registration_channel_id": 7,
        "name": "FOLLETO"
    },
    {
        "registration_channel_id": 8,
        "name": "FABRICA"
    },
    {
        "registration_channel_id": 9,
        "name": "FACEBOOK"
    },
    {
        "registration_channel_id": 10,
        "name": "EASY"
    },
    {
        "registration_channel_id": 11,
        "name": "DISPLAY2"
    }
]
```

## Errores

Si la petición trae algún parámetro, el servicio responde con HTTP 200 y `{"error": "<mensaje>"}`, y no devuelve la lista:

| Mensaje | Cuándo |
|---|---|
| `Este servicio no acepta parámetros. La request debe enviarse vacía.` | La petición trae cualquier clave en el cuerpo, aunque sea una que existe en otros servicios. |

Los errores HTTP de Odoo (autenticación, permisos, URL inexistente) son comunes a todos los servicios: ver [Errores HTTP de Odoo](api-json2.md#errores-http-de-odoo).
