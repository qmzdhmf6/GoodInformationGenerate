"""initial — 创建全部核心表

Revision ID: eefef75660a9
Revises:
Create Date: 2026-06-21 19:21:57.352743

三张表:
  - uploaded_images:       上传的商品图片
  - product_knowledge_base: RAG 知识库条目
  - product_titles:        生成的商品标题（含完整多模态产出）
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'eefef75660a9'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """创建初始表结构。"""
    # ── uploaded_images ────────────────────────────────────────
    op.create_table(
        'uploaded_images',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('filename', sa.Text(), nullable=False),
        sa.Column('storage_path', sa.Text(), nullable=False),
        sa.Column('view_type', sa.Text(), nullable=False, server_default='main'),
        sa.Column('product_group_id', sa.Text(), nullable=False),
        sa.Column('embedding_id', sa.Text(), nullable=True),
        sa.Column('width', sa.Integer(), nullable=True),
        sa.Column('height', sa.Integer(), nullable=True),
        sa.Column('file_size_bytes', sa.Integer(), nullable=True),
        sa.Column('thumbnail_path', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False,
                  server_default=sa.func.now()),
        sa.PrimaryKeyConstraint('id'),
    )

    # ── product_knowledge_base ─────────────────────────────────
    op.create_table(
        'product_knowledge_base',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('title', sa.Text(), nullable=False),
        sa.Column('category', sa.Text(), nullable=False),
        sa.Column('brand', sa.Text(), nullable=True),
        sa.Column('keywords_json', sa.Text(), nullable=True),
        sa.Column('attributes_json', sa.Text(), nullable=True),
        sa.Column('image_path', sa.Text(), nullable=False),
        sa.Column('embedding_id', sa.Text(), nullable=False),
        sa.Column('source', sa.Text(), nullable=False, server_default='seed'),
        sa.Column('created_at', sa.DateTime(), nullable=False,
                  server_default=sa.func.now()),
        sa.PrimaryKeyConstraint('id'),
    )

    # ── product_titles ─────────────────────────────────────────
    op.create_table(
        'product_titles',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('product_group_id', sa.Text(), nullable=False),
        sa.Column('generated_title', sa.Text(), nullable=False),
        sa.Column('alternative_titles_json', sa.Text(), nullable=True),
        sa.Column('match_score', sa.Float(), nullable=True),
        sa.Column('cosine_similarity', sa.Float(), nullable=True),
        sa.Column('visual_attributes_json', sa.Text(), nullable=True),
        sa.Column('grounding_report_json', sa.Text(), nullable=True),
        sa.Column('retrieved_examples_json', sa.Text(), nullable=True),
        sa.Column('prompt_assembled', sa.Text(), nullable=True),
        sa.Column('llm_model', sa.Text(), nullable=True),
        sa.Column('tokens_used', sa.Integer(), nullable=True),
        sa.Column('processing_time_ms', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False,
                  server_default=sa.func.now()),
        sa.PrimaryKeyConstraint('id'),
    )


def downgrade() -> None:
    """回滚：删除所有表。"""
    op.drop_table('product_titles')
    op.drop_table('product_knowledge_base')
    op.drop_table('uploaded_images')
