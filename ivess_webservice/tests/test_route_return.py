from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestRouteReturn(TransactionCase):
    """T18679: estado 'Vuelta a fábrica' del recorrido y servicio return_to_factory."""

    DATE = "2026-12-22"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.location = cls.env["stock.location"].create({
            "name": "Reparto T18679",
            "usage": "internal",
            "aguas_idreparto": 987654,
        })
        cls.reparto = cls.env["delivery.route.number"].create({"location_id": cls.location.id})
        cls.service = cls.env["ivess.route.return"]

    def _route(self, state="in_progress"):
        return self.env["delivery.route"].create({
            "name": "Recorrido T18679",
            "delivery_number_id": self.reparto.id,
            "delivery_date": self.DATE,
            "state": state,
        })

    def test_button_only_from_in_progress(self):
        route = self._route()
        route.action_set_return_to_factory()
        self.assertEqual(route.state, "return_to_factory")
        with self.assertRaises(UserError):
            route.action_set_return_to_factory()
        with self.assertRaises(UserError):
            self._route("draft").action_set_return_to_factory()

    def test_close_validation(self):
        for state in ("in_progress", "return_to_factory"):
            self._route(state)._validate_state()
        for state in ("draft", "sincronizado", "closed"):
            with self.assertRaises(ValidationError):
                self._route(state)._validate_state()

    def test_service_changes_state_and_is_idempotent(self):
        route = self._route()
        res = self.service.return_to_factory(987654, self.DATE)
        self.assertEqual(res, {"route_id": route.id, "state": "return_to_factory"})
        self.assertEqual(route.state, "return_to_factory")
        messages = len(route.message_ids)
        res = self.service.return_to_factory(987654, self.DATE)
        self.assertEqual(res, {"route_id": route.id, "state": "return_to_factory"})
        self.assertEqual(len(route.message_ids), messages)

    def test_service_errors(self):
        self.assertIn("Formato invalido", self.service.return_to_factory(987654, "22/12/2026")["error"])
        self.assertIn("ubicacion", self.service.return_to_factory(111, self.DATE)["error"])
        self.assertIn("No existe recorrido en progreso", self.service.return_to_factory(987654, self.DATE)["error"])
        route = self._route("sincronizado")
        self.assertIn("No existe recorrido en progreso", self.service.return_to_factory(987654, self.DATE)["error"])
        self.assertEqual(route.state, "sincronizado")

    def test_current_route_includes_return_to_factory(self):
        route = self._route("return_to_factory")
        self.assertEqual(self.reparto._get_target_route(), route)
