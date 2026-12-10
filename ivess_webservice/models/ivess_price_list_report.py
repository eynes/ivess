from odoo import api, fields, models


class IvessPriceListReport(models.Model):
    _name = "ivess.price.list.report"
    _description = "Lista de precios expuesta al middleware Ivess"

    @api.model
    def get_price_list(self, **kwargs):
        allowed_params = {"distribution", "customer_code"}
        unknown_params = set(kwargs) - allowed_params
        if unknown_params:
            return {
                "error": "Parámetros no reconocidos: %s. "
                        "Los parámetros aceptados son: customer_code, distribution."
                        % ", ".join(sorted(unknown_params))
            }

        distribution = kwargs.get("distribution")
        customer_code = kwargs.get("customer_code")

        if not distribution and not customer_code:
            return {"error": "Se requiere al menos uno de los siguientes parámetros: customer_code, distribution."}
        if distribution and customer_code:
            return {
                "error": "Los parámetros customer_code y distribution son mutuamente excluyentes. "
                        "Envíe solo uno de ellos."
            }

        for name, value in [("customer_code", customer_code), ("distribution", distribution)]:
            if value is not None and type(value) is not str:
                return {
                    "error": "El parámetro '%s' debe ser una cadena de texto. Tipo recibido: %s."
                            % (name, type(value).__name__)
                }

        if customer_code:
            return self._get_by_customer(customer_code)
        return self._get_by_distribution(distribution)

    # ------------------------------------------------------------------
    # Handlers principales
    # ------------------------------------------------------------------

    def _get_by_distribution(self, distribution_name):
        distribution = self.env["template.delivery.route"].search(
            [("name", "=", distribution_name)], limit=1
        )
        if not distribution:
            return {"error": "No existe ninguna distribución con el código '%s'." % distribution_name}

        dist_pricelist = distribution.pricelist_id
        if not dist_pricelist:
            return {"error": "La distribución '%s' no tiene lista de precios asignada." % distribution_name}

        base_prices = self._get_pricelist_prices(dist_pricelist)

        partners = self.env["res.partner"].search([
            ("distributions_ids.distribution", "=", distribution.id),
            ("customer_code", "!=", False),
            ("active", "=", True),
        ])

        clients = []
        for partner in partners:
            overrides = self._get_partner_overrides(partner, base_prices)
            if overrides:
                clients.append({
                    "customer_code": partner.customer_code,
                    "products": self._format_prices(overrides),
                })

        return {
            "distribution": distribution_name,
            "products": self._format_prices(base_prices),
            "clients": clients,
        }

    def _get_by_customer(self, customer_code):
        partner = self.env["res.partner"].search([
            ("customer_code", "=", customer_code),
            ("active", "=", True),
            ], limit=1)
        if not partner:
            return {"error": "No existe ningún cliente con el código '%s'." % customer_code}

        dist_entries = [
            {
                "distribution": distribution.name,
                "products": self._format_prices(self._get_pricelist_prices(distribution.pricelist_id)),
            }
            for distribution in partner.distributions_ids.distribution
        ]

        return {
            "customer_code": customer_code,
            "client_products": self._format_prices(self._get_partner_prices(partner)),
            "distributions": dist_entries,
        }

    # ------------------------------------------------------------------
    # Helpers internos
    # ------------------------------------------------------------------

    def _get_valid_items(self, pricelist):
        """Reglas de la lista vigentes hoy (se descartan las futuras y las vencidas)."""
        now = fields.Datetime.now()
        return pricelist.item_ids.filtered(
            lambda i: (not i.date_start or i.date_start <= now)
            and (not i.date_end or i.date_end >= now)
        )

    def _get_item_products(self, item):
        if item.applied_on == "0_product_variant":
            return item.product_id
        if item.applied_on == "1_product":
            return item.product_tmpl_id.product_variant_ids
        if item.applied_on == "2_product_category":
            return self.env["product.product"].search([
                ("categ_id", "child_of", item.categ_id.id),
                ("active", "=", True),
            ])
        return self.env["product.product"].search([("active", "=", True)])

    def _get_pricelist_prices(self, pricelist):
        prices = {}
        for item in self._get_valid_items(pricelist):
            for product in self._get_item_products(item):
                code = product.default_code
                key = (code, item.min_quantity)
                if not code or key in prices:
                    continue
                price, rule_id = pricelist._get_product_price_rule(product, item.min_quantity or 1.0)
                prices[key] = {
                    "price": price,
                    "price_id": rule_id or None,
                    "price_source": "pricelist",
                }
        return prices

    def _get_partner_prices(self, partner):
        discount = 1 - partner.customer_discount_percentage / 100
        prices = {
            key: {**data, "price": data["price"] * discount, "price_source": "customer_pricelist"}
            for key, data in self._get_pricelist_prices(partner.property_product_pricelist).items()
        }

        # El precio especial rige para cualquier cantidad: reemplaza todos los tramos del producto.
        seen_products = set()
        for special in partner.special_price_ids:
            code = special.product_id.default_code
            if not code or special.product_id in seen_products:
                continue
            seen_products.add(special.product_id)
            prices = {key: data for key, data in prices.items() if key[0] != code}
            prices[(code, 0.0)] = {
                "price": special.special_price,
                "price_id": special.id,
                "price_source": "special_price",
            }
        return prices

    def _get_partner_overrides(self, partner, base_prices):
        overrides = {}
        for key, partner_data in self._get_partner_prices(partner).items():
            base_data = base_prices.get(key)
            if base_data is None or partner_data["price"] != base_data["price"]:
                overrides[key] = partner_data
        return overrides

    def _format_prices(self, prices):
        return [
            {
                "price_id": data["price_id"],
                "price_source": data["price_source"],
                "default_code": code,
                "min_quantity": min_quantity,
                "price": data["price"],
            }
            for (code, min_quantity), data in prices.items()
        ]
