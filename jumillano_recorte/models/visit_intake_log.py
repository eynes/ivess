import json

from odoo import fields, models


class JumillanoVisitIntakeLog(models.Model):
    """1.1 - Cola de errores de las visitas que llegan por
    ``ivess.operation.delivery.send_operation``.

    El servicio devuelve ``{"error": ...}`` sin dejar rastro; acá queda el payload para
    corregir el dato faltante (cliente, producto, reparto) y reintentar.
    """

    _name = "jumillano.visit.intake.log"
    _description = "Visitas de Jmobile con error"
    _order = "id desc"

    name = fields.Char(string="Visita", required=True, index=True)
    state = fields.Selection(
        [("error", "Con error"), ("resolved", "Resuelta")],
        required=True,
        default="error",
        index=True,
    )
    message = fields.Text(string="Error")
    payload = fields.Text(string="Payload recibido")
    result = fields.Text(string="Última respuesta")
    company_id = fields.Many2one(
        "res.company", string="Compañía", default=lambda self: self.env.company
    )
    attempts = fields.Integer(string="Envíos", default=1)

    @staticmethod
    def _visit_key(payload):
        """Una visita es única por reparto, cliente y hora de atención (misma regla del
        reintento del servicio).
        """
        return (
            f"{payload.get('fecha_operacion')} | "
            f"reparto {payload.get('nro_reparto')} | "
            f"cliente {payload.get('codigo_cliente')} | {payload.get('hora_atencion')} "
            f"{payload.get('usuario_reparto') or ''}"
        )

    def _track(self, payload, result):
        """Registra el error de un envío, o resuelve los errores previos de la misma
        visita.
        """
        key = self._visit_key(payload)
        Log = self.sudo()
        previous = Log.search([("name", "=", key), ("state", "=", "error")], limit=1)
        if isinstance(result, dict) and result.get("error"):
            vals = {
                "message": result["error"],
                "payload": json.dumps(
                    payload, default=str, ensure_ascii=False, indent=2
                ),
                "result": json.dumps(result, default=str, ensure_ascii=False),
            }
            if previous:
                previous.write({**vals, "attempts": previous.attempts + 1})
            else:
                Log.create({"name": key, **vals})
        elif isinstance(result, dict) and result.get("success") and previous:
            previous.write(
                {"state": "resolved", "result": json.dumps(result, default=str)}
            )

    def action_retry(self):
        """Reenvía el payload al servicio (después de corregir el dato faltante)."""
        service = self.env["ivess.operation.delivery"]
        for log in self.filtered(lambda rec: rec.state == "error"):
            service.send_operation(**json.loads(log.payload or "{}"))
        return True
