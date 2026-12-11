from datetime import datetime

from markupsafe import Markup

from odoo import _, models
from odoo.exceptions import UserError


class DeliveryRouteClose(models.Model):
    """Confirmacion y validacion de los documentos de las visitas al cerrar el
    recorrido."""
    _inherit = 'delivery.route'

    def _close_visit_documents(self):
        """Confirma las ventas y valida los remitos en borrador de las visitas
        del recorrido. Devuelve [(documento, error)] con lo que fallo: un fallo
        deja el documento como estaba y no frena a los demas ni al cierre."""
        self.ensure_one()
        errors = []

        # Entradas: se leen ahora, y la foto de los envases de sus clientes se
        # toma antes de validar nada, porque las ventas y los recambios
        # entregan envases y cambiarian lo que el cliente tiene.
        incoming = self._incoming_draft_pickings()
        containers = self._customer_containers_snapshot(incoming.partner_id)

        # Salidas: ventas. Los pedidos salen de las lineas como recordset, asi
        # el rastrillo (que copia el pedido de su visita) no lo repite.
        orders = self.delivery_route_line_ids.sale_order_id.filtered(lambda o: o.state in ('draft', 'sent'))
        for order in orders:
            errors += self._close_sale_order(order)

        # Salidas: entregas del recambio, despues de las ventas y antes de
        # cualquier entrada, para que lo recibido no tape una falta de stock.
        replacement_outs = self.delivery_route_line_ids.replacement_out_picking_id.filtered(
            lambda p: p.state == 'draft'
        )
        for picking in replacement_outs:
            error = self._close_run(picking, lambda: self._reserve_replacement_out(picking))
            if error:
                errors.append((picking, error))

        # Entradas: retiro, retiro por comodato y recibido del recambio, en
        # orden de visita. Lo que se saca del cliente se descuenta de la foto
        # solo si el picking se valido: asi la visita siguiente ve lo que queda.
        for picking in incoming:
            demand = self._customer_demand(picking)
            error = self._close_run(picking, lambda: self._receive_from_customer(picking, demand, containers))
            if error:
                errors.append((picking, error))
            else:
                self._discount_customer_containers(picking, demand, containers)
        return errors

    def _incoming_draft_pickings(self):
        """Pickings de entrada en borrador del recorrido (retiro, retiro por
        comodato y recibido del recambio), en orden de visita. Es un recordset:
        la visita y su rastrillo, que comparten picking, no lo repiten."""
        pickings = self.env['stock.picking']
        # Sin hora de visita (False) no se puede comparar con un datetime: va al final.
        lines = self.delivery_route_line_ids.sorted(lambda l: (l.visit_date_hour or datetime.max, l.id))
        for line in lines:
            pickings |= line.withdrawal_picking_id | line.comodato_withdrawal_picking_id | line.replacement_in_picking_id
        return pickings.filtered(lambda p: p.state == 'draft')

    def _customer_containers_snapshot(self, partners):
        """Envases de los clientes tal como estan ahora:
        {'quantity': {(cliente, plantilla, estado): cantidad},
        'lots': {(cliente, plantilla, lote): estado}}, todo por id."""
        snapshot = {'quantity': {}, 'lots': {}}
        containers = self.env['water.container'].search([('partner_id', 'in', partners.ids), ('quantity', '>', 0)])
        for container in containers:
            key = (container.partner_id.id, container.product_id.id, container.state)
            snapshot['quantity'][key] = snapshot['quantity'].get(key, 0) + container.quantity
            if container.lot_id:
                snapshot['lots'][(container.partner_id.id, container.product_id.id, container.lot_id.id)] = container.state
        return snapshot

    def _customer_demand(self, picking):
        """Lo que un picking de entrada le saca al cliente:
        {'quantity': {(plantilla, estado): cantidad}, 'lots': {(plantilla, lote): estado}}.
        Solo cuentan los envases (retornables y frio/calor). Un move sin estado
        no se cuenta: la validacion levanta su propio error (_sync_water_containers)."""
        demand = {'quantity': {}, 'lots': {}}
        for move in picking.move_ids:
            if not (move.is_returnable or move.is_frio_calor):
                continue
            state = 'asignado' if move.is_frio_calor else move.container_state
            if not state:
                continue
            template = move.product_id.product_tmpl_id
            if move.has_tracking == 'serial':
                for lot in move.lot_ids:
                    demand['lots'][(template, lot)] = state
            else:
                key = (template, state)
                demand['quantity'][key] = demand['quantity'].get(key, 0) + move.product_uom_qty
        return demand

    def _check_customer_has(self, picking, demand, containers):
        """UserError si el cliente no tiene lo que el picking le saca."""
        partner = picking.partner_id
        missing = []
        for (template, lot), state in demand['lots'].items():
            if containers['lots'].get((partner.id, template.id, lot.id)) != state:
                missing.append(_(
                    "%(product)s: la serie %(lot)s no es un envase del cliente en estado %(state)s",
                    product=template.display_name, lot=lot.name, state=state,
                ))
        for (template, state), quantity in demand['quantity'].items():
            held = containers['quantity'].get((partner.id, template.id, state), 0)
            if quantity > held:
                missing.append(_(
                    "%(product)s en estado %(state)s: se retiran %(qty)s y el cliente tiene %(held)s",
                    product=template.display_name, state=state, qty=quantity, held=held,
                ))
        if missing:
            raise UserError(_(
                "El cliente %(partner)s no tiene lo que se retira: %(missing)s.",
                partner=partner.display_name, missing="; ".join(missing),
            ))

    def _receive_from_customer(self, picking, demand, containers):
        """Confirma y valida una entrada (cliente al camion), si el cliente
        tiene lo que se retira. Con serie conserva los lotes que tenia el
        move; sin serie fija la cantidad pedida."""
        self._check_customer_has(picking, demand, containers)
        lots = {move: move.lot_ids for move in picking.move_ids if move.has_tracking == 'serial'}
        picking.action_confirm()
        for move in picking.move_ids:
            if move.has_tracking == 'serial':
                if move.lot_ids != lots.get(move, move.lot_ids):
                    move.lot_ids = lots[move]
            else:
                move.quantity = move.product_uom_qty
            move.picked = True
        self._close_validate_picking(picking)

    def _discount_customer_containers(self, picking, demand, containers):
        """Descuenta de la foto lo que el picking valido le saco al cliente."""
        partner_id = picking.partner_id.id
        for (template, lot), state in demand['lots'].items():
            containers['lots'].pop((partner_id, template.id, lot.id), None)
            key = (partner_id, template.id, state)
            containers['quantity'][key] = containers['quantity'].get(key, 0) - 1
        for (template, state), quantity in demand['quantity'].items():
            key = (partner_id, template.id, state)
            containers['quantity'][key] = containers['quantity'].get(key, 0) - quantity

    def _close_sale_order(self, order):
        """Confirma la venta y valida su remito en el camion. Devuelve
        [(documento, error)].

        Dos etapas, cada una en su savepoint: si falla la segunda (falta de
        stock) la venta sigue confirmada, que es lo que paso en la realidad, y
        el remito queda confirmado en el camion, listo para validarlo a mano."""
        error = self._close_run(order, lambda: self._confirm_sale_order_in_truck(order))
        if error:
            return [(order, error)]
        errors = []
        for picking in order.picking_ids.filtered(lambda p: p.picking_type_code == 'outgoing' and p.state != 'cancel'):
            error = self._close_run(picking, lambda: self._reserve_and_validate_picking(picking))
            if error:
                errors.append((picking, error))
        return errors

    def _confirm_sale_order_in_truck(self, order):
        """Confirma la venta y pasa su remito de salida a la ubicacion del
        camion (ver _move_order_pickings_to_truck)."""
        order.action_confirm()
        self._move_order_pickings_to_truck(order)

    def _move_order_pickings_to_truck(self, order):
        """Pasa los remitos de salida de la venta a la ubicacion del camion,
        porque al confirmar Odoo los reserva en el almacen, y los deja en la
        linea de la visita y en la de su rastrillo. Devuelve los remitos.

        Es idempotente: un remito que ya esta en el camion no se toca, para no
        deshacer una reserva ya hecha ahi. Lo usan el cierre del recorrido y
        la confirmacion manual de las ventas del servicio (ivess_webservice)."""
        self.ensure_one()
        truck = self.delivery_number_id.location_id
        if not truck:
            raise UserError(_("El reparto del recorrido %s no tiene ubicacion de camion.", self.display_name))
        pickings = order.picking_ids.filtered(lambda p: p.picking_type_code == 'outgoing' and p.state != 'cancel')
        to_move = pickings.filtered(lambda p: p.state != 'done' and p.location_id != truck)
        to_move.do_unreserve()
        # write() del picking propaga la ubicacion a sus moves
        to_move.write({'location_id': truck.id})
        if pickings:
            # sudo: quien confirma a mano puede no tener escritura sobre las lineas del recorrido
            self.delivery_route_line_ids.filtered(lambda l: l.sale_order_id == order).sudo().stock_picking_id = pickings[0]
        return pickings

    def _reserve_and_validate_picking(self, picking):
        """Reserva en la ubicacion del picking y lo valida. Sin stock suficiente
        no se fuerza nada: UserError."""
        picking.action_assign()
        not_assigned = picking.move_ids.filtered(lambda m: m.state != 'assigned')
        if not_assigned:
            raise UserError(_(
                "Stock insuficiente en %(location)s para: %(products)s.",
                location=picking.location_id.display_name,
                products=", ".join(not_assigned.product_id.mapped('display_name')),
            ))
        self._close_validate_picking(picking)

    def _reserve_replacement_out(self, picking):
        """Confirma, reserva y valida la entrega de un recambio (camion al
        cliente). Se mide el faltante antes de confirmar: confirmar una salida
        con faltante dejaria que la entrada del recambio, al validarse, le
        reserve el envase recien recibido (stock.move._trigger_assign). Con
        faltante: UserError y el picking queda en borrador."""
        shortage = self._replacement_out_shortage(picking)
        if shortage:
            raise UserError(_(
                "Stock insuficiente en %(location)s para el envase entregado (%(shortage)s).",
                location=picking.location_id.display_name, shortage=shortage,
            ))
        picking.action_confirm()
        picking.action_assign()
        # action_assign reserva cualquier serie del camion: se fija la pedida
        # (requested_lot_ids, que en borrador no podia ir en lot_ids).
        for move in picking.move_ids.filtered(lambda m: m.has_tracking == 'serial'):
            requested = move.requested_lot_ids
            free_quants = self.env['stock.quant']._gather(move.product_id, move.location_id).filtered(
                lambda q: q.lot_id in requested and q.available_quantity > 0
            )
            # Series pedidas con stock libre, mas las que el move ya reservo
            available = free_quants.lot_id | (requested & move.move_line_ids.lot_id)
            if set(available.ids) != set(move.lot_ids.ids):
                move.lot_ids = available
                
            move._recompute_state()
        not_assigned = picking.move_ids.filtered(lambda m: m.state != 'assigned')
        if not_assigned:
            raise UserError(_(
                "No se pudo reservar en %(location)s: %(products)s.",
                location=picking.location_id.display_name,
                products=", ".join(not_assigned.product_id.mapped('display_name')),
            ))
        picking.move_ids.picked = True
        self._close_validate_picking(picking)

    def _replacement_out_shortage(self, picking):
        """Texto con lo que falta en el camion para entregar lo pedido, o False
        si alcanza. Con serie se mira cada serie pedida (requested_lot_ids);
        sin serie, la cantidad por producto. Solo lee."""
        quant = self.env['stock.quant']
        location = picking.location_id
        missing = []
        needed = {}  # {producto: cantidad}, solo productos sin serie
        for move in picking.move_ids:
            product = move.product_id
            if move.has_tracking == 'serial':
                for lot in move.requested_lot_ids:
                    if quant._get_available_quantity(product, location, lot_id=lot) < 1:
                        missing.append(_("%(product)s: la serie %(lot)s no esta disponible",
                                        product=product.display_name, lot=lot.name))
            else:
                needed[product] = needed.get(product, 0) + move.product_uom_qty
        for product, quantity in needed.items():
            available = quant._get_available_quantity(product, location)
            if available < quantity:
                missing.append(_("%(product)s: se entregan %(qty)s y hay %(available)s",
                                product=product.display_name, qty=quantity, available=available))
        return "; ".join(missing)

    def _close_run(self, document, func):
        """Corre func() en un savepoint: si falla con UserError (incluye
        ValidationError) se deshace solo esa etapa, el documento queda como
        estaba y se le deja una nota. Devuelve el error o False."""
        try:
            with self.env.cr.savepoint():
                func()
        except UserError as e:
            document.message_post(body=_(
                "Al cerrar el recorrido %(route)s no se pudo completar este documento: %(error)s",
                route=self.display_name, error=str(e),
            ))
            return str(e)
        return False

    def _post_close_errors_chatter(self, errors):
        """Un solo mensaje en el recorrido con el documento, el cliente y el
        error de cada fallo."""
        if not errors:
            return
        lines = [
            Markup('• %s (%s): %s') % (document.display_name, document.partner_id.display_name, error)
            for document, error in errors
        ]
        self.message_post(
            body=Markup('Documentos que no se pudieron confirmar o validar al cerrar:<br/>')
            + Markup('<br/>').join(lines)
        )

    def _close_validate_picking(self, picking):
        """Valida el picking. button_validate puede devolver un wizard (backorder)
        o acciones de impresion, por eso el exito se verifica por el estado:
        si no quedo done, UserError."""
        picking.with_context(
            skip_backorder=True,
            picking_ids_not_to_backorder=picking.ids,
        ).button_validate()
        if picking.state != 'done':
            raise UserError(_("No se pudo validar el remito %(picking)s (estado: %(state)s).",
                            picking=picking.name, state=picking.state))
