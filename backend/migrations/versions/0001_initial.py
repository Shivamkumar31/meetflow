"""initial schema

Revision ID: 0001
Revises:
"""
from alembic import op

from app import models  # noqa: F401
from app.db import Base

revision = "0001"
down_revision = None


def upgrade():
    # Baseline: creates every table defined in app/models.py. Add new revisions with
    #   alembic revision --autogenerate -m "your change"
    Base.metadata.create_all(bind=op.get_bind())


def downgrade():
    Base.metadata.drop_all(bind=op.get_bind())
