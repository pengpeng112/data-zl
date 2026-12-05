from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.expression import ColumnElement
from pydantic import BaseModel, Field

from ...core.db import get_db
from ...core.security import require_permission
from ...models.asset import AssetColumn, AssetRelation, AssetTable
from ...schemas.asset import ColumnOut, RelationOut, SummaryOut, TableBrief, TableDetail
from ...schemas.common import ApiResponse, PageData
from ...services.asset_catalog import system_code_filter_values

router = APIRouter(prefix="/api/v1", tags=["tables"])

TABLE_SORT_COLUMNS: dict[str, ColumnElement] = {
    "schema_name": AssetTable.schema_name,
    "table_name": AssetTable.table_name,
    "column_count": AssetTable.column_count,
    "domain": AssetTable.domain,
}

COLUMN_SORT_COLUMNS: dict[str, ColumnElement] = {
    "schema_name": AssetColumn.schema_name,
    "table_name": AssetColumn.table_name,
    "column_name": AssetColumn.column_name,
    "column_id": AssetColumn.column_id,
    "data_type": AssetColumn.data_type,
}


def _parse_sort(sort_str: str | None, whitelist: dict[str, ColumnElement]) -> ColumnElement | None:
    if not sort_str:
        return None
    desc = False
    field = sort_str
    if field.startswith("-"):
        desc = True
        field = field[1:]
    if field not in whitelist:
        raise HTTPException(status_code=400, detail=f"不支持的排序字段: {field}，可选: {', '.join(whitelist.keys())}")
    col = whitelist[field]
    return col.desc() if desc else col.asc()


# 正式关系状态（已确认/已验证/复核通过），用于登录页“治理关系”口径
_CONFIRMED_STATUSES = (
    "verified",
    "approved",
    "manual_reviewed",
    "sample_pass",
    "sample_verified",
    "user_confirmed_sync",
    "user_confirmed_mapping",
)


@router.get("/public/stats", summary="登录页公开统计（免认证）")
def public_stats(db: Session = Depends(get_db)) -> ApiResponse[dict]:
    """登录页展示用：资产对象数（表）、字段数、治理关系数（全部 + 正式确认）。
    无需登录态，仅返回聚合计数，不含任何敏感明细。"""
    tables = db.scalar(select(func.count()).select_from(AssetTable))
    columns = db.scalar(select(func.count()).select_from(AssetColumn))
    relations = db.scalar(select(func.count()).select_from(AssetRelation))
    confirmed = db.scalar(
        select(func.count())
        .select_from(AssetRelation)
        .where(func.lower(AssetRelation.validation_status).in_(_CONFIRMED_STATUSES))
    )
    return ApiResponse(
        data={
            "tables": tables or 0,
            "columns": columns or 0,
            "relations": relations or 0,
            "confirmed_relations": confirmed or 0,
        }
    )


@router.get("/summary", response_model=ApiResponse[SummaryOut], summary="数据资产总览")
def summary(db: Session = Depends(get_db)) -> ApiResponse[SummaryOut]:
    t = db.scalar(select(func.count()).select_from(AssetTable))
    c = db.scalar(select(func.count()).select_from(AssetColumn))
    r = db.scalar(select(func.count()).select_from(AssetRelation))
    d = db.scalar(
        select(func.count(func.distinct(AssetTable.domain))).where(AssetTable.domain.isnot(None))
    )
    return ApiResponse(
        data=SummaryOut(tables=t or 0, columns=c or 0, relations=r or 0, domains=d or 0)
    )


@router.get("/overview/charts", summary="资产总览四图全量聚合（127 S4）")
def overview_charts(db: Session = Depends(get_db)) -> ApiResponse[dict]:
    """Server-side aggregates for domain / validation / partition / core-table charts.

    Avoids client page_size=1000 422 and Promise.all cascade failures.
    """
    # 业务域分布（全量）
    # PostgreSQL 要求 GROUP BY 与 SELECT 是同一表达式；SQLAlchemy 对
    # coalesce/nullif 各编译一次会产生不同绑定参数，触发 GroupingError。
    domain_key = func.coalesce(func.nullif(AssetTable.domain, ""), "未分类")
    domain_rows = db.execute(
        select(domain_key.label("domain"), func.count(AssetTable.id))
        .group_by(domain_key)
        .order_by(func.count(AssetTable.id).desc())
        .limit(20)
    ).all()
    unclassified = db.scalar(
        select(func.count()).select_from(AssetTable).where(
            (AssetTable.domain.is_(None)) | (AssetTable.domain == "")
        )
    ) or 0
    domain_total = db.scalar(select(func.count()).select_from(AssetTable)) or 0

    # 关系验证状态
    status_key = func.coalesce(func.nullif(AssetRelation.validation_status, ""), "unknown")
    status_rows = db.execute(
        select(status_key, func.count(AssetRelation.id))
        .group_by(status_key)
        .order_by(func.count(AssetRelation.id).desc())
    ).all()
    relation_total = db.scalar(select(func.count()).select_from(AssetRelation)) or 0

    # 数据库分区（优先 schema_name，其次 from_schema_name）
    partition_expr = func.coalesce(
        func.nullif(AssetRelation.from_schema_name, ""),
        func.nullif(AssetRelation.from_namespace_name, ""),
        func.split_part(AssetRelation.from_table, ".", 1),
        "?",
    )
    partition_rows = db.execute(
        select(partition_expr.label("partition"), func.count(AssetRelation.id))
        .group_by(partition_expr)
        .order_by(func.count(AssetRelation.id).desc())
        .limit(10)
    ).all()

    # 核心表 Top（按出现在关系端点次数）
    # Count both from_table and to_table via union-all subquery
    from_counts = select(
        AssetRelation.from_table.label("tbl"), func.count().label("cnt")
    ).where(AssetRelation.from_table.isnot(None)).group_by(AssetRelation.from_table)
    to_counts = select(
        AssetRelation.to_table.label("tbl"), func.count().label("cnt")
    ).where(AssetRelation.to_table.isnot(None)).group_by(AssetRelation.to_table)
    union_sub = from_counts.union_all(to_counts).subquery()
    core_rows = db.execute(
        select(union_sub.c.tbl, func.sum(union_sub.c.cnt).label("total"))
        .group_by(union_sub.c.tbl)
        .order_by(func.sum(union_sub.c.cnt).desc())
        .limit(10)
    ).all()

    # Enrich core table labels with Chinese names when available
    core_items = []
    for tbl, cnt in core_rows:
        cn = None
        if tbl and "." in str(tbl):
            schema, name = str(tbl).split(".", 1)
            row = db.scalar(
                select(AssetTable).where(
                    AssetTable.schema_name == schema, AssetTable.table_name == name
                ).limit(1)
            )
            if row:
                cn = row.table_name_cn
        core_items.append({
            "table": tbl,
            "table_name_cn": cn,
            "label": f"{cn}（{tbl}）" if cn else str(tbl),
            "count": int(cnt or 0),
        })

    return ApiResponse(data={
        "domains": {
            "items": [{"name": r[0], "count": r[1]} for r in domain_rows],
            "total_tables": domain_total,
            "unclassified": unclassified,
            "truncated": False,
        },
        "validation_status": {
            "items": [{"name": r[0], "count": r[1]} for r in status_rows],
            "total_relations": relation_total,
            "truncated": False,
        },
        "partitions": {
            "items": [{"name": r[0], "count": r[1]} for r in partition_rows],
            "label_cn": "数据库分区关系数 Top 10",
            "hint": "Oracle 对应 Owner，其他数据库对应数据库/架构或命名空间",
            "truncated": len(partition_rows) >= 10,
        },
        "core_tables": {
            "items": core_items,
            "hint": "按已治理关系数量排序，不等同于业务重要性认定",
            "truncated": False,
        },
    })


@router.get("/dashboard/summary", summary="首页指挥中心真实指标（聚合只读）")
def dashboard_summary(db: Session = Depends(get_db)) -> ApiResponse[dict]:
    """Aggregate live counts for /welcome KPI cards and lightweight charts.

    215 Day5：聚合实现移至 cockpit_stats_service.dashboard_assets（口径/字段不变）；
    新增 ai_governance_pulse 段（AI 治理脉搏，逐节故障隔离，失败不遮已有 KPI）。
    """
    from ...services.cockpit_stats_service import ai_governance_pulse, dashboard_assets

    data = dashboard_assets(db)
    data["ai_governance_pulse"] = ai_governance_pulse(db)
    return ApiResponse(data=data)


@router.get("/dashboard/ai-pulse", summary="AI 治理脉搏（独立端点；逐节降级）")
def dashboard_ai_pulse(db: Session = Depends(get_db)) -> ApiResponse[dict]:
    """AI 治理脉搏四卡 + governance_progress（复用 Day4 口径，见 §10 契约）。"""
    from ...services.cockpit_stats_service import ai_governance_pulse

    return ApiResponse(data=ai_governance_pulse(db))


def _build_table_query(
    keyword: str | None = None,
    domain: str | None = None,
    system_code: str | None = None,
    source_code: str | None = None,
    schema_name: str | None = None,
    table_name: str | None = None,
):
    stmt = select(AssetTable)
    if keyword:
        like = f"%{keyword}%"
        stmt = stmt.where(
            AssetTable.schema_name.ilike(like)
            | AssetTable.table_name.ilike(like)
            | AssetTable.table_name_cn.ilike(like)
            | AssetTable.comment.ilike(like)
            | AssetTable.business_desc_cn.ilike(like)
        )
    if domain:
        stmt = stmt.where(AssetTable.domain == domain)
    if system_code:
        codes = system_code_filter_values(system_code)
        stmt = stmt.where(AssetTable.system_code.in_(codes or [system_code]))
    if source_code:
        stmt = stmt.where(AssetTable.source_code == source_code)
    if schema_name:
        ns_key = func.coalesce(AssetTable.schema_name, AssetTable.namespace_name, "")
        stmt = stmt.where(ns_key == schema_name)
    if table_name:
        stmt = stmt.where(AssetTable.table_name == table_name)
    return stmt


@router.get("/tables", response_model=ApiResponse[PageData[TableBrief]], summary="表清单（搜索/分页）")
def list_tables(
    keyword: str | None = Query(None, description="按 schema/table/中文名/comment/业务说明模糊匹配"),
    domain: str | None = None,
    system_code: str | None = None,
    source_code: str | None = None,
    schema_name: str | None = None,
    table_name: str | None = None,
    sort: str | None = Query(None, description="排序字段: schema_name/table_name/column_count/domain，前缀 - 表示降序"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=200, description="每页条数"),
    db: Session = Depends(get_db),
) -> ApiResponse[PageData[TableBrief]]:
    base = _build_table_query(keyword, domain, system_code, source_code, schema_name, table_name)
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    order = _parse_sort(sort, TABLE_SORT_COLUMNS)
    stmt = base.order_by(order) if order is not None else base.order_by(AssetTable.schema_name, AssetTable.table_name)
    stmt = stmt.limit(page_size).offset((page - 1) * page_size)
    items = [TableBrief.model_validate(r) for r in db.scalars(stmt)]
    return ApiResponse(
        data=PageData(total=total or 0, page=page, page_size=page_size, items=items)
    )


def _relation_matches_table(
    schema_name: str,
    table_name: str,
    system_code: str | None = None,
) -> ColumnElement:
    """表详情关系匹配条件（PKG-POLISH-1）。

    兼容两种端点写法（大小写不敏感）：
    - 旧式满串 `SCHEMA.TABLE`（from_table / to_table）；
    - 结构化四元组 from_schema_name+from_table_name / to_schema_name+to_table_name
      （新接入系统的关系常只回填结构化列，裸表名靠 schema 匹配命中）。

    若传入 system_code（表详情已查到 row.system_code 或显式传入），当关系端点
    自带 from_system_code/to_system_code 时做同系统校验，排除异系统同名表的
    关系污染；端点未携带系统编码的旧记录保持兼容（不排除）。
    """
    schema_upper = schema_name.upper()
    table_upper = table_name.upper()
    full_upper = f"{schema_upper}.{table_upper}"

    from_side = (func.upper(AssetRelation.from_table) == full_upper) | (
        (func.upper(AssetRelation.from_schema_name) == schema_upper)
        & (func.upper(AssetRelation.from_table_name) == table_upper)
    )
    to_side = (func.upper(AssetRelation.to_table) == full_upper) | (
        (func.upper(AssetRelation.to_schema_name) == schema_upper)
        & (func.upper(AssetRelation.to_table_name) == table_upper)
    )
    cond: ColumnElement = from_side | to_side

    if system_code:
        sys_upper = system_code.upper()

        def _endpoint_system_ok(col) -> ColumnElement:
            carried = func.upper(func.nullif(col, ""))
            return (carried.is_(None)) | (carried == sys_upper)

        cond = (from_side & _endpoint_system_ok(AssetRelation.from_system_code)) | (
            to_side & _endpoint_system_ok(AssetRelation.to_system_code)
        )
    return cond


@router.get("/tables/{schema}/{table}", response_model=ApiResponse[dict], summary="表详情")
def get_table(
    schema: str,
    table: str,
    source_code: str | None = Query(None, description="物理来源；提供后按来源隔离同名表（146 E5）"),
    db: Session = Depends(get_db),
) -> ApiResponse[dict]:
    conditions = [AssetTable.schema_name == schema, AssetTable.table_name == table]
    if source_code:
        conditions.append(AssetTable.source_code == source_code)
    row = db.scalar(select(AssetTable).where(*conditions))
    if not row:
        raise HTTPException(status_code=404, detail="表不存在")
    detail = TableDetail.model_validate(row)
    rel_count = db.scalar(
        select(func.count()).select_from(AssetRelation).where(
            _relation_matches_table(schema, table, row.system_code)
        )
    )
    col_count = db.scalar(
        select(func.count()).select_from(AssetColumn).where(
            AssetColumn.schema_name == schema, AssetColumn.table_name == table
        )
    )
    return ApiResponse(
        data={
            **detail.model_dump(),
            "relation_count": rel_count or 0,
            "column_count_actual": col_count or 0,
        }
    )


@router.get(
    "/tables/{schema}/{table}/columns",
    response_model=ApiResponse[list[ColumnOut]],
    summary="表字段清单",
)
def get_columns(
    schema: str,
    table: str,
    source_code: str | None = Query(None, description="物理来源；提供后按来源隔离同名表（146 E5）"),
    db: Session = Depends(get_db),
) -> ApiResponse[list[ColumnOut]]:
    conditions = [AssetColumn.schema_name == schema, AssetColumn.table_name == table]
    if source_code:
        conditions.append(AssetColumn.source_code == source_code)
    stmt = select(AssetColumn).where(*conditions).order_by(AssetColumn.column_id)
    return ApiResponse(data=[ColumnOut.model_validate(r) for r in db.scalars(stmt)])


@router.get("/columns/search", response_model=ApiResponse[PageData[ColumnOut]], summary="字段搜索")
def search_columns(
    keyword: str = Query(..., min_length=1, description="字段名/中文名/注释/业务说明/取值说明关键词"),
    system_code: str | None = Query(None, description="按系统编码过滤"),
    schema_name: str | None = Query(None, description="按 schema 过滤"),
    table_name: str | None = Query(None, description="按表名过滤"),
    sort: str | None = Query(None, description="排序字段: schema_name/table_name/column_name/column_id/data_type，前缀 - 表示降序"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    db: Session = Depends(get_db),
) -> ApiResponse[PageData[ColumnOut]]:
    like = f"%{keyword}%"
    base = select(AssetColumn).where(
        AssetColumn.column_name.ilike(like)
        | AssetColumn.column_name_cn.ilike(like)
        | AssetColumn.comment.ilike(like)
        | AssetColumn.business_desc_cn.ilike(like)
        | AssetColumn.value_desc_cn.ilike(like)
    )
    if system_code:
        base = base.where(AssetColumn.system_code == system_code)
    if schema_name:
        base = base.where(AssetColumn.schema_name == schema_name)
    if table_name:
        base = base.where(AssetColumn.table_name == table_name)
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    order = _parse_sort(sort, COLUMN_SORT_COLUMNS)
    stmt = base.order_by(order) if order is not None else base.order_by(AssetColumn.schema_name, AssetColumn.table_name, AssetColumn.column_id)
    stmt = stmt.limit(page_size).offset((page - 1) * page_size)
    items = [ColumnOut.model_validate(r) for r in db.scalars(stmt)]
    return ApiResponse(
        data=PageData(total=total or 0, page=page, page_size=page_size, items=items)
    )


@router.get(
    "/tables/{schema}/{table}/relations",
    response_model=ApiResponse[list[RelationOut]],
    summary="该表的关联关系（上下游）",
)
def get_table_relations(
    schema: str,
    table: str,
    source_code: str | None = Query(None, description="物理来源；提供后校验表归属，避免串库（146 E5）"),
    db: Session = Depends(get_db),
) -> ApiResponse[list[RelationOut]]:
    table_conditions = [
        AssetTable.schema_name == schema,
        AssetTable.table_name == table,
    ]
    if source_code:
        table_conditions.append(AssetTable.source_code == source_code)
    row = db.scalar(select(AssetTable).where(*table_conditions))
    if source_code and not row:
        raise HTTPException(status_code=404, detail="表不存在或来源不匹配")
    stmt = select(AssetRelation).where(
        _relation_matches_table(schema, table, row.system_code if row else None)
    )
    return ApiResponse(data=[RelationOut.model_validate(r) for r in db.scalars(stmt)])


# ──────────────────────────────────────────────
# P7 中文注释治理 API
# ──────────────────────────────────────────────

class TableAnnotationUpdate(BaseModel):
    table_name_cn: str | None = None
    business_desc_cn: str | None = None
    table_role: str | None = None
    note: str | None = None


class ColumnAnnotationUpdate(BaseModel):
    column_name_cn: str | None = None
    business_desc_cn: str | None = None
    value_desc_cn: str | None = None
    semantic_type: str | None = None
    is_sensitive: bool | None = None
    comment: str | None = None


@router.patch("/tables/{table_id}/annotation", summary="更新表中文名/业务说明", dependencies=[Depends(require_permission("asset.annotation"))])
def update_table_annotation(table_id: int, req: TableAnnotationUpdate, db: Session = Depends(get_db)) -> ApiResponse[dict]:
    t = db.get(AssetTable, table_id)
    if not t:
        raise HTTPException(status_code=404)
    for key in ("table_name_cn", "business_desc_cn", "table_role", "note"):
        val = getattr(req, key)
        if val is not None:
            setattr(t, key, val)
    db.commit()
    return ApiResponse(data={"id": t.id, "table_name": t.table_name, "table_name_cn": t.table_name_cn})


@router.patch("/columns/{column_id}/annotation", summary="更新字段中文名/业务说明/取值说明", dependencies=[Depends(require_permission("asset.annotation"))])
def update_column_annotation(column_id: int, req: ColumnAnnotationUpdate, db: Session = Depends(get_db)) -> ApiResponse[dict]:
    c = db.get(AssetColumn, column_id)
    if not c:
        raise HTTPException(status_code=404)
    for key in ("column_name_cn", "business_desc_cn", "value_desc_cn", "semantic_type", "comment"):
        val = getattr(req, key)
        if val is not None:
            setattr(c, key, val)
    if req.is_sensitive is not None:
        c.is_sensitive = req.is_sensitive
    db.commit()
    return ApiResponse(data={"id": c.id, "column_name": c.column_name, "column_name_cn": c.column_name_cn})


@router.get("/annotations/missing", summary="缺失中文注释清单（表 + 字段）")
def missing_annotations(
    system_code: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(30, ge=1, le=200),
    db: Session = Depends(get_db),
) -> ApiResponse[dict]:
    missing_tables = select(AssetTable).where(
        (AssetTable.table_name_cn.is_(None)) | (AssetTable.table_name_cn == "")
    )
    if system_code:
        missing_tables = missing_tables.where(AssetTable.system_code == system_code)
    tb_total = db.scalar(select(func.count()).select_from(missing_tables.subquery())) or 0

    missing_cols = select(AssetColumn).where(
        (AssetColumn.column_name_cn.is_(None)) | (AssetColumn.column_name_cn == "")
    )
    if system_code:
        missing_cols = missing_cols.where(AssetColumn.system_code == system_code)
    col_total = db.scalar(select(func.count()).select_from(missing_cols.subquery())) or 0

    tables_sample = db.scalars(
        missing_tables.order_by(AssetTable.table_name).limit(page_size).offset((page - 1) * page_size)
    ).all()
    cols_sample = db.scalars(
        missing_cols.order_by(AssetColumn.table_name, AssetColumn.column_name).limit(page_size).offset((page - 1) * page_size)
    ).all()

    return ApiResponse(data={
        "tables_missing": tb_total,
        "columns_missing": col_total,
        "tables": [
            {"id": t.id, "full_name": f"{t.namespace_name or t.schema_name}.{t.table_name}", "system_code": t.system_code}
            for t in tables_sample
        ],
        "columns": [
            {"id": c.id, "full_name": f"{c.namespace_name or c.schema_name}.{c.table_name}.{c.column_name}", "system_code": c.system_code}
            for c in cols_sample
        ],
        "page": page,
        "page_size": page_size,
    })


@router.post("/ai/suggest-annotations", summary="AI 生成注释草稿（占位，待 P10 AI SQL 增强阶段实现）", dependencies=[Depends(require_permission("asset.annotation"))])
def suggest_annotations(
    db: Session = Depends(get_db),
) -> ApiResponse[dict]:
    return ApiResponse(data={
        "message": "AI 注释建议功能待 P10 AI SQL 增强阶段实现，当前占位",
        "suggestions": [],
    })
