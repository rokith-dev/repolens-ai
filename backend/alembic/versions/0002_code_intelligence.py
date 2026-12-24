"""Add code intelligence tables: graph_indexes, code_symbols, code_relationships.

Revision ID: 0002_code_intelligence
Revises: 0001_initial_schema
Create Date: 2026-12-24
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_code_intelligence"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "graph_indexes",
        sa.Column("repository_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("symbols_count", sa.Integer(), nullable=False),
        sa.Column("relationships_count", sa.Integer(), nullable=False),
        sa.Column("files_analyzed", sa.Integer(), nullable=False),
        sa.Column("external_deps_count", sa.Integer(), nullable=False),
        sa.Column("circular_deps_count", sa.Integer(), nullable=False),
        sa.Column("supported_languages_json", sa.Text(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("indexed_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["repository_id"], ["repositories.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("repository_id"),
    )
    op.create_index("ix_graph_indexes_status", "graph_indexes", ["status"])

    op.create_table(
        "code_symbols",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("repository_id", sa.String(length=64), nullable=False),
        sa.Column("file_path", sa.String(length=1024), nullable=False),
        sa.Column("symbol_name", sa.String(length=255), nullable=False),
        sa.Column("qualified_name", sa.String(length=512), nullable=False),
        sa.Column("symbol_type", sa.String(length=32), nullable=False),
        sa.Column("language", sa.String(length=64), nullable=False),
        sa.Column("start_line", sa.Integer(), nullable=False),
        sa.Column("end_line", sa.Integer(), nullable=False),
        sa.Column("parent_symbol", sa.String(length=255), nullable=True),
        sa.Column("signature", sa.Text(), nullable=True),
        sa.Column("decorators_json", sa.Text(), nullable=False),
        sa.Column("bases_json", sa.Text(), nullable=False),
        sa.Column("is_exported", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["repository_id"], ["repositories.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_code_symbols_repository_id", "code_symbols", ["repository_id"])
    op.create_index("ix_code_symbols_symbol_name", "code_symbols", ["symbol_name"])
    op.create_index("ix_code_symbols_symbol_type", "code_symbols", ["symbol_type"])
    op.create_index("ix_code_symbols_language", "code_symbols", ["language"])
    op.create_index(
        "ix_code_symbols_repo_file",
        "code_symbols",
        ["repository_id", "file_path"],
        mysql_length={"file_path": 255},
    )
    op.create_index(
        "ix_code_symbols_repo_qname",
        "code_symbols",
        ["repository_id", "qualified_name"],
        mysql_length={"qualified_name": 255},
    )

    op.create_table(
        "code_relationships",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("repository_id", sa.String(length=64), nullable=False),
        sa.Column("source_id", sa.String(length=64), nullable=False),
        sa.Column("target_id", sa.String(length=64), nullable=True),
        sa.Column("target_name", sa.String(length=512), nullable=False),
        sa.Column("relationship_type", sa.String(length=32), nullable=False),
        sa.Column("resolution_status", sa.String(length=32), nullable=False),
        sa.Column("source_file", sa.String(length=1024), nullable=False),
        sa.Column("source_line", sa.Integer(), nullable=False),
        sa.Column("is_external", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["repository_id"], ["repositories.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_code_relationships_repository_id", "code_relationships", ["repository_id"])
    op.create_index("ix_code_relationships_source_id", "code_relationships", ["source_id"])
    op.create_index("ix_code_relationships_target_id", "code_relationships", ["target_id"])
    op.create_index("ix_code_relationships_relationship_type", "code_relationships", ["relationship_type"])


def downgrade() -> None:
    op.drop_index("ix_code_relationships_relationship_type", table_name="code_relationships")
    op.drop_index("ix_code_relationships_target_id", table_name="code_relationships")
    op.drop_index("ix_code_relationships_source_id", table_name="code_relationships")
    op.drop_index("ix_code_relationships_repository_id", table_name="code_relationships")
    op.drop_table("code_relationships")
    op.drop_index("ix_code_symbols_repo_qname", table_name="code_symbols", mysql_length={"qualified_name": 255})
    op.drop_index("ix_code_symbols_repo_file", table_name="code_symbols", mysql_length={"file_path": 255})
    op.drop_index("ix_code_symbols_language", table_name="code_symbols")
    op.drop_index("ix_code_symbols_symbol_type", table_name="code_symbols")
    op.drop_index("ix_code_symbols_symbol_name", table_name="code_symbols")
    op.drop_index("ix_code_symbols_repository_id", table_name="code_symbols")
    op.drop_table("code_symbols")
    op.drop_index("ix_graph_indexes_status", table_name="graph_indexes")
    op.drop_table("graph_indexes")
