# Copyright 2026 Eynes
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl.html).
from odoo import api
from odoo.addons.base.models.ir_http import RequestUID
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestRequestUid(TransactionCase):
    def test_environment_with_request_uid(self):
        """El ruteo de URLs con un registro arma un entorno con un uid temporal."""
        uid = RequestUID()
        env = api.Environment(self.env.cr, uid, {})
        self.assertIs(env.uid, uid)
