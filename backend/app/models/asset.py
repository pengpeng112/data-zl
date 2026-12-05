from datetime import datetime, timezone

from sqlalchemy import BigInteger, Column, Integer, Text, TIMESTAMP, Boolean
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func

from ..core.db import Base


def _utc_now() -> datetime:
    """ORM 侧时间戳默认值：统一应用时钟（同 AssetDsGrant.valid_from 的 PKG-DAY1 T4 修复）。

    仅 server_default=func.now()（DB 服务器时钟）时，ORM 插入行的时间戳快于/慢于
    本机应用时钟，后续编辑若写应用时钟会出现 updated_at 回退。ORM 构造路径统一
    走应用时钟；server_default 保留兜底（裸 SQL 插入仍可用）。
    """
    return datetime.now(timezone.utc)


class AssetTable(Base):
    __tablename__ = "asset_tables"
    __table_args__ = {"schema": "asset"}

    id = Column(BigInteger, primary_key=True)
    system_code = Column(Text)
    source_code = Column(Text)
    namespace_name = Column(Text)
    schema_name = Column(Text)
    table_name = Column(Text)
    table_name_cn = Column(Text)
    name_cn_source = Column(Text)
    name_cn_status = Column(Text)
    business_desc_cn = Column(Text)
    table_role = Column(Text)
    comment = Column(Text)
    row_count_stats = Column(Text)
    column_count = Column(Integer)
    domain = Column(Text)
    grain = Column(Text)
    pk = Column(Text)
    confidence = Column(Text)
    include_status = Column(Text, server_default="candidate")
    review_status = Column(Text, server_default="unreviewed")
    reviewed_by = Column(Text)
    reviewed_at = Column(TIMESTAMP(timezone=True))
    note = Column(Text)
    source = Column(Text)
    # plan 90: empty-table governance (no business samples)
    row_presence_status = Column(Text)
    row_presence_checked_at = Column(TIMESTAMP(timezone=True))
    row_presence_method = Column(Text)
    row_presence_error_code = Column(Text)
    created_at = Column(TIMESTAMP(timezone=True), default=_utc_now, server_default=func.now())
    updated_at = Column(TIMESTAMP(timezone=True), default=_utc_now, server_default=func.now())


class AssetColumn(Base):
    __tablename__ = "asset_columns"
    __table_args__ = {"schema": "asset"}

    id = Column(BigInteger, primary_key=True)
    system_code = Column(Text)
    source_code = Column(Text)
    namespace_name = Column(Text)
    schema_name = Column(Text)
    table_name = Column(Text)
    column_id = Column(Integer)
    column_name = Column(Text)
    column_name_cn = Column(Text)
    name_cn_source = Column(Text)
    name_cn_status = Column(Text)
    business_desc_cn = Column(Text)
    value_desc_cn = Column(Text)
    data_type = Column(Text)
    length = Column(Integer)
    nullable = Column(Text)
    comment = Column(Text)
    semantic_type = Column(Text)
    is_sensitive = Column(Boolean, server_default="false")
    review_status = Column(Text, server_default="unreviewed")


class AssetRelation(Base):
    __tablename__ = "asset_relations"
    __table_args__ = {"schema": "asset"}

    id = Column(BigInteger, primary_key=True)
    rel_id = Column(Integer)
    domain = Column(Text)
    from_table = Column(Text)
    from_columns = Column(Text)
    to_table = Column(Text)
    to_columns = Column(Text)
    join_condition = Column(Text)
    cardinality = Column(Text)
    confidence = Column(Text)
    validation_level = Column(Text)
    validation_status = Column(Text)
    validation_metrics = Column(Text)
    note = Column(Text)
    validation_note = Column(Text)
    endpoint_excluded_empty = Column(Boolean, server_default="false")
    # 98号 S0：端点物理身份四元组（from/to），用于图节点唯一键与跨系统同名表区分
    from_system_code = Column(Text)
    from_source_code = Column(Text)
    from_namespace_name = Column(Text)
    from_schema_name = Column(Text)
    from_table_name = Column(Text)
    to_system_code = Column(Text)
    to_source_code = Column(Text)
    to_namespace_name = Column(Text)
    to_schema_name = Column(Text)
    to_table_name = Column(Text)
    # 关系分层：formal/candidate/dependency/deferred/sync_mapping
    relation_layer = Column(Text)
    # 稳定业务幂等键（不依赖会漂移的 rel_id；导入查重用）
    relation_business_key = Column(Text)
    # 时间戳：updated_at 由应用层（relations.py 审核编辑）手动刷新，非 server_default 单独兜底。
    # PKG-FIX-3 S1：client default=应用时钟（跨机器时钟偏差下与编辑时钟同源），
    # server_default 保留兜底裸 SQL；relations.py 编辑侧走 _monotonic_updated_at 单调不退。
    created_at = Column(TIMESTAMP(timezone=True), default=_utc_now, server_default=func.now())
    updated_at = Column(TIMESTAMP(timezone=True), default=_utc_now, server_default=func.now())


class AssetRelationReview(Base):
    __tablename__ = "asset_relation_reviews"
    __table_args__ = {"schema": "asset"}

    id = Column(BigInteger, primary_key=True)
    relation_scope = Column(Text, nullable=False, server_default="formal")
    source_relation_table = Column(Text)
    source_relation_id = Column(BigInteger)
    from_system_code = Column(Text)
    from_source_code = Column(Text)
    from_table = Column(Text, nullable=False)
    from_columns = Column(Text)
    to_system_code = Column(Text)
    to_source_code = Column(Text)
    to_table = Column(Text, nullable=False)
    to_columns = Column(Text)
    join_condition = Column(Text)
    relation_desc_cn = Column(Text)
    business_logic_cn = Column(Text)
    confidence = Column(Text)
    validation_status = Column(Text)
    review_status = Column(Text, server_default="draft")
    reviewer = Column(Text)
    reviewed_at = Column(TIMESTAMP(timezone=True))
    review_note = Column(Text)
    source_evidence = Column(Text)
    created_at = Column(TIMESTAMP(timezone=True), server_default=func.now())
    updated_at = Column(TIMESTAMP(timezone=True), server_default=func.now())
