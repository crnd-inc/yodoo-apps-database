from odoo.addons.yodoo_apps_database.tools.migration_utils import (
    create_or_update_serie,
)
from odoo.addons.generic_mixin.tools.migration_utils import ensure_version


@ensure_version('0.58.0')
def migrate(cr, version):
    create_or_update_serie(cr, 20, 0)
