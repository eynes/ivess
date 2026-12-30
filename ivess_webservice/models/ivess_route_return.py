from datetime import datetime

from odoo import _, api, models


class IvessRouteReturn(models.AbstractModel):
    _name = "ivess.route.return"
    _description = "Servicio de vuelta a fabrica del recorrido"

    @api.model
    def return_to_factory(self, nro_reparto, fecha_operacion):
        """Pasa a 'Vuelta a fabrica' el recorrido En progreso del reparto y la
        fecha. Si ya esta en 'Vuelta a fabrica' (la app reintenta) no escribe
        nada y responde igual.

        Devuelve {"route_id": id, "state": "return_to_factory"} o
        {"error": "..."}. Las validaciones van antes de cualquier escritura.
        """
        try:
            datetime.strptime(fecha_operacion, "%Y-%m-%d")
        except (TypeError, ValueError):
            return {"error": "Formato invalido: fecha_operacion debe ser YYYY-MM-DD."}

        ubicacion = self.env["stock.location"].search([("aguas_idreparto", "=", nro_reparto)], limit=1)
        if not ubicacion:
            return {"error": "No existe ubicacion asociada al nro de reparto provisto."}

        reparto = self.env["delivery.route.number"].search([("location_id", "=", ubicacion.id)], limit=1)
        if not reparto:
            return {"error": "No existe reparto asociado a la ubicacion del nro de reparto provisto."}

        recorrido = self.env["delivery.route"].search([
            ("delivery_number_id", "=", reparto.id),
            ("delivery_date", "=", fecha_operacion),
            ("state", "in", ("in_progress", "return_to_factory")),
        ], limit=1)
        if not recorrido:
            return {"error": "No existe recorrido en progreso para el reparto %s en la fecha %s" % (nro_reparto, fecha_operacion)}

        if recorrido.state == "in_progress":
            recorrido.action_set_return_to_factory()
            recorrido.message_post(body=_("Vuelta a fábrica desde el servicio return_to_factory."))
        return {"route_id": recorrido.id, "state": recorrido.state}
