"""assets.cx_name (CX <-> poe.ninja pairing) and opportunity_scores (score history)

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-09
"""
from alembic import op
import sqlalchemy as sa


revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('assets', schema=None) as batch_op:
        batch_op.add_column(sa.Column('cx_name', sa.String(length=200), nullable=True))
    op.create_table('opportunity_scores',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('league_id', sa.Integer(), nullable=False),
    sa.Column('asset_id', sa.Integer(), nullable=False),
    sa.Column('ts', sa.DateTime(), nullable=False),
    sa.Column('score', sa.Double(), nullable=False),
    sa.Column('confidence', sa.Double(), nullable=False),
    sa.ForeignKeyConstraint(['asset_id'], ['assets.id'], ),
    sa.ForeignKeyConstraint(['league_id'], ['leagues.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('opportunity_scores', schema=None) as batch_op:
        batch_op.create_index('ix_opportunity_scores_league_asset_ts', ['league_id', 'asset_id', 'ts'], unique=False)
        batch_op.create_index(batch_op.f('ix_opportunity_scores_league_id'), ['league_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_opportunity_scores_ts'), ['ts'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('opportunity_scores', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_opportunity_scores_ts'))
        batch_op.drop_index(batch_op.f('ix_opportunity_scores_league_id'))
        batch_op.drop_index('ix_opportunity_scores_league_asset_ts')
    op.drop_table('opportunity_scores')
    with op.batch_alter_table('assets', schema=None) as batch_op:
        batch_op.drop_column('cx_name')
