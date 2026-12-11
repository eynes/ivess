from odoo import api, models

class IvessDeliveryRouteNumberReport(models.Model):
    _name = "ivess.delivery.route.number.report"
    _description = "Servicio de repartos expuesto al middleware Ivess"

    @api.model
    def get_delivery_route_numbers(self, **kwargs):
        if kwargs:
            return {"error": "Este servicio no acepta parámetros. La request debe enviarse vacía."}
        route_numbers = self.env["delivery.route.number"].search([], order="number")
        return [
            {
                "number": route_number.number,
                "location_id": route_number.location_id.id,
                "location_name": route_number.location_id.name,
                "category_id": route_number.category_id.id,
                "category_name": route_number.category_id.name,
            }
            for route_number in route_numbers
        ]