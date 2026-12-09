"""saved_builds + alerts.build_id (build budget alerts)

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-10
"""
from alembic import op
import sqlalchemy as sa


revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('saved_builds',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('league_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('data', sa.JSON(), nullable=False),
    sa.Column('budget', sa.Double(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['league_id'], ['leagues.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('id', 'league_id'),
    sa.UniqueConstraint('league_id', 'name')
    )
    op.create_index(op.f('ix_saved_builds_league_id'), 'saved_builds', ['league_id'], unique=False)
    with op.batch_alter_table('alerts', schema=None) as batch_op:
        batch_op.alter_column('watch_id', existing_type=sa.Integer(), nullable=True)
        batch_op.add_column(sa.Column('build_id', sa.Integer(), nullable=True))
        batch_op.create_foreign_key('fk_alerts_build', 'saved_builds', ['build_id', 'league_id'],
                                    ['id', 'league_id'], ondelete='CASCADE')


def downgrade() -> None:
    with op.batch_alter_table('alerts', schema=None) as batch_op:
        batch_op.drop_constraint('fk_alerts_build', type_='foreignkey')
        batch_op.drop_column('build_id')
        batch_op.alter_column('watch_id', existing_type=sa.Integer(), nullable=False)
    op.drop_index(op.f('ix_saved_builds_league_id'), table_name='saved_builds')
    op.drop_table('saved_builds')
