"""artifact_git

Revision ID: t0003
Revises: t0002
Create Date: 2026-10-10 01:16:57.347393
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 't0003'
down_revision: str | Sequence[str] | None = 't0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('tf_git_account',
    sa.Column('user_uuid', sa.Uuid(), nullable=False),
    sa.Column('provider', sa.String(length=16), nullable=False),
    sa.Column('login', sa.String(length=100), nullable=False),
    sa.Column('provider_user_id', sa.String(length=64), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=True),
    sa.Column('bound_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('id', sa.BigInteger(), sa.Identity(always=True), nullable=False),
    sa.Column('uuid', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['user_uuid'], ['tf_user.uuid'], name=op.f('fk_tf_git_account_user_uuid'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_tf_git_account')),
    sa.UniqueConstraint('provider', 'provider_user_id', name='uq_tf_git_account_provider'),
    sa.UniqueConstraint('user_uuid', name=op.f('uq_tf_git_account_user_uuid')),
    sa.UniqueConstraint('uuid', name=op.f('uq_tf_git_account_uuid'))
    )
    op.create_table('tf_repo_collaborator',
    sa.Column('project_uuid', sa.Uuid(), nullable=False),
    sa.Column('login', sa.String(length=100), nullable=False),
    sa.Column('user_uuid', sa.Uuid(), nullable=True),
    sa.Column('permission', sa.String(length=8), nullable=False),
    sa.Column('synced_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('error', sa.String(length=300), nullable=True),
    sa.Column('id', sa.BigInteger(), sa.Identity(always=True), nullable=False),
    sa.Column('uuid', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['project_uuid'], ['tf_project.uuid'], name=op.f('fk_tf_repo_collaborator_project_uuid'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_tf_repo_collaborator')),
    sa.UniqueConstraint('project_uuid', 'login', name='uq_tf_repo_collaborator'),
    sa.UniqueConstraint('uuid', name=op.f('uq_tf_repo_collaborator_uuid'))
    )
    op.add_column('tf_artifact_version', sa.Column('author_name', sa.String(length=100), nullable=True))
    op.add_column('tf_artifact_version', sa.Column('author_login', sa.String(length=100), nullable=True))
    op.add_column('tf_artifact_version', sa.Column('committed_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('tf_artifact_version', sa.Column('web_url', sa.String(length=300), nullable=True))
    op.execute(
        "UPDATE tf_artifact_version a SET commit_sha = left(a.commit_sha, 40) || '-' || a.version_no "
        "WHERE EXISTS (SELECT 1 FROM tf_artifact_version b WHERE b.node_uuid = a.node_uuid "
        "AND b.commit_sha = a.commit_sha AND b.id < a.id)"
    )
    op.create_unique_constraint('uq_tf_artifact_commit', 'tf_artifact_version', ['node_uuid', 'commit_sha'])
    op.add_column('tf_process_node', sa.Column('artifact_path', sa.String(length=300), nullable=True))
    op.add_column('tf_project', sa.Column('repo_name', sa.String(length=100), nullable=True))
    op.add_column('tf_project', sa.Column('repo_status', sa.String(length=8), server_default='none', nullable=False))
    op.add_column('tf_project', sa.Column('repo_error', sa.String(length=300), nullable=True))
    op.add_column('tf_project', sa.Column('allow_admin_commit', sa.Boolean(), server_default=sa.false(), nullable=False))

def downgrade() -> None:
    op.drop_column('tf_project', 'allow_admin_commit')
    op.drop_column('tf_project', 'repo_error')
    op.drop_column('tf_project', 'repo_status')
    op.drop_column('tf_project', 'repo_name')
    op.drop_column('tf_process_node', 'artifact_path')
    op.drop_constraint('uq_tf_artifact_commit', 'tf_artifact_version', type_='unique')
    op.drop_column('tf_artifact_version', 'web_url')
    op.drop_column('tf_artifact_version', 'committed_at')
    op.drop_column('tf_artifact_version', 'author_login')
    op.drop_column('tf_artifact_version', 'author_name')
    op.drop_table('tf_repo_collaborator')
    op.drop_table('tf_git_account')
