import random
import uuid
from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from ..models.ivess_customer_intake import WEEKDAYS, _valid_cuit

AFIP_CODE = 987
CLIENT_TYPE_CODE = 987654
IVESS_KEYS = ("visit_hour_from", "visit_hour_to", "frequency", "delivery_number", "first_delivery_date")


def _new_cuit():
    while True:
        vat = "30%09d" % random.randrange(10**9)
        if _valid_cuit(vat):
            return vat


@tagged("post_install", "-at_install")
class TestCustomerIntake(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        # Solo el grupo del middleware: asi un permiso faltante hace fallar el test.
        cls.user = env["res.users"].create({
            "name": "Middleware Test",
            "login": "ws_test_%s" % uuid.uuid4().hex,
            "company_id": env.company.id,
            "company_ids": [Command.set(env.company.ids)],
            "group_ids": [Command.set([env.ref("ivess_webservice.group_ivess_webservice_user").id])],
        })
        country = env.ref("base.ar")
        cls.state = env["res.country.state"].search([("country_id", "=", country.id)], limit=1)
        cls.city = env["res.city"].create({
            "name": "Ciudad Test", "country_id": country.id, "state_id": cls.state.id,
        })
        cls.client_type = env["client.type"].create({"code": CLIENT_TYPE_CODE, "description": "Test"})
        cls.channel = env["registration.channel"].create({"name": "Canal Test"})
        cls.pricelist = env["product.pricelist"].create({"name": "Lista Test"})
        # l10n_ar_eynes busca la posicion por nombre en todas las companias.
        positions = env["account.fiscal.position"].create([
            {"name": "Posicion Test", "afip_code": AFIP_CODE, "company_id": company.id}
            for company in env["res.company"].search([])
        ])
        cls.fiscal_position = positions.filtered(lambda p: p.company_id == env.company)
        # Al crear un cliente con CUIT se consulta el padron por HTTP.
        cls.classPatch(
            type(env["res.partner"]), "do_update_from_padron", lambda self, *args, **kwargs: True
        )
        for name in ("Aguas", "Somos el Cafe"):
            if not env["res.partner.category"].search([("name", "=", name)], limit=1):
                env["res.partner.category"].create({"name": name})

        # Reparto propio con recorridos semanales: cls.days[0] es hoy.
        cls.today = fields.Date.today()
        cls.days = [cls.today + timedelta(weeks=week) for week in range(7)]
        cls.number = env["delivery.route.number"].create({})
        cls.template = env["template.delivery.route"].create({
            "day": WEEKDAYS[cls.today.weekday()],
            "delivery_number_id": cls.number.id,
        })
        cls.routes = cls._create_routes(cls.days)

    @classmethod
    def _create_routes(cls, dates):
        routes = cls.env["delivery.route"]
        for date in dates:
            routes |= routes.with_context(create_from_wizard=True).create({
                "name": "%s %s" % (cls.template.name, date),
                "template_delivery_route_id": cls.template.id,
                "delivery_number_id": cls.number.id,
                "delivery_date": date,
                "create_from_wizard": True,
            })
        return routes

    # -- Helpers ---------------------------------------------------------------
    def _payload(self, drop=(), **changes):
        payload = {
            "external_id": uuid.uuid4().hex,
            "business_unit": "IVESS",
            "name": "Cliente Test",
            "company_type": "company",
            "partner_type_code": CLIENT_TYPE_CODE,
            "registration_channel_id": self.channel.id,
            "fecha_alta": str(self.today),
            "identification_type": "80",
            "vat": _new_cuit(),
            "afip_responsibility": str(AFIP_CODE),
            "requiere_comprobante": True,
            "regimen_facturacion": "mensual",
            "pricelist_id": self.pricelist.id,
            "phone": "11 4444-5555",
            "email": "facturacion@test.example",
            "street": "Calle Fiscal",
            "num": "111",
            "city_id": self.city.id,
            "state_id": self.state.id,
            "zip": "1636",
            "salesperson": {"name": "Vendedora Test", "code": "T-1"},
            "visit_hour_from": "09:00",
            "visit_hour_to": "12:00",
            "frequency": "weekly",
            "delivery_number": self.number.number,
            "first_delivery_date": str(self.days[1]),
        }
        payload.update(changes)
        for key in drop:
            payload.pop(key)
        return payload

    def _send(self, payload):
        return self.env["ivess.customer.intake"].with_user(self.user).create_customer(**payload)

    def _create(self, drop=(), **changes):
        result = self._send(self._payload(drop=drop, **changes))
        self.assertTrue(result.get("success"), result)
        return self.env["res.partner"].browse(result["partner_id"]), result

    def _assert_rejected(self, error_code, parameter, **changes):
        payload = self._payload(**changes)
        result = self._send(payload)
        self.assertEqual(result.get("error_code"), error_code, result)
        self.assertEqual(result.get("parameter"), parameter, result)
        self.assertFalse(self.env["res.partner"].search_count(
            [("intake_external_id", "=", payload["external_id"])]
        ))

    def _visit_dates(self, partner):
        lines = self.env["delivery.route.line"].search(
            [("client_id", "=", partner.id), ("route_id", "!=", False)]
        )
        return sorted(lines.mapped("route_id.delivery_date"))

    def _delivery_address(self, **changes):
        address = {
            "street": "Calle Entrega", "num": "560", "floor": "2",
            "city_id": self.city.id, "state_id": self.state.id, "zip": "1636",
        }
        address.update(changes)
        return address

    # -- Alta ------------------------------------------------------------------
    def test_alta_ivess(self):
        partner, result = self._create(contacts=[
            {"name": "Firmante", "role": "firmante", "function": "Gerencia", "mobile_number": "11 5555-6666"},
            {"name": "Recepcion", "role": "recepcion", "vat": "00000000"},
        ])
        self.assertEqual(
            set(result),
            {"success", "customer_code", "partner_id", "distribution", "warnings"},
        )
        self.assertEqual(result["distribution"], self.template.name)
        self.assertEqual(result["warnings"], [])
        self.assertTrue(partner.customer_code)
        self.assertEqual(partner.category_id.mapped("name"), ["Aguas"])
        self.assertEqual(partner.property_account_position_id, self.fiscal_position)
        self.assertEqual(partner.partner_type_id, self.client_type)
        self.assertEqual(partner.phone, "+541144445555")
        # El usuario del servicio no tiene el grupo de estatus fiscal.
        self.assertTrue(partner.requiere_comprobante)
        self.assertEqual(partner.external_salesperson_name, "Vendedora Test")
        self.assertEqual(partner.external_salesperson_code, "T-1")
        self.assertEqual(partner.distributions_ids.first_visit_date, self.days[1])
        self.assertEqual(self._visit_dates(partner), self.days[1:])
        contacts = partner.child_ids.sorted("id")
        self.assertEqual(contacts.mapped("function"), ["Gerencia", "recepcion"])
        self.assertEqual(contacts[0].mobile_number, "+541155556666")
        self.assertNotEqual(partner.vat, "00000000")

    def test_alta_sec_sin_reparto(self):
        partner, result = self._create(drop=IVESS_KEYS, business_unit="SEC")
        self.assertEqual(result["distribution"], "")
        self.assertEqual(partner.category_id.mapped("name"), ["Somos el Cafe"])
        self.assertFalse(partner.distributions_ids)

    def test_external_id_repetido(self):
        payload = self._payload()
        first = self._send(payload)
        second = self._send(payload)
        self.assertEqual(second["partner_id"], first["partner_id"])
        self.assertTrue(second["already_registered"])
        self.env["res.partner"].browse(first["partner_id"]).distributions_ids.unlink()
        self.env["res.partner"].browse(first["partner_id"]).active = False
        self.assertEqual(self._send(payload)["partner_id"], first["partner_id"])
        self.assertEqual(self.env["res.partner"].with_context(active_test=False).search_count(
            [("intake_external_id", "=", payload["external_id"])]
        ), 1)

    def test_cuit_repetido_avisa(self):
        vat = _new_cuit()
        self._create(vat=vat)
        _partner, result = self._create(vat=vat, drop=IVESS_KEYS, business_unit="SEC")
        self.assertEqual(result["warnings"], ["vat_duplicado: el CUIT ya está en otro contacto"])

    # -- Validaciones ------------------------------------------------------------
    def test_cuit_invalido(self):
        vat = _new_cuit()
        wrong = vat[:-1] + str((int(vat[-1]) + 1) % 10)
        self._assert_rejected("valor_invalido", "vat", vat=wrong)

    def test_catalogo_inexistente(self):
        self._assert_rejected("no_encontrado", "pricelist_id", pricelist_id=999999999)

    def test_error_de_permisos_no_es_validacion(self):
        def create(records, vals_list):
            raise AccessError("Sin permiso")

        self.patch(type(self.env["res.partner"]), "create", create)
        with self.assertRaises(AccessError):
            self._send(self._payload())

    def test_franja_de_tres_horas_con_minutos(self):
        partner, _result = self._create(visit_hour_from="07:10", visit_hour_to="10:10")
        self.assertAlmostEqual(partner.visit_hour_to - partner.visit_hour_from, 3.0)

    def test_franja_invalida(self):
        self._assert_rejected("valor_invalido", "visit_hour_to", visit_hour_to="11:00")

    def test_parametro_desconocido(self):
        self._assert_rejected("desconocido", "otro", otro=1)

    def test_obligatorios_condicionales(self):
        self._assert_rejected("faltante", "frequency", frequency="")
        _partner, result = self._create(
            drop=("identification_type", "vat", "afip_responsibility", "email"),
            company_type="person", requiere_comprobante=False,
        )
        self.assertTrue(result["success"])

    def test_largo_y_telefono_invalidos(self):
        self._assert_rejected("valor_invalido", "num", num="123456")
        self._assert_rejected("valor_invalido", "phone", phone="011 4444-5555")

    # -- Direcciones -------------------------------------------------------------
    def test_direcciones_distintas(self):
        partner, _result = self._create(floor="9", delivery_address=self._delivery_address())
        self.assertEqual((partner.street, partner.num, partner.floor), ("Calle Entrega", "560", "2"))
        invoice = partner.child_ids
        self.assertEqual(invoice.type, "invoice")
        self.assertEqual((invoice.street, invoice.num, invoice.floor), ("Calle Fiscal", "111", "9"))
        addresses = partner.address_get(["delivery", "invoice"])
        self.assertEqual(addresses["delivery"], partner.id)
        self.assertEqual(addresses["invoice"], invoice.id)

    def test_direcciones_iguales(self):
        address = self._delivery_address(street=" calle  FISCAL ", num="111", floor="")
        partner, _result = self._create(delivery_address=address)
        self.assertFalse(partner.child_ids)

    # -- Primera visita ----------------------------------------------------------
    def test_primera_visita_semanal(self):
        partner, _result = self._create(first_delivery_date=str(self.days[4]))
        self.assertEqual(self._visit_dates(partner), self.days[4:])
        self.routes[0]._generate_next_week_route()
        self.assertEqual(self._visit_dates(partner), self.days[4:])

    def test_primera_visita_quincenal(self):
        partner, _result = self._create(frequency="biweekly", first_delivery_date=str(self.days[2]))
        self.assertEqual(self._visit_dates(partner), self.days[2::2])
        self.routes[0]._generate_next_week_route()
        self.assertEqual(self._visit_dates(partner), self.days[2::2])

    def test_primera_visita_mensual(self):
        partner, _result = self._create(frequency="monthly", first_delivery_date=str(self.days[2]))
        expected = sorted({(date.year, date.month): date for date in reversed(self.days[2:])}.values())
        self.assertEqual(self._visit_dates(partner), expected)
        self.routes[0]._generate_next_week_route()
        self.assertEqual(self._visit_dates(partner), expected)

    def test_primera_visita_con_asistente(self):
        dates = [self.today + timedelta(weeks=week) for week in range(7, 11)]
        partner, _result = self._create(first_delivery_date=str(dates[2]))
        routes = self._create_routes(dates)
        self.env["delivery.route.mass.create.wizard"].new(
            {"template_delivery_route_id": self.template.id}
        ).set_client_to_visit(routes)
        self.assertEqual(self._visit_dates(partner), dates[2:])

    def test_sin_primera_visita_no_cambia(self):
        partner = self.env["res.partner"].create({"name": "Sin fecha", "customer_rank": 1})
        self.env["partner.distribution"].create({
            "partner_id": partner.id, "distribution": self.template.id, "frequency": "weekly",
        })
        self.assertEqual(self._visit_dates(partner), self.days[1:])

    # -- Avisos de recorrido -----------------------------------------------------
    def test_aviso_recorrido_de_hoy(self):
        partner, result = self._create(first_delivery_date=str(self.today))
        self.assertTrue(result["warnings"][0].startswith("recorrido_de_hoy:"), result)
        self.assertNotIn(self.today, self._visit_dates(partner))

    def test_aviso_recorrido_sincronizado(self):
        self.routes[1].state = "sincronizado"
        partner, result = self._create()
        self.assertTrue(result["warnings"][0].startswith("recorrido_sincronizado:"), result)
        self.assertIn(self.days[1], self._visit_dates(partner))
