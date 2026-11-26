from odoo.tests.common import TransactionCase

from ..tools.migration_utils import create_or_update_serie


class TestSerie(TransactionCase):

    def test_serie_20_0_exists(self):
        serie = self.env.ref('yodoo_apps_database.yodoo_serie__20_0')
        self.assertEqual(serie.name, '20.0')
        self.assertEqual(serie.major, 20)
        self.assertEqual(serie.minor, 0)
        self.assertTrue(serie.active)

    def test_create_or_update_serie_is_idempotent(self):
        create_or_update_serie(self.env.cr, 20, 0)
        self.assertEqual(
            self.env['yodoo.serie'].search_count([('name', '=', '20.0')]), 1)
