"""País en las empresas de transporte y en las solicitudes de registro

companies, holdings y warehouses ya tenían `country`; faltaba en las empresas
de transporte y en las dos tablas de solicitudes. Lo existente es de EE.UU.

Revision ID: 039_country_on_carriers
Revises: 038_driver_invitations
"""
from alembic import op
import sqlalchemy as sa

revision = "039_country_on_carriers"
down_revision = "038_driver_invitations"
branch_labels = None
depends_on = None

TABLES = ("transport_companies", "transport_applications", "company_applications")


def upgrade():
    for table in TABLES:
        op.add_column(table, sa.Column("country", sa.String(2), nullable=False, server_default="US"))


def downgrade():
    for table in TABLES:
        op.drop_column(table, "country")
