import re
from collections import defaultdict

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

class ResPartner(models.Model):
    _inherit = "res.partner"

    requiere_comprobante = fields.Boolean(
        string="Requiere Factura",
    )
    birthdate = fields.Date(string="Fecha de nacimiento")
    neighborhood_id = fields.Many2one(
        "res.city.neighborhood",
        string="Barrio",
        domain="[('city_id', '=?', city_id)]",
    )
    _customer_code_uniq = models.Constraint(
        "unique(customer_code)",
        "El código de cliente ya existe. No se puede repetir, tampoco el de una cuenta dada de baja.",
    )

    condicion = fields.Selection(
        selection=[
            ("madre", "Madre"),
            ("hija", "Hija"),
            ("individual", "Individual"),
        ],
        string="Condición",
        compute="_compute_condicion",
        store=True,
        index=True,
        help="Madre: tiene cuentas hijas activas (contactos de tipo \"Otra"
        " dirección\"). Hija: cuelga de una madre como \"Otra dirección\"."
        " Individual: el resto.",
    )
    codigo_bejerman = fields.Char(
        string="Código Bejerman",
        copy=False,
    )
    fecha_alta = fields.Datetime(
        string="Fecha de Alta",
        help="Fecha de alta del cliente en el sistema origen (no confundir"
        " con create_date, que es cuándo se creó el registro en Odoo).",
        copy=False,
    )
    regimen_facturacion = fields.Selection(
        selection=[
            ("contraentrega", "Contraentrega"),
            ("mensual", "Mensual"),
        ],
        string="Régimen de Facturación",
        help="Define si al cliente se le emite remito o factura y con qué"
        " frecuencia.",
        tracking=True,
    )
    pagador_modo = fields.Selection(
        selection=[
            ("madre", "Madre"),
            ("especifico", "Contacto específico"),
            ("autopago", "Autopago"),
        ],
        string="Tipo de Pagador",
        default="madre",
        required=True,
        tracking=True,
        help="Madre: paga la cuenta madre, o la propia cuenta si no tiene"
        " madre. Contacto específico: paga el contacto que se elija a mano."
        " Autopago: paga la propia cuenta.",
    )
    pagador_id = fields.Many2one(
        comodel_name="res.partner",
        string="Pagador",
        compute="_compute_pagador_id",
        store=True,
        readonly=False,
        copy=False,
        index=True,
        help="Contacto que se hace cargo de la deuda de esta cuenta.",
    )
    direccion_completa = fields.Char(
        string="Dirección Completa",
        compute="_compute_direccion_completa",
        store=True,
        index="trigram",
        help="Dirección y observaciones de dirección en un solo texto, para buscar por"
        " cualquier parte.",
    )
    vat_duplicado_ids = fields.Many2many(
        comodel_name="res.partner",
        string="Contactos con el Mismo CUIT",
        compute="_compute_vat_duplicado_ids",
    )
    alta_madre_id = fields.Many2one(
        comodel_name="res.partner",
        string="Colgar como Hija de",
        compute="_compute_alta_madre_id",
        readonly=False,
    )
    traspaso_destino_id = fields.Many2one(
        comodel_name="res.partner",
        string="Saldo Traspasado a",
        readonly=True,
        copy=False,
        index="btree_not_null",
    )
    traspaso_move_id = fields.Many2one(
        comodel_name="account.move",
        string="Asiento de Traspaso",
        readonly=True,
        copy=False,
    )
    traspaso_origen_ids = fields.One2many(
        comodel_name="res.partner",
        inverse_name="traspaso_destino_id",
        string="Recibió Saldo de",
        context={"active_test": False},
    )
    deuda_ventas = fields.Monetary(
        string="Deuda por Ventas",
        compute="_compute_deuda_por_tipo",
        help="Saldo a cobrar de la cuenta que no corresponde a frío/calor.",
    )
    deuda_frio_calor = fields.Monetary(
        string="Deuda por Frío/Calor",
        compute="_compute_deuda_por_tipo",
        help="Parte del saldo a cobrar que viene de productos marcados"
        ' "Es Frío/Calor".',
    )
    # state_id = fields.Many2one(
    #     required=True,
    # )
    # property_supplier_payment_term_id = fields.Many2one(
    #     required=True,
    # )
    unbilled_balance = fields.Monetary(
        string="Unbilled Balance",
        compute="_compute_balances",
        store=True,
    )
    final_balance = fields.Monetary(
        string="Final Balance",
        compute="_compute_balances",
        store=True,
    )

    @api.depends(
        "sale_order_ids",
        "sale_order_ids.invoice_status",
        "sale_order_ids.invoice_ids",
        "sale_order_ids.invoice_ids.state",
        "sale_order_ids.invoice_ids.payment_state",
        "sale_order_ids.amount_total",
        "sale_order_ids.state",
    )
    def _compute_balances(self):
        payments_data = self.env["account.payment.order"].search_read(
            domain=[
                ("partner_id", "in", self.ids),
                ("state", "=", "posted"),
                ("type", "=", "receipt"),
            ],
            fields=["partner_id", "amount"],
        )
        payment_totals = defaultdict(float)
        for payment in payments_data:
            payment_totals[payment["partner_id"][0]] += payment["amount"]

        for partner in self:
            unbilled = 0.0
            total_orders = 0.0
            confirmed_orders = partner.sale_order_ids.filtered(
                lambda s: s.state in ["sale", "done"]
            )
            for order in confirmed_orders:
                total_orders += order.amount_total
                if order.invoice_status == "to invoice":
                    unbilled += order.amount_total

            partner.unbilled_balance = unbilled
            partner.final_balance = total_orders - payment_totals.get(partner.id, 0.0)

    @api.depends("pagador_modo", "parent_id")
    def _compute_pagador_id(self):
        for partner in self:
            if partner.pagador_modo == "especifico":
                partner.pagador_id = partner.pagador_id
            elif partner.pagador_modo == "madre" and partner.parent_id:
                partner.pagador_id = partner.parent_id
            else:
                # _origin: un contacto nuevo todavía no tiene id propio al
                # que apuntar; se completa al guardarlo.
                partner.pagador_id = partner._origin

    @api.depends(
        "street", "num", "floor", "door", "apartment", "street2", "city", "zip",
        "address_details",
    )
    def _compute_direccion_completa(self):
        for partner in self:
            partes = [partner._texto_direccion(""), partner.address_details]
            partner.direccion_completa = " | ".join(p for p in partes if p) or False

    def _texto_direccion(self, prefijo):
        """Calle y número juntos (así "Mitre 500" se encuentra aunque estén
        en campos separados), después piso, puerta, depto, ciudad y CP."""
        valor = lambda campo: self[prefijo + campo] or ""
        texto = " ".join(filter(None, [valor("street"), valor("num")]))
        for campo, etiqueta in (("floor", _("piso")), ("door", _("puerta")), ("apartment", _("depto"))):
            if valor(campo):
                texto += " %s %s" % (etiqueta, valor(campo))
        for campo in ("street2", "city"):
            if valor(campo):
                texto += ", " + valor(campo)
        if valor("zip"):
            texto += " (%s)" % valor("zip")
        return texto.strip(", ")

    @api.depends("vat", "document_type_id", "parent_id")
    def _compute_vat_duplicado_ids(self):
        """Contactos que ya tienen el CUIT/CUIL que se está cargando en un
        alta. Mismo criterio que check_vat_duplicated de l10n_ar_eynes: mismo
        número y tipo de documento, entre contactos sin madre."""
        tipos = self.env["res.document.type"]
        for xmlid in ("l10n_ar_eynes.document_cuit", "l10n_ar_eynes.document_cuil"):
            tipos |= self.env.ref(xmlid, raise_if_not_found=False) or tipos
        for partner in self:
            vat = re.sub(r"\D", "", partner.vat or "")
            if (
                partner._origin.id
                or partner.parent_id
                or not vat
                or partner.document_type_id not in tipos
            ):
                partner.vat_duplicado_ids = False
                continue
            partner.vat_duplicado_ids = self.search(
                [
                    ("vat", "=", vat),
                    ("document_type_id", "=", partner.document_type_id.id),
                    ("parent_id", "=", False),
                ]
            )

    def _compute_alta_madre_id(self):
        self.alta_madre_id = False

    @api.onchange("alta_madre_id")
    def _onchange_alta_madre_id(self):
        # Se cuelga como las hijas que carga la importación de contactos:
        # tipo "other" para que Odoo no le pise la dirección con la de la madre.
        if self.alta_madre_id:
            self.parent_id = self.alta_madre_id
            self.type = "other"
            if "csv_inherit_commercial" in self._fields:
                self.csv_inherit_commercial = True

    @api.constrains("codigo_bejerman")
    def _check_codigo_bejerman(self):
        for partner in self:
            if not partner.codigo_bejerman:
                continue
            duplicate = self.with_context(active_test=False).search(
                [
                    ("codigo_bejerman", "=", partner.codigo_bejerman),
                    ("company_id", "=", partner.company_id.id),
                    ("id", "!=", partner.id),
                ],
                limit=1,
            )
            if duplicate:
                raise ValidationError(
                    _("Ya existe un contacto con el Código Bejerman '%s'.")
                    % partner.codigo_bejerman
                )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            # "type" no está en la ficha para un usuario común, así que lo que
            # puso el onchange de alta_madre_id no llega: se aplica acá.
            madre_id = vals.pop("alta_madre_id", False)
            if madre_id:
                vals.update(parent_id=madre_id, type="other")
                if "csv_inherit_commercial" in self._fields:
                    vals["csv_inherit_commercial"] = True
        partners = super().create(vals_list)
        partners._check_cliente_con_codigo()
        return partners

    def write(self, vals):
        if vals.get("active") is False:
            self._check_madres_sin_hijas_activas()
        self._check_pending_water_containers_before_archiving(vals)
        # base_geolocalize borra las coordenadas si cambia la calle; con la
        # altura tiene que pasar lo mismo.
        if "num" in vals and not ("partner_latitude" in vals and "partner_longitude" in vals):
            vals = dict(vals, partner_latitude=0.0, partner_longitude=0.0)
        res = super().write(vals)
        if vals.keys() & {"is_customer", "customer_rank", "customer_code"}:
            self._check_cliente_con_codigo()
        return res

    def geo_localize(self):
        # base_geolocalize manda solo street, zip, city, state y country: la
        # altura (num, de l10n_ar_eynes) queda afuera. Se geolocaliza de a un
        # contacto y la altura viaja por contexto hasta _geo_localize.
        result = True
        for partner in self:
            done = super(ResPartner, partner.with_context(ivess_geo_num=partner.num)).geo_localize()
            result = result and done
        return result

    @api.model
    def _geo_localize(self, street="", zip="", city="", state="", country=""):
        num = (self.env.context.get("ivess_geo_num") or "").strip()
        calle = (street or "").strip()
        if num and calle and calle.split()[-1] != num:
            street = "%s %s" % (calle, num)
        return super()._geo_localize(street, zip, city, state, country)

    def _check_cliente_con_codigo(self):
        """Todo cliente tiene código de cliente (T17178). Se controla después
        de la asignación automática de logistic_custom_ivess y no como
        constrains, que corre antes de que el alta reciba su código. Solo se
        toca al crear o al cambiar is_customer / customer_code: los clientes
        viejos sin código siguen guardándose mientras no se los modifique así."""
        sin_codigo = self.filtered(lambda partner: partner.is_customer and not partner.customer_code)
        if sin_codigo:
            raise ValidationError(
                _(
                    "Un cliente no puede quedar sin código de cliente (si es un alta nueva,"
                    " revisá que exista la secuencia de códigos). Contactos: %s"
                )
                % ", ".join(sin_codigo.mapped("display_name"))
            )

    @api.model
    def get_deuda_visitas(self, partner_id):
        """Deuda actual del cliente para el encabezado de "Ver visitas": los
        mismos valores que la ficha (deuda por ventas, por frío/calor y el
        botón Adeudado). No depende de ningún filtro de la lista. En una madre
        es la del grupo: la deuda de las hijas se imputa a la madre."""
        partner = self.browse(partner_id).exists()
        if not partner:
            return False
        partner.check_access("read")
        total = partner.deuda_ventas + partner.deuda_frio_calor
        # El botón Adeudado (account_followup) es de Contabilidad: quien no la
        # tiene ve el resto del encabezado, no ese botón.
        puede_ver_adeudado = hasattr(partner, "open_follow_up_report") and self.env.user.has_group(
            "account.group_account_basic"
        )
        return {
            "id": partner.id,
            "nombre": partner.display_name,
            "currency_id": partner.currency_id.id,
            "deuda_ventas": partner.deuda_ventas,
            "deuda_frio_calor": partner.deuda_frio_calor,
            "total": total,
            "adeudado": partner.total_all_due if puede_ver_adeudado else False,
            "puede_ver_adeudado": puede_ver_adeudado,
        }

    def action_solicitar_traspaso_saldo(self):
        """Quien no tiene el grupo "Traspaso de saldo" no lo ejecuta: abre el
        asistente de actividades ya completo con el contacto, para asignársela
        a alguien del grupo."""
        self.ensure_one()
        tipo = self.env.ref("ivess_partner_custom.mail_activity_type_solicitud_traspaso_saldo")
        return {
            "type": "ir.actions.act_window",
            "name": _("Solicitar traspaso de saldo"),
            "res_model": "mail.activity.schedule",
            "view_mode": "form",
            "views": [(False, "form")],
            "target": "new",
            "context": {
                "active_model": "res.partner",
                "active_id": self.id,
                "active_ids": self.ids,
                "default_res_model": "res.partner",
                "default_activity_type_id": tipo.id,
                "default_summary": _("Traspaso de saldo: %s", self.display_name),
            },
        }

    def action_archive(self):
        # Una madre con hijas activas no se archiva directo: se abre la
        # elección de la nueva madre (el cliente web ejecuta la acción).
        if len(self) == 1 and self._hijas_activas():
            return {
                "type": "ir.actions.act_window",
                "name": _("Dar de baja una cuenta madre"),
                "res_model": "ivess.baja.madre",
                "view_mode": "form",
                # action_archive llega por call_kw, no por call_button: nadie
                # completa "views" y el cliente web falla si no viene.
                "views": [(False, "form")],
                "target": "new",
                "context": {"default_madre_id": self.id},
            }
        return super().action_archive()

    @api.depends("parent_id", "type", "child_ids.type", "child_ids.active")
    def _compute_condicion(self):
        for partner in self:
            if any(child.type == "other" for child in partner.child_ids):
                partner.condicion = "madre"
            elif partner.parent_id and partner.type == "other":
                partner.condicion = "hija"
            else:
                partner.condicion = "individual"

    def _hijas_activas(self):
        """Cuentas hijas: las que cuelgan de la madre como "other", como las
        carga import_partners (las personas de contacto no cuentan)."""
        self.ensure_one()
        return self.child_ids.filtered(lambda child: child.type == "other")

    def _saldo_a_cobrar(self, company):
        """Saldo a cobrar registrado a nombre de la cuenta. En una madre incluye
        lo facturado a sus hijas, que Odoo registra en la cuenta comercial."""
        self.ensure_one()
        lines = self.env["account.move.line"].search(
            [
                ("partner_id", "=", self.id),
                ("company_id", "=", company.id),
                ("account_id.account_type", "=", "asset_receivable"),
                ("parent_state", "=", "posted"),
            ]
        )
        return sum(lines.mapped("balance"))

    def _compute_deuda_por_tipo(self):
        """Minuta del 01/10/2026 (control de gestión): separa lo que debe la
        cuenta entre frío/calor y el resto de las ventas. El saldo pendiente
        de cada factura se reparte según el peso de sus renglones de
        productos "Es Frío/Calor". Lo que no sale de una factura (saldo
        inicial, traspasos, anticipos) cuenta como ventas."""
        # sudo: la ficha la abren usuarios sin acceso a la contabilidad, igual
        # que con los demás saldos que ya muestra. Por eso se filtra la compañía.
        pendientes = self.env["account.move.line"].sudo().search(
            [
                ("partner_id", "in", self.ids),
                ("company_id", "in", self.env.companies.ids),
                ("account_id.account_type", "=", "asset_receivable"),
                ("parent_state", "=", "posted"),
                ("reconciled", "=", False),
            ]
        )
        total = defaultdict(float)
        frio_calor = defaultdict(float)
        for line in pendientes:
            total[line.partner_id.id] += line.amount_residual
            if not line.move_id.is_invoice():
                continue
            renglones = line.move_id.invoice_line_ids.filtered(lambda l: l.display_type == "product")
            importe = sum(renglones.mapped("price_total"))
            if importe:
                parte = sum(renglones.filtered(lambda l: l.product_id.is_frio_calor).mapped("price_total"))
                frio_calor[line.partner_id.id] += line.amount_residual * parte / importe
        for partner in self:
            partner.deuda_frio_calor = frio_calor[partner.id]
            partner.deuda_ventas = total[partner.id] - frio_calor[partner.id]

    def _check_madres_sin_hijas_activas(self):
        madres = self.filtered(lambda partner: partner._hijas_activas())
        if madres:
            raise UserError(
                _(
                    "No se puede dar de baja una cuenta madre con hijas activas sin elegir"
                    " cuál pasa a ser la nueva madre:\n%s\n\nArchivala desde su ficha, de a"
                    " una, para elegirla."
                )
                % "\n".join(
                    "- %s: %s"
                    % (madre.display_name, ", ".join(madre._hijas_activas().mapped("name")))
                    for madre in madres
                )
            )

    def _reasignar_hijas(self, nueva_madre):
        """La hija elegida queda sin madre y las demás hijas pasan a colgar
        de ella."""
        self.ensure_one()
        hijas = self._hijas_activas()
        if nueva_madre not in hijas:
            raise UserError(_("La nueva madre tiene que ser una de las hijas activas."))
        vals = {"parent_id": False, "type": "contact"}
        if "csv_inherit_commercial" in self._fields:
            vals["csv_inherit_commercial"] = False
        nueva_madre.write(vals)
        (hijas - nueva_madre).write({"parent_id": nueva_madre.id})
        self.message_post(
            body=_("Baja de la cuenta madre: %(nueva)s pasa a ser la nueva madre de %(hijas)s.")
            % {
                "nueva": nueva_madre.display_name,
                "hijas": ", ".join((hijas - nueva_madre).mapped("name")) or _("ninguna otra hija"),
            }
        )

    def _set_multicompany_account_fiscal_position(self, property_account_position_id):
        # l10n_ar_eynes propaga property_account_position_id a las otras
        # compañías escribiendo el campo, lo que dispara write() de nuevo
        # y por ende otra llamada a este método: sin este guard entra en
        # recursión infinita (ping-pong entre compañías) y termina en
        # RecursionError / RPC_ERROR.
        if self.env.context.get("skip_multicompany_fiscal_position"):
            return
        return super(
            ResPartner,
            self.with_context(skip_multicompany_fiscal_position=True),
        )._set_multicompany_account_fiscal_position(property_account_position_id)

    def unlink(self):
        self._check_clientes_no_se_eliminan()
        for partner in self:
            partner._check_pending_water_containers_before_archiving()
        return super().unlink()

    def _check_clientes_no_se_eliminan(self):
        """Los clientes no se borran: se archivan, para conservar sus vínculos
        y su historial. Solo un administrador puede eliminarlos."""
        if self.env.user.has_group("base.group_system"):
            return
        clientes = self.filtered("is_customer")
        if clientes:
            raise UserError(
                _(
                    "No se pueden eliminar clientes: archivalos para conservar sus vínculos"
                    " y su historial.\n%s"
                )
                % "\n".join("- %s" % cliente.display_name for cliente in clientes[:20])
            )

    def _check_pending_water_containers_before_archiving(self, vals=None):
        """Valida si hay envases pendientes al intentar archivar o eliminar."""
        if self.env.user.has_group(
            "logistic_custom_ivess.group_allow_archive_debt_or_containers"
        ):
            return

        if vals is None or vals.get("active") is False:
            errors = []
            for partner in self:
                pending = partner.check_water_container()
                # Tras un traspaso de saldo las facturas siguen impagas (no se
                # concilian) pero su deuda ya está en la cuenta destino.
                if self.env.context.get("traspaso_saldo_hecho"):
                    unpaid = 0
                else:
                    unpaid = partner.get_unpaid_invoice_count()
                if pending > 0:
                    errors.append(
                        _("This customer has %s water containers pending return.")
                        % pending
                    )
                if unpaid > 0:
                    errors.append(
                        _("This customer has %s unpaid or partially paid invoice(s).")
                        % unpaid
                    )
            if errors:
                raise UserError("\n".join(errors))

    def check_water_container(self):
        self.ensure_one()
        containers = self.env["water.container"].search(
            [
                ("partner_id", "=", self.id),
            ]
        )
        return sum(containers.mapped("quantity"))

    def get_unpaid_invoice_count(self):
        self.ensure_one()
        return self.env["account.move"].search_count(
            [
                ("partner_id", "=", self.id),
                ("move_type", "=", "out_invoice"),
                ("state", "=", "posted"),
                ("payment_state", "in", ["not_paid", "partial"]),
            ]
        )
