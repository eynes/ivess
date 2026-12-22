import re
from datetime import datetime, time

from odoo import Command, api, models
from odoo.addons.logistic_custom_ivess.models.template_delivery_route import day_mapping
from odoo.exceptions import UserError, ValidationError

from ..utils.delivery_params import ParamErrors, check_schema
from .res_partner import PARTNER_CREATE_SERVICE

# date.weekday() (0 = lunes) -> valor de template.delivery.route.day
WEEKDAYS = list(day_mapping)
HOUR_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")

COMPANY_TYPES = ("company", "person")
BILLING_REGIMES = ("contraentrega", "mensual")
FREQUENCIES = ("weekly", "biweekly", "monthly")

ROOT_REQUIRED = {
    "external_id": str,
    "name": str,
}
ROOT_OPTIONAL = {
    "company_type": str,
    "identification_type": str,
    "vat": str,
    "afip_responsibility": str,
    "first_delivery_date": str,
    "delivery_number": int,
    "frequency": str,
    "business_unit": str,
    "partner_type_code": int,
    "registration_channel_id": int,
    "fecha_alta": str,
    "requiere_comprobante": bool,
    "regimen_facturacion": str,
    "payment_term_id": int,
    "pricelist_id": int,
    "discount_percentage": (int, float),
    "phone": str,
    "mobile_number": str,
    "email": str,
    "street": str,
    "num": str,
    "floor": str,
    "door": str,
    "city_id": int,
    "state_id": int,
    "zip": str,
    "address_details": str,
    "visit_hour_from": str,
    "visit_hour_to": str,
    "comment": str,
    "delivery_address": dict,
    "salesperson": dict,
    "contacts": list,
}
DELIVERY_ADDRESS_SCHEMA = {
    "street": str,
    "num": str,
    "city_id": int,
    "state_id": int,
    "zip": str,
}
SALESPERSON_SCHEMA = {"name": str}
SALESPERSON_OPTIONAL = {"code": str}  # se valida el tipo y no se usa
CONTACT_SCHEMA = {"name": str}
CONTACT_OPTIONAL = {
    "email": str,
    "phone": str,
    "function": str,
    "mobile_number": str,
}
# vat es un campo comercial: Odoo lo sincroniza entre el contacto y el cliente,
# y si el cliente no tiene, se lo copiaria.
CONTACT_IGNORED = {"role", "vat"}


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
    return all(
        _normalize(params.get(key)) == _normalize(delivery_address[key])
        for key in DELIVERY_ADDRESS_SCHEMA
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


class IvessPartnerCreate(models.AbstractModel):
    _name = "ivess.partner.create"
    _description = "Servicio de alta de clientes expuesto al middleware Ivess"

    @api.model
    def create_partner(self, **kwargs):
        """Da de alta un cliente (res.partner) con su contacto de entrega (solo
        si delivery_address difiere de la direccion raiz), sus
        contactos y su vinculo a la plantilla de reparto.

        Estricto: si un dato llega y no se resuelve, responde {"error": ...} y
        no crea nada. Solo se ignoran salesperson.code, contacts[].role y
        contacts[].vat.

        Idempotente por external_id: si ya hay un contacto (aun archivado) con
        ese id, lo devuelve con already_registered y no crea ni modifica nada.
        Dos peticiones simultaneas con el mismo id las separa la constraint
        unica: la segunda falla con error HTTP y al reintentar lo encuentra.

        Fases: validar parametros -> resolver catalogos y plantilla de reparto
        -> armar los valores -> crear todo en un savepoint (un error de
        validacion de Odoo no deja un cliente a medias).

        first_delivery_date solo aporta el dia de la semana: junto con
        delivery_number define la plantilla (ej. reparto 1 + lunes = "1A") que
        se asigna a distribution y distributions_ids. No se guarda.
        """
        # Fase 1: parametros
        errors = self._validate_params(kwargs)
        message = errors.message()
        if message:
            return {"error": message}
        params = _clean(kwargs)

        # Reintento: va antes de los catalogos, que pueden haber cambiado desde
        # el alta original.
        partner = self.env["res.partner"].with_context(active_test=False).search(
            [("ivess_external_id", "=", params["external_id"])], limit=1
        )
        if partner:
            return self._success_response(partner, already_registered=True)

        # Fase 2: catalogos y plantilla
        resolved, error = self._resolve_catalogs(params)
        if error:
            return {"error": error}

        # Fase 3 y 4: valores y creacion
        vals = self._build_partner_vals(params, resolved)
        try:
            with self.env.cr.savepoint():
                partner = self.env["res.partner"].with_context(
                    ivess_partner_create=PARTNER_CREATE_SERVICE
                ).create(vals)
        except (ValidationError, UserError) as exc:
            return {"error": str(exc)}

        return self._success_response(partner)

    def _success_response(self, partner, already_registered=False):
        # sorted("id"): child_ids viene ordenado por nombre y la respuesta
        # respeta el orden de creacion (el de contacts).
        children = partner.child_ids.sorted("id")
        return {
            "success": True,
            "partner_id": partner.id,
            "customer_code": partner.customer_code or False,
            # [:1]: despues del alta se pueden haber cargado mas direcciones.
            "delivery_partner_id": children.filtered(lambda c: c.type == "delivery")[:1].id or False,
            "contact_ids": children.filtered(lambda c: c.type == "contact").ids,
            "already_registered": already_registered,
        }

    # -- Fase 1: parametros ----------------------------------------------------
    def _validate_params(self, kwargs):
        errors = ParamErrors()
        known = set(ROOT_REQUIRED) | set(ROOT_OPTIONAL)
        for key in kwargs:
            if key not in known:
                errors.add("unknown", key)

        params = _clean(kwargs)
        check_schema(params, ROOT_REQUIRED, errors)
        check_schema(params, {k: t for k, t in ROOT_OPTIONAL.items() if k in params}, errors)

        if isinstance(params.get("delivery_address"), dict):
            self._validate_sub_object(
                params["delivery_address"], errors, "delivery_address.", DELIVERY_ADDRESS_SCHEMA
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
                    contact, errors, prefix, CONTACT_SCHEMA, CONTACT_OPTIONAL, CONTACT_IGNORED
                )

        # La plantilla de reparto sale de los dos juntos: con uno solo se
        # perderia el otro en silencio.
        for key, pair in (
            ("delivery_number", "first_delivery_date"),
            ("first_delivery_date", "delivery_number"),
        ):
            if key in params and pair not in params:
                errors.add("missing", "%s (va junto con %s)" % (pair, key))

        # Los valores se revisan solo con tipos correctos: las categorias de
        # error mas prioritarias ya habrian tapado estos mensajes.
        if not errors:
            self._validate_values(params, errors)
        return errors

    def _validate_sub_object(self, data, errors, prefix, required, optional=None, ignored=()):
        optional = optional or {}
        for key in data:
            if key not in required and key not in optional and key not in ignored:
                errors.add("unknown", prefix + key)
        data = _clean(data)
        check_schema(data, required, errors, prefix)
        check_schema(data, {k: t for k, t in optional.items() if k in data}, errors, prefix)

    def _validate_values(self, params, errors):
        if "company_type" in params and params["company_type"] not in COMPANY_TYPES:
            errors.add("invalid_value", "company_type (%s)" % "/".join(COMPANY_TYPES))
        if "frequency" in params and params["frequency"] not in FREQUENCIES:
            errors.add("invalid_value", "frequency (%s)" % "/".join(FREQUENCIES))
        if "regimen_facturacion" in params and params["regimen_facturacion"] not in BILLING_REGIMES:
            errors.add("invalid_value", "regimen_facturacion (%s)" % "/".join(BILLING_REGIMES))
        for key in ("identification_type", "afip_responsibility"):
            if key in params and not params[key].isdigit():
                errors.add("invalid_value", "%s (numerico)" % key)
        if "vat" in params and not re.sub(r"\D", "", params["vat"]):
            errors.add("invalid_value", "vat (sin digitos)")
        for key in ("first_delivery_date", "fecha_alta"):
            if key in params and _parse_date(params[key]) is None:
                errors.add("invalid_value", "%s (AAAA-MM-DD)" % key)
        for key in ("visit_hour_from", "visit_hour_to"):
            if key in params and _parse_hour(params[key]) is None:
                errors.add("invalid_value", "%s (HH:MM)" % key)

    # -- Fase 2: catalogos y plantilla -------------------------------------------
    def _resolve_catalogs(self, params):
        """Devuelve (resolved, error). resolved: registros ya buscados por
        clave del payload; error: mensaje con el primer dato que no se resolvio."""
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
                    return None, "No existe %s con id %s (%s)." % (label, params[key], key)
                resolved[key] = record

        delivery_address = params.get("delivery_address")
        if delivery_address:
            for key, model, label in (
                ("city_id", "res.city", "ciudad"),
                ("state_id", "res.country.state", "provincia"),
            ):
                record = env[model].browse(delivery_address[key]).exists()
                if not record:
                    return None, "No existe %s con id %s (delivery_address.%s)." % (
                        label, delivery_address[key], key,
                    )
                resolved["delivery_" + key] = record

        if "partner_type_code" in params:
            partner_type = env["client.type"].search([("code", "=", params["partner_type_code"])], limit=1)
            if not partner_type:
                return None, "No existe un tipo de cliente con codigo %s (partner_type_code)." % params["partner_type_code"]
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
                return None, "No existe un tipo de documento con codigo AFIP %s (identification_type)." % params["identification_type"]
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
                return None, "No existe una posicion fiscal con codigo AFIP %s para la compania %s (afip_responsibility)." % (
                    params["afip_responsibility"], env.company.display_name,
                )
            resolved["fiscal_position"] = fiscal_position

        if "business_unit" in params:
            tag = env["res.partner.category"].search([("name", "=", params["business_unit"])], order="id", limit=1)
            if not tag:
                return None, "No existe la etiqueta '%s' (business_unit)." % params["business_unit"]
            resolved["business_unit"] = tag

        if "salesperson" in params:
            name = params["salesperson"]["name"]
            users = env["res.users"].search([("name", "=", name), ("share", "=", False)])
            if not users:
                return None, "No existe un usuario con nombre '%s' (salesperson.name)." % name
            if len(users) > 1:
                return None, "Hay %d usuarios con nombre '%s' (salesperson.name): no se puede elegir uno." % (len(users), name)
            resolved["salesperson"] = users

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
            return None, "No existe el reparto %s (delivery_number)." % delivery_number
        day = WEEKDAYS[first_delivery_date.weekday()]
        templates = env["template.delivery.route"].search(
            [("delivery_number_id.number", "=", delivery_number), ("day", "=", day)]
        )
        label = "%s%s" % (delivery_number, day_mapping[day])
        if not templates:
            return None, "No existe la plantilla de reparto %s (%s) para first_delivery_date %s." % (
                label, day, first_delivery_date,
            )
        if len(templates) > 1:
            return None, "Hay %d plantillas de reparto %s (%s): no se puede elegir una." % (len(templates), label, day)
        return templates, None

    # -- Fase 3: valores -------------------------------------------------------
    def _build_partner_vals(self, params, resolved):
        vals = {
            "name": params["name"],
            "ivess_external_id": params["external_id"],
            # is_customer se calcula desde customer_rank; con rank > 0
            # logistic_custom_ivess le asigna el codigo de cliente al crear.
            "customer_rank": 1,
        }
        if "company_type" in params:
            vals["company_type"] = params["company_type"]
        if "vat" in params:
            vals["vat"] = re.sub(r"\D", "", params["vat"])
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
            })]
        for key in (
            "phone", "mobile_number", "email", "street", "num", "floor", "door", "zip",
            "address_details", "comment", "requiere_comprobante", "regimen_facturacion",
            "frequency",
        ):
            if key in params:
                vals[key] = params[key]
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
        if "salesperson" in resolved:
            vals["user_id"] = resolved["salesperson"].id
        if "fecha_alta" in params:
            vals["fecha_alta"] = datetime.combine(_parse_date(params["fecha_alta"]), time.min)
        for key in ("visit_hour_from", "visit_hour_to"):
            if key in params:
                vals[key] = _parse_hour(params[key])
        vals.update(self._address_vals(resolved.get("city_id"), resolved.get("state_id")))

        children = []
        delivery_address = params.get("delivery_address")
        if delivery_address:
            delivery_vals = {
                "street": delivery_address["street"],
                "num": delivery_address["num"],
                "zip": delivery_address["zip"],
                **self._address_vals(resolved["delivery_city_id"], resolved["delivery_state_id"]),
            }
            if not any(key in params for key in DELIVERY_ADDRESS_SCHEMA):
                # Una sola direccion: es la del cliente (entrega y facturacion).
                vals.update(delivery_vals)
            elif not _same_address(params, delivery_address):
                children.append(Command.create({"type": "delivery", **delivery_vals}))
        for contact in params.get("contacts", []):
            contact = _clean(contact)
            children.append(Command.create({
                "type": "contact",
                "name": contact["name"],
                **{key: contact[key] for key in CONTACT_OPTIONAL if key in contact},
            }))
        if children:
            vals["child_ids"] = children
        return vals

    def _address_vals(self, city, state):
        """city_id y state_id sin onchange: se completan a mano city (texto, que
        usan los listados de repartos) y country_id."""
        vals = {}
        if city:
            vals.update(city_id=city.id, city=city.name)
        if state:
            vals.update(state_id=state.id, country_id=state.country_id.id)
        return vals
