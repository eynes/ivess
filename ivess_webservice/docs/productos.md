# Servicio de productos: `get_products`

Devuelve el catálogo de productos que el repartidor puede vender desde la app, con los datos que la app necesita para armar una venta.

## Índice

1. [Qué devuelve y para qué se usa](#qué-devuelve-y-para-qué-se-usa)
2. [URL, método y autenticación](#url-método-y-autenticación)
3. [Parámetros](#parámetros)
4. [Respuesta](#respuesta)
5. [Errores](#errores)

## Qué devuelve y para qué se usa

El servicio lee las plantillas de producto de Odoo (`product.template`) que cumplen **las dos** condiciones:

- están marcadas para mostrarse en la app (`show_in_app`);
- se pueden vender (`sale_ok`).

Las devuelve ordenadas por su id, con los nombres en español.

El servicio **solo lee**: no crea ni modifica nada en Odoo.

## URL, método y autenticación

```
POST https://<host-odoo>/json/2/ivess.products.report/get_products
```

Cuerpo: un objeto JSON vacío. Autenticación, cabeceras y formato de la petición: ver [Cómo se llama un servicio](api-json2.md#cómo-se-llama-un-servicio) y [Autenticación](api-json2.md#autenticación).

## Parámetros

El servicio **no acepta parámetros**. La petición debe enviarse con el cuerpo vacío. Si llega cualquier parámetro, responde con un error y no devuelve el catálogo (ver [Errores](#errores)).

## Respuesta

La respuesta es una **lista JSON** (un arreglo). Cada elemento es un producto. Si no hay productos que cumplan el filtro, la respuesta es una lista vacía (`[]`).

Hay **dos formas** de elemento, según el producto sea un servicio técnico o no.

### Producto de servicio técnico

Los productos autorizados para servicio técnico (`authorize_for_technical_service`) traen solo tres claves:

| Clave | Tipo | Campo de Odoo | Descripción |
|---|---|---|---|
| `product_id` | integer | `id` (de la plantilla) | Id de la plantilla de producto. |
| `name` | string | `name` | Nombre del producto, en español. |
| `is_service` | boolean | `authorize_for_technical_service` | Siempre `true` en esta forma. |

Estos productos **no traen `default_code`**.

### Producto común

El resto de los productos traen estas claves:

| Clave | Tipo | Campo de Odoo | Descripción |
|---|---|---|---|
| `product_id` | integer | `id` (de la plantilla) | Id de la plantilla de producto. |
| `default_code` | string o `false` | `default_code` | Código del producto. `false` si no tiene. |
| `name` | string | `name` | Nombre del producto, en español. |
| `is_promo` | boolean | `is_promo` | `true` si es una promoción. Solo las promociones traen `components`. |
| `allow_free_of_charge` | boolean | `allow_free_of_charge` | `true` si el producto admite venderse sin cargo. |
| `allows_replacement` | boolean | `allows_replacement` | `true` si el producto admite recambio. |
| `abbreviation` | string o `false` | `abbreviation` | Abreviatura del producto, de hasta 10 caracteres y única. `false` si no tiene. |
| `volume` | number | `volume` | Volumen del producto, tal como está cargado en Odoo. |
| `exclude_from_regular` | boolean | `exclude_from_regular` | Marca "Excluir de regular" del producto. Odoo la informa tal cual: ninguna validación del servicio la usa, la interpreta la app. |
| `is_returnable` | boolean | `is_returnable` | `true` si el producto es un envase retornable. En un kit con componente retornable es el del componente (ver abajo). |
| `type` | string | `type` | Tipo de producto de Odoo: `consu` (bien), `service` (servicio) o `combo`. |
| `order` | integer | `order` | Posición del producto para mostrarlo en la app. |
| `tax_amount` | number | `account.tax.amount` | Porcentaje del primer impuesto interno del producto. `0` si no tiene. |
| `vat_amount` | number | `account.tax.amount` | Porcentaje del primer IVA del producto. `0` si no tiene. |
| `components` | array | lista de materiales | Componentes de la promoción. Lista vacía (`[]`) si el producto no es una promoción. |

### Componentes de una promoción

Si `is_promo` es `true`, `components` trae un elemento por cada línea de la lista de materiales de la promoción:

| Clave | Tipo | Campo de Odoo | Descripción |
|---|---|---|---|
| `component_id` | integer | `id` (de la variante) | Id del producto componente. |
| `default_code` | string o `false` | `default_code` | Código del componente. |
| `lst_price` | number | `lst_price` | Precio de lista del componente. |
| `product_qty` | number | `product_qty` | Cantidad del componente en la promoción. |
| `is_returnable` | boolean | `is_returnable` | `true` si el componente es un envase retornable. |

### `is_returnable` en un kit

El botellón se vende como un kit: el producto que se manda es el kit, pero el envase retornable es uno de sus componentes. Para un kit que no es una promoción y tiene **exactamente un componente retornable**, `is_returnable` informa el valor de **ese componente**.

En cualquier otro caso (producto sin lista de materiales, promoción, kit sin componente retornable) informa el valor del propio producto.

Un kit con **más de un componente retornable** es un error de configuración. El servicio no corta el catálogo: lo registra en el log del servidor y ese producto informa su propio valor.

### Ejemplo

Los ejemplos se ejecutaron en stage el 03/12/2026, en fechas posteriores los datos podrian variar.

El body de la petición va vacío.

Respuesta:

```json
[
    {
        "product_id": 7517,
        "default_code": "2000063N",
        "name": "AGUA SABORIZADA 1.5L POMELO",
        "is_promo": false,
        "allow_free_of_charge": false,
        "allows_replacement": false,
        "abbreviation": false,
        "volume": 0.0,
        "exclude_from_regular": false,
        "is_returnable": false,
        "type": "consu",
        "order": 0,
        "tax_amount": 0,
        "vat_amount": 0.0,
        "components": []
    },
   {
        "product_id": 21423,
        "default_code": "20601513",
        "name": "PROMO 60 PACK DESC 2L",
        "is_promo": true,
        "allow_free_of_charge": false,
        "allows_replacement": false,
        "abbreviation": "60P DES 2",
        "volume": 0.0,
        "exclude_from_regular": false,
        "is_returnable": false,
        "type": "consu",
        "order": 99,
        "tax_amount": 0,
        "vat_amount": 21.0,
        "components": [
            {
                "component_id": 13814,
                "default_code": "20601485",
                "lst_price": 1.0,
                "product_qty": 60.0,
                "is_returnable": false
            }
        ]
    },
...etc
]
```

## Errores

Si la petición trae algún parámetro, el servicio responde con HTTP 200 y `{"error": "<mensaje>"}`, y no devuelve el catálogo:

| Mensaje | Cuándo |
|---|---|
| `Este servicio no acepta parámetros. La request debe enviarse vacía.` | La petición trae cualquier clave en el cuerpo, aunque sea una que existe en otros servicios. |

Los errores HTTP de Odoo (autenticación, permisos, URL inexistente) son comunes a todos los servicios: ver [Errores HTTP de Odoo](api-json2.md#errores-http-de-odoo).
