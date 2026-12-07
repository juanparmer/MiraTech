from odoo.modules.module import Manifest
from odoo.tools import SQL, convert_file


MODULE = "account_group_consolidation"
DEMO_GROUP = f"{MODULE}.group_delta"
FIXTURE_MARKERS = {
    "demo/delta_companies.xml": "group_delta",
    "demo/delta_moves.xml": "move_us_opening_capital",
    "demo/delta_payroll.xml": "payslip_delta_pl_march",
    "demo/delta_pl_sales.xml": "invoice_pl_wroclaw_march",
    "demo/delta_intercompany_sales.xml": "invoice_pl_us_design_may",
}


def load_demo(env):
    """Load missing Delta demo fixture sets and return the consolidation group.

    The caller controls the transaction commit.
    """
    env = env(su=True, context=dict(env.context, install_demo=True))
    env.cr.execute(SQL("SELECT pg_advisory_xact_lock(%s)", 620202603))
    with env.cr.savepoint():
        idref = {}
        for filename in Manifest.for_addon(MODULE)["demo"]:
            marker = f"{MODULE}.{FIXTURE_MARKERS[filename]}"
            if env.ref(marker, raise_if_not_found=False):
                continue
            convert_file(env, MODULE, filename, idref, "init", noupdate=True)
            env.cr.flush()
    return env.ref(DEMO_GROUP)
