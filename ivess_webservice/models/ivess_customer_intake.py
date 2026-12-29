import re
from datetime import datetime, time

from odoo import Command, api, fields, models
from odoo.addons.logistic_custom_ivess.models.template_delivery_route import day_mapping
from odoo.exceptions import AccessError, UserError, ValidationError

from ..utils.delivery_params import ParamErrors, check_schema
from .res_partner import CUSTOMER_INTAKE_SERVICE

# date.weekday() (0 = lunes) -> valor de template.delivery.route.day
WEEKDAYS = list(day_mapping)
HOUR_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")

# Categoria de ParamErrors -> error_code de la respuesta.
PARAM_ERROR_CODES = {
    "unknown": "desconocido",
    "missing": "faltante",
    "invalid_type": "tipo_invalido",
    "invalid_value": "valor_invalido",
}

COMPANY_TYPES = ("company", "person")
BILLING_REGIMES = ("contraentrega", "mensual")
FREQUENCIES = ("weekly", "biweekly", "monthly")
# business_unit -> nombre de la etiqueta del cliente.
BUSINESS_UNITS = {"IVESS": "Aguas", "SEC": "Somos el Cafe"}

# Largos de l10n_ar_eynes: Odoo recorta el excedente sin avisar.
MAX_LENGTHS = {"num": 5, "floor": 3, "door": 3, "apartment": 4}
PHONE_KEYS = ("phone", "mobile_number")
CUIT_TYPES = ("80", "86")  # CUIT y CUIL
DNI_TYPE = "96"
CUIT_WEIGHTS = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)
# Misma regla que res.partner._check_visit_hour de logistic_custom_ivess.
MIN_VISIT_HOUR, MAX_VISIT_HOUR, MIN_VISIT_SPAN = 7, 19, 3

ROOT_REQUIRED = {
    "external_id": str,
    "business_unit": str,
    "name": str,
    "company_type": str,
    "partner_type_code": int,
    "registration_channel_id": int,
    "fecha_alta": str,
    "requiere_comprobante": bool,
    "regimen_facturacion": str,
    "pricelist_id": int,
    "phone": str,
    "street": str,
    "num": str,
    "city_id": int,
    "salesperson": dict,
}
# Obligatorios que dependen de otro dato.
COMPANY_REQUIRED = ("identification_type", "vat", "afip_responsibility", "email")
IVESS_REQUIRED = ("visit_hour_from", "visit_hour_to", "frequency", "delivery_number", "first_delivery_date")
# Si llega uno tiene que llegar el otro: solo, se perderia o no se podria validar.
PAIRED_PARAMS = (
    ("delivery_number", "first_delivery_date"),
    ("identification_type", "vat"),
    ("visit_hour_from", "visit_hour_to"),
)
ROOT_OPTIONAL = {
    "identification_type": str,
    "vat": str,
    "afip_responsibility": str,
    "first_delivery_date": str,
    "delivery_number": int,
    "frequency": str,
    "payment_term_id": int,
    "discount_percentage": (int, float),
    "mobile_number": str,
    "email": str,
    "floor": str,
    "door": str,
    "apartment": str,
    "state_id": int,
    "zip": str,
    "address_details": str,
    "visit_hour_from": str,
    "visit_hour_to": str,
    "comment": str,
    "delivery_address": dict,
    "contacts": list,
}
DELIVERY_ADDRESS_SCHEMA = {
    "street": str,
    "num": str,
    "city_id": int,
    "state_id": int,
    "zip": str,
}
DELIVERY_ADDRESS_OPTIONAL = {"floor": str, "door": str, "apartment": str}
ADDRESS_KEYS = (*DELIVERY_ADDRESS_SCHEMA, *DELIVERY_ADDRESS_OPTIONAL)
SALESPERSON_SCHEMA = {"name": str}
SALESPERSON_OPTIONAL = {"code": str}
CONTACT_SCHEMA = {"name": str}
CONTACT_OPTIONAL = {
    "email": str,
    "phone": str,
    "function": str,
    "mobile_number": str,
    "role": str,
    # Se acepta y no se guarda (no esta en CONTACT_FIELDS): es un campo comercial,
    # Odoo lo sincroniza entre el contacto y el cliente y pisaria su CUIT.
    "vat": str,
}
CONTACT_FIELDS = ("email", "phone", "function", "mobile_number")


def _is_blank(value):
    return value is None or value == "" or value == [] or value == {}


def _clean(params):
    """Un valor vacio equivale a un parametro que no llego."""
    return {key: value for key, value in params.items() if not _is_blank(value)}


def _normalize(value):
    return " ".join(value.split()).casefold() if isinstance(value, str) else value


def _same_address(params, delivery_address):
    """Compara la direccion raiz con delivery_address, sin contar mayusculas
    ni espacios de mas."""
    delivery_address = _clean(delivery_address)
    return all(
        _normalize(params.get(key)) == _normalize(delivery_address.get(key))
        for key in ADDRESS_KEYS
    )


def _parse_date(text):
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _parse_hour(text):
    """'09:30' -> 9.5."""
    match = HOUR_RE.match(text or "")
    if not match:
        return None
    return int(match.group(1)) + int(match.group(2)) / 60


def _valid_cuit(vat):
    """Digito verificador, con la misma cuenta que check_vat_ar de l10n_ar_eynes."""
    if len(vat) != 11:
        return False
    digit = 11 - sum(int(number) * weight for number, weight in zip(vat, CUIT_WEIGHTS)) % 11
    digit = {11: 0, 10: 9}.get(digit, digit)
    return digit == int(vat[10])


def _format_phone(text):
    """'11 4444-5555' -> '+541144445555'. None si no se puede interpretar:
    otro pais, 0 inicial o caracteres que no son digitos."""
    number = re.sub(r"[\s\-()]", "", text)
    if number.startswith("+"):
        if not number.startswith("+54"):
            return None
        number = number[3:]
    elif number.startswith("54"):
        number = number[2:]
    if not re.fullmatch(r"[1-9][0-9]*", number):
        return None
    return "+54" + number


class IvessCustomerIntake(models.AbstractModel):
    _name = "ivess.customer.intake"
    _inherit = "ivess.intake.mixin"
    _description = "Servicio de alta de clientes expuesto al middleware Ivess"

    @api.model
    def create_customer(self, **kwargs):
        """Da de alta un cliente (res.partner) con sus contactos y lo vincula a
        la plantilla de reparto.

        Si llega delivery_address, esa es la direccion del cliente y la del
        nivel raiz queda en un hijo de facturacion (solo si son distintas).

        Estricto: si un dato llega y no se resuelve, responde {"error",
        "error_code", "parameter"} y no crea nada. contacts[].vat se
        acepta y no se guarda.

        Idempotente por external_id: si ya hay un contacto (aun archivado) con
        ese id, lo devuelve con already_registered y no crea ni modifica nada.
        Dos peticiones simultaneas con el mismo id las separa la constraint
        unica: la segunda falla con error HTTP y al reintentar lo encuentra.

        Fases: validar parametros -> resolver catalogos y plantilla de reparto
        -> armar los valores -> crear todo en un savepoint (un error de
        validacion de Odoo no deja un cliente a medias).

        first_delivery_date define, junto con delivery_number, la plantilla
        (ej. reparto 1 + lunes = "1A") y queda como primera visita de la
        distribucion: el cliente no entra en recorridos anteriores.
        """
        # Fase 1: parametros
        errors = self._validate_params(kwargs)
        if errors:
            return self._param_error_response(errors)
        params = _clean(kwargs)

        # Reintento: va antes de los catalogos, que pueden haber cambiado desde
        # el alta original.
        partner = self.env["res.partner"].with_context(active_test=False).search(
            [("intake_external_id", "=", params["external_id"])], limit=1
        )
        if partner:
            return self._success_response(partner, already_registered=True)

        # Fase 2: catalogos y plantilla
        resolved, error = self._resolve_catalogs(params)
        if error:
            return error

        # Fase 3 y 4: valores y creacion
        vals = self._build_partner_vals(params, resolved)
        # jumillano_recorte reserva "Requiere Factura" a un grupo que el usuario
        # del servicio no tiene, y el middleware tiene que informarlo: solo ese
        # campo se escribe con sudo, en el mismo savepoint.
        requires_receipt = vals.pop("requiere_comprobante", False)
        try:
            with self.env.cr.savepoint():
                partner = self.env["res.partner"].with_context(
                    ivess_customer_intake=CUSTOMER_INTAKE_SERVICE
                ).create(vals)
                if requires_receipt:
                    partner.sudo().write({"requiere_comprobante": True})
        except AccessError:
            # Hereda de UserError, pero es un problema de permisos del usuario del
            # servicio y no de los datos recibidos: se deja subir como error HTTP.
            raise
        except (ValidationError, UserError) as exc:
            return self._intake_error_response(str(exc), "validacion_odoo")

        return self._success_response(partner, warnings=self._build_warnings(partner, params, resolved))

    def _success_response(self, partner, already_registered=False, warnings=None):
        response = {
            "success": True,
            "customer_code": partner.customer_code or False,
            "partner_id": partner.id,
            "distribution": partner.distribution.name or "",
            "warnings": warnings or [],
        }
        if already_registered:
            response["already_registered"] = True
        return response

    # -- Avisos: el cliente ya se creo ----------------------------------------
    def _build_warnings(self, partner, params, resolved):
        warnings = []
        # Mismo criterio que el aviso de la ficha (_compute_vat_duplicado_ids):
        # CUIT/CUIL, mismo tipo de documento y contactos sin madre.
        if params.get("identification_type") in CUIT_TYPES and self.env["res.partner"].search_count([
            ("vat", "=", partner.vat),
            ("document_type_id", "=", partner.document_type_id.id),
            ("parent_id", "=", False),
            ("id", "!=", partner.id),
        ], limit=1):
            warnings.append("vat_duplicado: el CUIT ya está en otro contacto")
        if "template" in resolved:
            warning = self._route_warning(
                partner, resolved["template"], _parse_date(params["first_delivery_date"])
            )
            if warning:
                warnings.append(warning)
        return warnings

    def _route_warning(self, partner, template, first_delivery_date):
        # El mismo "hoy" con el que Odoo elige los recorridos: el de hoy no entra.
        if first_delivery_date == fields.Date.today():
            return "recorrido_de_hoy: la primera entrega es hoy y el cliente no se agregó al recorrido"
        if self.env["delivery.route.line"].search_count([
            ("client_id", "=", partner.id),
            ("route_id.template_delivery_route_id", "=", template.id),
            ("route_id.delivery_date", "=", first_delivery_date),
            ("route_id.state", "!=", "draft"),
        ], limit=1):
            return (
                "recorrido_sincronizado: el recorrido de la primera entrega ya no está en borrador; "
                "la app debe volver a sincronizarlo"
            )
        return None

    def _param_error_response(self, errors):
        # El codigo y el parametro salen de la misma categoria que informa
        # message(): la primera con detalles. El detalle puede traer una
        # aclaracion entre parentesis.
        category = next(name for name, details in errors.details.items() if details)
        return self._intake_error_response(
            errors.message(),
            PARAM_ERROR_CODES[category],
            errors.details[category][0].split(" (")[0],
        )

    # -- Fase 1: parametros ----------------------------------------------------
    def _validate_params(self, kwargs):
        errors = ParamErrors()
        known = set(ROOT_REQUIRED) | set(ROOT_OPTIONAL)
        for key in kwargs:
            if key not in known:
                errors.add("unknown", key)

        params = _clean(kwargs)
        check_schema(params, ROOT_REQUIRED, errors)
        # De los opcionales solo se revisa el tipo de los que llegaron:
        # check_schema da por faltante lo que este en el esquema y no en los datos.
        present_optional = {
            key: expected_type
            for key, expected_type in ROOT_OPTIONAL.items()
            if key in params
        }
        check_schema(params, present_optional, errors)

        if isinstance(params.get("delivery_address"), dict):
            self._validate_sub_object(
                params["delivery_address"], errors, "delivery_address.",
                DELIVERY_ADDRESS_SCHEMA, DELIVERY_ADDRESS_OPTIONAL,
            )
        if isinstance(params.get("salesperson"), dict):
            self._validate_sub_object(
                params["salesperson"], errors, "salesperson.", SALESPERSON_SCHEMA, SALESPERSON_OPTIONAL
            )
        if isinstance(params.get("contacts"), list):
            for index, contact in enumerate(params["contacts"]):
                prefix = "contacts[%d]." % index
                if not isinstance(contact, dict):
                    errors.add("invalid_type", "contacts[%d] (dict)" % index)
                    continue
                self._validate_sub_object(
                    contact, errors, prefix, CONTACT_SCHEMA, CONTACT_OPTIONAL
                )

        self._validate_conditionals(params, errors)

        # Los valores se revisan solo con tipos correctos: las categorias de
        # error mas prioritarias ya habrian tapado estos mensajes.
        if not errors:
            self._validate_values(params, errors)
        return errors

    def _validate_sub_object(self, data, errors, prefix, required, optional=None):
        optional = optional or {}
        for key in data:
            if key not in required and key not in optional:
                errors.add("unknown", prefix + key)
        data = _clean(data)
        check_schema(data, required, errors, prefix)
        present_optional = {
            key: expected_type
            for key, expected_type in optional.items()
            if key in data
        }
        check_schema(data, present_optional, errors, prefix)

    def _validate_conditionals(self, params, errors):
        required = []
        if params.get("company_type") == "company":
            required += COMPANY_REQUIRED
        if params.get("business_unit") == "IVESS":
            required += IVESS_REQUIRED
        if params.get("requiere_comprobante") is True:
            required.append("email")
        for key, pair in PAIRED_PARAMS:
            if key in params:
                required.append(pair)
            if pair in params:
                required.append(key)
        # dict.fromkeys: un dato pedido por dos reglas se informa una vez.
        for key in dict.fromkeys(required):
            if key not in params:
                errors.add("missing", key)

    def _validate_values(self, params, errors):
        if "company_type" in params and params["company_type"] not in COMPANY_TYPES:
            errors.add("invalid_value", "company_type (%s)" % "/".join(COMPANY_TYPES))
        if "frequency" in params and params["frequency"] not in FREQUENCIES:
            errors.add("invalid_value", "frequency (%s)" % "/".join(FREQUENCIES))
        if "regimen_facturacion" in params and params["regimen_facturacion"] not in BILLING_REGIMES:
            errors.add("invalid_value", "regimen_facturacion (%s)" % "/".join(BILLING_REGIMES))
        if "business_unit" in params and params["business_unit"] not in BUSINESS_UNITS:
            errors.add("invalid_value", "business_unit (%s)" % "/".join(BUSINESS_UNITS))
        for key in ("identification_type", "afip_responsibility"):
            if key in params and not params[key].isdigit():
                errors.add("invalid_value", "%s (numerico)" % key)
        self._validate_vat(params, errors)
        for key in ("first_delivery_date", "fecha_alta"):
            if key in params and _parse_date(params[key]) is None:
                errors.add("invalid_value", "%s (AAAA-MM-DD)" % key)
        self._validate_visit_hours(params, errors)
        self._validate_formats(params, errors)
        if "delivery_address" in params:
            self._validate_formats(_clean(params["delivery_address"]), errors, "delivery_address.")
        for index, contact in enumerate(params.get("contacts", [])):
            self._validate_formats(_clean(contact), errors, "contacts[%d]." % index)

    def _validate_vat(self, params, errors):
        if "vat" not in params:
            return
        vat = params["vat"]
        identification_type = params.get("identification_type")
        if not re.fullmatch(r"[0-9]+", vat):
            errors.add("invalid_value", "vat (solo digitos)")
        elif identification_type in CUIT_TYPES and not _valid_cuit(vat):
            errors.add("invalid_value", "vat (11 digitos con digito verificador valido)")
        elif identification_type == DNI_TYPE and len(vat) not in (7, 8):
            errors.add("invalid_value", "vat (DNI de 7 u 8 digitos)")

    def _validate_visit_hours(self, params, errors):
        hours = {}
        for key in ("visit_hour_from", "visit_hour_to"):
            if key in params:
                hours[key] = _parse_hour(params[key])
                if hours[key] is None:
                    errors.add("invalid_value", "%s (HH:MM)" % key)
        if len(hours) < 2 or None in hours.values():
            return
        start, end = hours["visit_hour_from"], hours["visit_hour_to"]
        if start < MIN_VISIT_HOUR:
            errors.add("invalid_value", "visit_hour_from (desde las %02d:00)" % MIN_VISIT_HOUR)
        if end > MAX_VISIT_HOUR:
            errors.add("invalid_value", "visit_hour_to (hasta las %02d:00)" % MAX_VISIT_HOUR)
        elif round((end - start) * 60) < MIN_VISIT_SPAN * 60:
            errors.add("invalid_value", "visit_hour_to (al menos %d horas despues de visit_hour_from)" % MIN_VISIT_SPAN)

    def _validate_formats(self, data, errors, prefix=""):
        """Largos y telefonos: valen para la raiz, delivery_address y contactos."""
        for key, size in MAX_LENGTHS.items():
            if key in data and len(data[key]) > size:
                errors.add("invalid_value", "%s%s (maximo %d caracteres)" % (prefix, key, size))
        for key in PHONE_KEYS:
            if key in data and _format_phone(data[key]) is None:
                errors.add("invalid_value", "%s%s (telefono argentino, sin 0 inicial)" % (prefix, key))

    # -- Fase 2: catalogos y plantilla -------------------------------------------
    def _resolve_catalogs(self, params):
        """Devuelve (resolved, error). resolved: registros ya buscados por
        clave del payload; error: respuesta del primer dato que no se resolvio."""
        env = self.env
        resolved = {}

        for key, model, label in (
            ("registration_channel_id", "registration.channel", "canal de alta"),
            ("payment_term_id", "account.payment.term", "plazo de pago"),
            ("pricelist_id", "product.pricelist", "lista de precios"),
            ("city_id", "res.city", "ciudad"),
            ("state_id", "res.country.state", "provincia"),
        ):
            if key in params:
                record = env[model].browse(params[key]).exists()
                if not record:
                    return None, self._intake_error_response(
                        "No existe %s con id %s (%s)." % (label, params[key], key), "no_encontrado", key,
                    )
                resolved[key] = record

        delivery_address = params.get("delivery_address")
        if delivery_address:
            for key, model, label in (
                ("city_id", "res.city", "ciudad"),
                ("state_id", "res.country.state", "provincia"),
            ):
                record = env[model].browse(delivery_address[key]).exists()
                if not record:
                    return None, self._intake_error_response(
                        "No existe %s con id %s (delivery_address.%s)." % (label, delivery_address[key], key),
                        "no_encontrado",
                        "delivery_address." + key,
                    )
                resolved["delivery_" + key] = record

        if "partner_type_code" in params:
            partner_type = env["client.type"].search([("code", "=", params["partner_type_code"])], limit=1)
            if not partner_type:
                return None, self._intake_error_response(
                    "No existe un tipo de cliente con codigo %s (partner_type_code)." % params["partner_type_code"],
                    "no_encontrado",
                    "partner_type_code",
                )
            resolved["partner_type"] = partner_type

        if "identification_type" in params:
            # "CUIT Pais" comparte el codigo 80 con "CUIT" y es para otros paises.
            document_type = env["res.document.type"].search(
                [
                    ("afip_code", "=", params["identification_type"]),
                    ("id", "!=", env.ref("l10n_ar_eynes.document_cuit_country").id),
                ],
                order="id",
                limit=1,
            )
            if not document_type:
                return None, self._intake_error_response(
                    "No existe un tipo de documento con codigo AFIP %s (identification_type)."
                    % params["identification_type"],
                    "no_encontrado",
                    "identification_type",
                )
            resolved["document_type"] = document_type

        if "afip_responsibility" in params:
            # Hay codigos repetidos: se toma la primera segun el orden de la
            # lista (el _order del modelo: sequence, id).
            fiscal_position = env["account.fiscal.position"].search(
                [
                    ("afip_code", "=", int(params["afip_responsibility"])),
                    ("company_id", "=", env.company.id),
                ],
                limit=1,
            )
            if not fiscal_position:
                return None, self._intake_error_response(
                    "No existe una posicion fiscal con codigo AFIP %s para la compania %s (afip_responsibility)."
                    % (params["afip_responsibility"], env.company.display_name),
                    "no_encontrado",
                    "afip_responsibility",
                )
            resolved["fiscal_position"] = fiscal_position

        if "business_unit" in params:
            tag_name = BUSINESS_UNITS[params["business_unit"]]
            tag = env["res.partner.category"].search([("name", "=", tag_name)], order="id", limit=1)
            if not tag:
                return None, self._intake_error_response(
                    "No existe la etiqueta '%s' (business_unit)." % tag_name,
                    "no_encontrado",
                    "business_unit",
                )
            resolved["business_unit"] = tag

        if "delivery_number" in params:
            template, error = self._resolve_template(
                params["delivery_number"], _parse_date(params["first_delivery_date"])
            )
            if error:
                return None, error
            resolved["template"] = template
        return resolved, None

    def _resolve_template(self, delivery_number, first_delivery_date):
        """Plantilla del reparto para el dia de la semana de first_delivery_date."""
        env = self.env
        if not env["delivery.route.number"].search_count([("number", "=", delivery_number)]):
            return None, self._intake_error_response(
                "No existe el reparto %s (delivery_number)." % delivery_number, "no_encontrado", "delivery_number",
            )
        day = WEEKDAYS[first_delivery_date.weekday()]
        templates = env["template.delivery.route"].search(
            [("delivery_number_id.number", "=", delivery_number), ("day", "=", day)]
        )
        label = "%s%s" % (delivery_number, day_mapping[day])
        if not templates:
            return None, self._intake_error_response(
                "No existe la plantilla de reparto %s (%s) para first_delivery_date %s."
                % (label, day, first_delivery_date),
                "no_encontrado",
                "delivery_number",
            )
        if len(templates) > 1:
            return None, self._intake_error_response(
                "Hay %d plantillas de reparto %s (%s): no se puede elegir una." % (len(templates), label, day),
                "ambiguo",
                "delivery_number",
            )
        return templates, None

    # -- Fase 3: valores -------------------------------------------------------
    def _build_partner_vals(self, params, resolved):
        vals = {
            "name": params["name"],
            "intake_external_id": params["external_id"],
            # is_customer se calcula desde customer_rank; con rank > 0
            # logistic_custom_ivess le asigna el codigo de cliente al crear.
            "customer_rank": 1,
        }
        if "company_type" in params:
            vals["company_type"] = params["company_type"]
        if "vat" in params:
            vals["vat"] = params["vat"]
        if "document_type" in resolved:
            vals["document_type_id"] = resolved["document_type"].id
        if "fiscal_position" in resolved:
            vals["property_account_position_id"] = resolved["fiscal_position"].id
        if "template" in resolved:
            # Sin frequency queda en la plantilla pero no en los recorridos futuros.
            vals["distribution"] = resolved["template"].id
            vals["distributions_ids"] = [Command.create({
                "distribution": resolved["template"].id,
                "frequency": params.get("frequency", False),
                "first_visit_date": _parse_date(params["first_delivery_date"]),
            })]
        for key in (
            "email",
            "address_details", "comment", "requiere_comprobante", "regimen_facturacion",
            "frequency",
        ):
            if key in params:
                vals[key] = params[key]
        for key in PHONE_KEYS:
            if key in params:
                vals[key] = _format_phone(params[key])
        if "discount_percentage" in params:
            vals["customer_discount_percentage"] = params["discount_percentage"]
        if "registration_channel_id" in params:
            vals["registration_channel_id"] = resolved["registration_channel_id"].id
        if "payment_term_id" in params:
            vals["property_payment_term_id"] = resolved["payment_term_id"].id
        if "pricelist_id" in params:
            vals["property_product_pricelist"] = resolved["pricelist_id"].id
        if "partner_type" in resolved:
            vals["partner_type_id"] = resolved["partner_type"].id
        if "business_unit" in resolved:
            vals["category_id"] = [Command.link(resolved["business_unit"].id)]
        salesperson = _clean(params["salesperson"])
        vals["external_salesperson_name"] = salesperson["name"]
        vals["external_salesperson_code"] = salesperson.get("code", False)
        if "fecha_alta" in params:
            vals["fecha_alta"] = datetime.combine(_parse_date(params["fecha_alta"]), time.min)
        for key in ("visit_hour_from", "visit_hour_to"):
            if key in params:
                vals[key] = _parse_hour(params[key])
        children = []
        root_address = self._address_vals(params, resolved.get("city_id"), resolved.get("state_id"))
        delivery_address = params.get("delivery_address")
        if delivery_address:
            # La direccion del cliente es la de entrega (la que usan los
            # recorridos); la raiz queda para facturar.
            vals.update(self._address_vals(
                delivery_address, resolved["delivery_city_id"], resolved["delivery_state_id"]
            ))
            if not _same_address(params, delivery_address):
                children.append(Command.create({"type": "invoice", **root_address}))
        else:
            vals.update(root_address)
        for contact in params.get("contacts", []):
            contact = _clean(contact)
            contact_vals = {key: contact[key] for key in CONTACT_FIELDS if key in contact}
            if "function" not in contact_vals and "role" in contact:
                contact_vals["function"] = contact["role"]
            for key in PHONE_KEYS:
                if key in contact_vals:
                    contact_vals[key] = _format_phone(contact_vals[key])
            children.append(Command.create({"type": "contact", "name": contact["name"], **contact_vals}))
        if children:
            vals["child_ids"] = children
        return vals

    def _address_vals(self, address, city, state):
        """Valores de direccion de la raiz o de delivery_address. city_id y
        state_id no pasan por onchange: city (texto, que usan los listados de
        repartos) y country_id se completan a mano."""
        vals = {
            key: address[key]
            for key in ("street", "num", "floor", "door", "apartment", "zip")
            if not _is_blank(address.get(key))
        }
        if city:
            vals.update(city_id=city.id, city=city.name)
        if state:
            vals.update(state_id=state.id, country_id=state.country_id.id)
        return vals
