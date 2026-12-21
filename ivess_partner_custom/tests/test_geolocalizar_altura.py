from unittest.mock import patch

from odoo.tests import TransactionCase, tagged

GEOCODER = "odoo.addons.base_geolocalize.models.base_geocoder.BaseGeocoder.geo_find"


@tagged("post_install", "-at_install")
class TestGeolocalizarAltura(TransactionCase):
    """T18680: la altura (num) viaja a Google y, si cambia, las coordenadas
    se borran como cuando cambia la calle."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ar = cls.env.ref("base.ar")
        cls.caba = cls.env["res.country.state"].search(
            [("country_id", "=", cls.ar.id), ("name", "ilike", "Ciudad Aut")], limit=1
        )
        cls.partner = cls.env["res.partner"].create(
            {
                "name": "Cliente geolocalización T18680",
                "street": "Av. Corrientes",
                "num": "1500",
                "city": "Ciudad Autónoma de Buenos Aires",
                "state_id": cls.caba.id,
                "country_id": cls.ar.id,
            }
        )

    def _calcular(self, partner):
        consultas = []

        def geo_find(_self, address, **kwargs):
            consultas.append(address)
            return (-34.604, -58.388)

        with patch(GEOCODER, geo_find):
            partner.with_context(force_geo_localize=True).geo_localize()
        return consultas

    def test_envia_calle_y_altura(self):
        consultas = self._calcular(self.partner)
        self.assertTrue(consultas[0].startswith("Av. Corrientes 1500"), consultas)
        self.assertEqual(self.partner.partner_latitude, -34.604)
        self.assertEqual(self.partner.partner_longitude, -58.388)

    def test_no_repite_la_altura_si_la_calle_ya_la_tiene(self):
        self.partner.write({"street": "Av. Corrientes 1500"})
        consultas = self._calcular(self.partner)
        self.assertTrue(consultas[0].startswith("Av. Corrientes 1500,"), consultas)
        self.assertNotIn("1500 1500", consultas[0])

    def test_sin_altura_se_manda_solo_la_calle(self):
        self.partner.write({"num": False})
        consultas = self._calcular(self.partner)
        self.assertTrue(consultas[0].startswith("Av. Corrientes,"), consultas)

    def test_cambiar_la_altura_borra_las_coordenadas(self):
        self._calcular(self.partner)
        self.assertTrue(self.partner.partner_latitude)
        self.partner.write({"num": "3000"})
        self.assertEqual(self.partner.partner_latitude, 0.0)
        self.assertEqual(self.partner.partner_longitude, 0.0)
        consultas = self._calcular(self.partner)
        self.assertTrue(consultas[0].startswith("Av. Corrientes 3000"), consultas)

    def test_cambiar_la_altura_con_coordenadas_en_el_mismo_guardado_las_conserva(self):
        self.partner.write(
            {"num": "3000", "partner_latitude": -34.6, "partner_longitude": -58.4}
        )
        self.assertEqual(self.partner.partner_latitude, -34.6)
        self.assertEqual(self.partner.partner_longitude, -58.4)

    def test_consulta_de_zona_sin_cambios(self):
        # _geo_localize directo (como el asistente de zona) no agrega nada.
        enviados = []

        def geo_find(_self, address, **kwargs):
            enviados.append(address)
            return (-34.6, -58.4)

        with patch(GEOCODER, geo_find):
            self.env["res.partner"]._geo_localize("Mitre 500", "1714", "Ciudadela", "Buenos Aires", "Argentina")
        self.assertTrue(enviados[0].startswith("Mitre 500,"), enviados)

    def test_no_queda_la_direccion_de_entrega(self):
        for campo in ("delivery_street", "delivery_num", "delivery_partner_id"):
            self.assertNotIn(campo, self.env["res.partner"]._fields)
        self.assertNotIn("Entrega:", self.partner.direccion_completa or "")
