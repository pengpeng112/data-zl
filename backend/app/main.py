from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import http_exception_handler as _fastapi_http_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
import json
import logging
import hashlib
import time
import uuid
from contextlib import asynccontextmanager

from .api.v1 import admin, ai, ai_accuracy, ai_quality, auth, candidates, data_products, dict_general_api, dict_medical_api, dict_medical_import_api, dict_medical_push_api, governance, governance_ops, graph, graph_analysis, health, identity, identity_sync, lineage, metadata_changes, metrics, ops_tools, permissions, permission_requests, quality, quality_controls, quality_issues, quality_observations, quality_runs, quality_vendors, quality_notifications, queries, recipes, relation_reviews, probe, relations, systems, tables, value_domains
from .core.config import settings
from .core.db import SessionLocal
from .core.exceptions import (
    generic_exception_handler,
    sqlalchemy_exception_handler,
    validation_exception_handler,
)
from .core.logging_config import setup_logging
from .core.rate_limit import limiter
from .core.startup_check import PROD_ALLOWED_HEADERS, PROD_ALLOWED_METHODS, run_startup_check
from .models.auth import AuthUser
from .services.auth_service import decode_access_token
from slowapi.middleware import SlowAPIMiddleware

setup_logging()
logger = logging.getLogger("request")


def _should_start_scheduler(jobs) -> bool:
    """scheduler.start() 的总闸（215 E3）：任一调度开关启用或存在表驱动 job 即启动。

    必须覆盖 quality_execution_scheduler_enabled——只开质量执行调度（207 tick）
    而 asset_scheduler_jobs 为空、其余开关全关时，调度器也要启动，否则 tick
    永不运行（round-12 实锤缺陷：原条件漏掉该开关）。
    215 E5：ai_context_cache_cleanup_enabled 同理入闸（只开过期清理时也要跑）。
    """
    return bool(
        jobs
        or settings.identity_nightly_enabled
        or settings.dict_medical_push_enabled
        or settings.query_schedule_enabled
        or settings.quality_execution_scheduler_enabled
        or settings.ai_context_cache_cleanup_enabled
    )


def _start_scheduler():
    """APScheduler 定时任务启动：从 asset_scheduler_jobs 读取已定义调度。"""
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
        from apscheduler.triggers.cron import CronTrigger
        from .models.governance_ops import SchedulerJob
        db = SessionLocal()
        try:
            scheduler = BackgroundScheduler(timezone=settings.scheduler_timezone)
            jobs = db.scalars(select(SchedulerJob).where(
                SchedulerJob.trigger_mode == "scheduled",
                SchedulerJob.schedule_cron.isnot(None),
            )).all()
            for j in jobs:
                try:
                    trigger = CronTrigger.from_crontab(
                        j.schedule_cron,
                        timezone=settings.scheduler_timezone,
                    )
                except ValueError:
                    logger.error("Skipping scheduler job %s: invalid cron", j.id)
                    continue
                if j.job_type == "metadata_scan":
                    scheduler.add_job(
                        _run_metadata_collect,
                        trigger=trigger,
                        args=[j.source_code],
                        id=f"scheduler_{j.id}", replace_existing=True,
                    )
                elif j.job_type == "quality_check":
                    scheduler.add_job(
                        _run_quality_nightly,
                        trigger=trigger,
                        id=f"scheduler_{j.id}",
                        replace_existing=True,
                    )
            # Register identity nightly sync (plan 107): default OFF
            from .services.identity_nightly_scheduler import register_nightly_job
            register_nightly_job(scheduler)
            # 207 质量执行调度（默认 OFF；启用须生产配置批准）：入队到期清单运行
            # + 提升到窗 waiting_window；实际执行由 quality_worker_207.py 领取。
            if settings.quality_execution_scheduler_enabled:
                from .services.quality_execution_service import (
                    enqueue_due_scheduled_runs,
                    promote_waiting_runs,
                )

                def _quality_execution_tick() -> None:
                    from .core.db import SessionLocal as _SL
                    s = _SL()
                    try:
                        enqueue_due_scheduled_runs(s)
                        promote_waiting_runs(s)
                        s.commit()
                    except Exception:
                        s.rollback()
                        logger.exception("quality execution tick failed")
                    finally:
                        s.close()

                scheduler.add_job(
                    _quality_execution_tick, "interval", seconds=300,
                    id="quality_execution_tick", replace_existing=True,
                )

            # 126 P3: query schedules — only when APP_QUERY_SCHEDULE_ENABLED=true
            if settings.query_schedule_enabled:
                from .models.query_schedule import AssetQuerySchedule

                qjobs = db.scalars(
                    select(AssetQuerySchedule).where(AssetQuerySchedule.enabled.is_(True))
                ).all()
                for qs in qjobs:
                    try:
                        qtrigger = CronTrigger.from_crontab(
                            qs.schedule_cron or "0 3 * * *",
                            timezone=settings.scheduler_timezone,
                        )
                    except ValueError:
                        logger.error("Skipping query schedule %s: invalid cron", qs.query_code)
                        continue
                    scheduler.add_job(
                        _run_scheduled_query,
                        trigger=qtrigger,
                        args=[qs.query_code],
                        id=f"query_schedule_{qs.id}",
                        replace_existing=True,
                        max_instances=1,
                        coalesce=True,
                    )
                logger.info("Query schedules registered: %s (enabled flag on)", len(qjobs))
            else:
                logger.info("Query schedules disabled (APP_QUERY_SCHEDULE_ENABLED=false)")

            if settings.dict_medical_push_enabled:
                scheduler.add_job(
                    _run_dict_sync_worker_once,
                    trigger="interval",
                    seconds=max(2, settings.dict_medical_worker_interval_seconds),
                    id="dict_medical_outbox_worker",
                    replace_existing=True,
                    max_instances=1,
                    coalesce=True,
                )
                logger.info(
                    "Dictionary outbox worker registered: interval=%ss batch=%s",
                    settings.dict_medical_worker_interval_seconds,
                    settings.dict_medical_worker_batch_size,
                )

            # 215 E5：AI 上下文缓存/留档过期清理（默认 OFF；挂现有调度器不新造）。
            if settings.ai_context_cache_cleanup_enabled:
                scheduler.add_job(
                    _run_ai_context_cleanup_once,
                    "interval",
                    hours=max(1, settings.ai_context_cache_cleanup_interval_hours),
                    id="ai_context_cache_cleanup",
                    replace_existing=True,
                    max_instances=1,
                    coalesce=True,
                )
                logger.info(
                    "AI context cleanup registered: interval=%sh",
                    settings.ai_context_cache_cleanup_interval_hours,
                )

            if _should_start_scheduler(jobs):
                scheduler.start()
                logger.info("APScheduler started with %d scheduled jobs in %s", len(jobs), settings.scheduler_timezone)
        finally:
            db.close()
    except ImportError:
        logger.warning("apscheduler not installed, scheduling disabled")


def _run_ai_context_cleanup_once() -> None:
    """215 E5：清理过期的 AI 上下文缓存条目与留档快照（含 grace 宽限）。"""
    from .services.ai_context_cache import cleanup_expired_contexts

    db = SessionLocal()
    try:
        summary = cleanup_expired_contexts(db)
        if summary["cache_entries_deleted"] or summary["snapshots_deleted"]:
            logger.info("AI context cleanup result: %s", summary)
    except Exception as exc:
        db.rollback()
        logger.error("AI context cleanup failed: %s", type(exc).__name__)
    finally:
        db.close()


def _run_dict_sync_worker_once() -> None:
    """Process only approved dictionary outbox events."""
    from .services.dict_sync_worker import (
        EVENT_CATEGORY_DICT_PUSH,
        dispatch_dict_event,
        run_worker_once,
    )

    db = SessionLocal()
    try:
        summary = run_worker_once(
            db,
            holder="dict-medical-scheduler",
            handler=lambda event: dispatch_dict_event(db, event),
            batch_size=max(1, settings.dict_medical_worker_batch_size),
            categories=[EVENT_CATEGORY_DICT_PUSH],
        )
        if summary["claimed"] or summary["failed"] or summary["dead_letter"]:
            logger.info("Dictionary outbox worker result: %s", summary)
    except Exception as exc:
        db.rollback()
        logger.error("Dictionary outbox worker failed: %s", type(exc).__name__)
    finally:
        db.close()


def _run_scheduled_query(query_code: str) -> None:
    """126 P3: run one enabled query schedule (only if global flag on)."""
    from datetime import datetime, timezone

    from .models.query_schedule import AssetQuerySchedule
    from .services.query_runner import run_query_version

    if not settings.query_schedule_enabled:
        logger.warning("query schedule skipped (global flag off): %s", query_code)
        return
    db = SessionLocal()
    try:
        qs = db.scalar(
            select(AssetQuerySchedule).where(
                AssetQuerySchedule.query_code == query_code,
                AssetQuerySchedule.enabled.is_(True),
            )
        )
        if not qs:
            return
        result = run_query_version(
            db,
            query_code=query_code,
            source_code=qs.source_code,
            result_storage=qs.result_storage or "none",
            max_rows=qs.max_rows or 1000,
            triggered_by="query_scheduler",
        )
        qs.last_run_id = result.get("run_id")
        qs.last_status = result.get("status")
        qs.last_error = result.get("error_message")
        qs.last_run_at = datetime.now(timezone.utc)
        qs.updated_at = datetime.now(timezone.utc)
        db.commit()
        logger.info("Scheduled query %s finished: %s", query_code, result.get("status"))
    except Exception as exc:
        db.rollback()
        logger.error("Scheduled query %s failed: %s", query_code, type(exc).__name__)
        try:
            qs = db.scalar(select(AssetQuerySchedule).where(AssetQuerySchedule.query_code == query_code))
            if qs:
                qs.last_status = "failed"
                qs.last_error = type(exc).__name__
                qs.last_run_at = datetime.now(timezone.utc)
                db.commit()
        except Exception:
            db.rollback()
    finally:
        db.close()


def _run_quality_nightly():
    """L15 夜间质量：执行已启用规则，写 run/finding（只读源库 SQL 规则经 validate）。"""
    db = SessionLocal()
    from datetime import datetime, timezone
    from .models.governance_ops import SchedulerJob

    job = SchedulerJob(
        job_type="quality_check",
        source_code="platform",
        trigger_mode="scheduled",
        status="running",
        started_at=datetime.now(timezone.utc),
        total_processed=0,
        total_changes=0,
    )
    try:
        db.add(job)
        db.commit()
        from .api.v1.quality import run_quality_check_core

        result = run_quality_check_core(db, triggered_by="nightly_scheduler", include_sql=False)
        # 207 F04：常态执行结束自动送入台账（open findings → FAIL 观测归并），
        # 不再依赖人工重跑种子脚本；历史精度如实标注 latest_snapshot。
        try:
            from .services.quality_governance_adapters import sync_quality_findings
            sync_quality_findings(db, actor="nightly:quality_check")
            db.commit()
        except Exception as sync_exc:  # 摄取失败不影响主检查结果
            db.rollback()
            logger.error("Nightly quality findings sync failed: %s", type(sync_exc).__name__)
        job.status = "success"
        job.finished_at = datetime.now(timezone.utc)
        job.total_processed = result.get("total_rules", 0)
        job.total_changes = result.get("total_findings", 0)
        job.result_ref = str(result)
        db.commit()
        logger.info("Nightly quality check completed: %s", result)
    except Exception as e:
        from .services.data_masking import sanitize_text

        db.rollback()
        job.status = "failed"
        job.finished_at = datetime.now(timezone.utc)
        # 111 S6 / 123 R3：审计字段只保留脱敏摘要，禁止原文 str(exc)。
        job.error_message = sanitize_text(f"{type(e).__name__}: {e}", limit=500)
        db.add(job)
        db.commit()
        logger.error("Nightly quality check failed: %s", type(e).__name__)
    finally:
        db.close()


def _run_metadata_collect(source_code: str):
    """Run the same collector used by the manual metadata endpoint."""
    db = SessionLocal()
    from datetime import datetime, timezone
    from .models.governance_ops import SchedulerJob
    job = SchedulerJob(
        job_type="metadata_scan", source_code=source_code, trigger_mode="scheduled",
        status="running", started_at=datetime.now(timezone.utc), total_processed=0, total_changes=0,
    )
    try:
        db.add(job)
        db.commit()
        from .api.v1.metadata_changes import _collect_metadata_snapshot
        result = _collect_metadata_snapshot(
            source_code,
            f"scheduled {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')}",
            db,
        )
        job.status = "success"
        job.finished_at = datetime.now(timezone.utc)
        job.total_processed = result.get("table_count", 0)
        job.result_ref = str(result)
        db.commit()
        logger.info("Scheduled metadata scan completed for %s", source_code)
    except Exception as e:
        from .services.data_masking import sanitize_text

        db.rollback()
        job.status = "failed"
        job.finished_at = datetime.now(timezone.utc)
        job.error_message = sanitize_text(f"{type(e).__name__}: {e}", limit=500)
        db.add(job)
        db.commit()
        logger.error("Scheduled metadata scan failed for %s: %s", source_code, type(e).__name__)
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 111号 S4：production 配置失败关闭——启动前校验，不满足即拒绝启动。
    # 生产/非生产都调用，函数内部仅 APP_ENV=production 强制校验。
    run_startup_check()
    # 108号 P0-02：启动输出脱敏版本号（不含任何秘密）
    logger.info(
        "platform start build_id=%s git_sha=%s frontend_build_id=%s",
        settings.build_id or "dev-local",
        settings.git_sha or "-",
        settings.frontend_build_id or "-",
    )
    _start_scheduler()
    yield


# QA ST-021：production 关闭交互式文档与 openapi schema（防 431 端点结构对外枚举）。
_prod_env = (settings.env or "").strip().lower() in ("prod", "production")
app = FastAPI(
    title="医院数据资产平台 API",
    version="0.2.0",
    lifespan=lifespan,
    docs_url=None if _prod_env else "/docs",
    redoc_url=None if _prod_env else "/redoc",
    openapi_url=None if _prod_env else "/openapi.json",
)

is_production = (settings.env or "").strip().lower() == "production"

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    # 111号 S4：production 收敛 methods/headers 到最小集合（不写成通配）。
    allow_methods=list(PROD_ALLOWED_METHODS) if is_production else ["*"],
    allow_headers=list(PROD_ALLOWED_HEADERS) if is_production else ["*"],
)

app.state.limiter = limiter
app.add_middleware(SlowAPIMiddleware)


def _rate_limit_envelope_handler(request: Request, exc: Exception) -> JSONResponse:
    # DEF-09（194）：限流响应统一 {code,message,data} 信封；保留 429 状态、
    # Retry-After/限流头（exc.headers）与 detail/error 兼容字段。
    message = "请求过于频繁，请稍后再试"
    detail = getattr(exc, "detail", None) or message
    headers = getattr(exc, "headers", None) or {}
    return JSONResponse(
        status_code=429,
        content={
            "code": 429,
            "message": detail if isinstance(detail, str) else message,
            "data": None,
            "detail": detail if isinstance(detail, str) else message,
        },
        headers=headers,
    )


app.add_exception_handler(429, _rate_limit_envelope_handler)

PUBLIC_PREFIXES = ("/health", "/docs", "/openapi", "/redoc", "/api/v1/health", "/api/v1/public")
PUBLIC_EXACT = {
    "/",
    "/api/v1/ai/tools",
    "/api/v1/auth/login",
    "/api/v1/auth/refresh",
    # pure-admin 动态路由占位：本平台菜单用前端静态 modules，返回空数组
    "/get-async-routes",
}

# 管理写接口 / 高权限模块：默认拒绝，必须显式拥有角色（L9）
# graph/lineage/candidates/tables/systems 等只读资产浏览仅需有效 Token。
ROLE_REQUIRED: dict[str, list[str]] = {
    "ops": ["ops_admin", "platform_admin"],
    "identity": ["identity_admin", "platform_admin"],
    "permissions": ["identity_admin", "platform_admin"],
    # 200 R03：dict-medical 已整体移交端点级细粒度门禁（见
    # FINE_GRAINED_Rbac_PREFIXES_174），粗前缀条目移除；dictionaries 为
    # 通用字典模块，与 dict-medical 无关，维持原粗门禁。
    "dictionaries": ["platform_admin", "dict_admin"],
    "govern": ["platform_admin", "approver"],
    "admin": ["platform_admin"],
    "quality": ["quality_admin", "platform_admin"],
    "relations": ["platform_admin", "approver"],
    "recipes": ["asset_editor", "platform_admin"],
    "ai": ["platform_admin", "quality_admin"],
    "auth": ["platform_admin", "identity_admin"],
}

ROLE_PATH_MAP: dict[str, str] = {
    "ops": "/api/v1/ops",
    "identity": "/api/v1/identity",
    "permissions": "/api/v1/permissions",
    "dictionaries": "/api/v1/dictionaries",
    "govern": "/api/v1/govern",
    "admin": "/api/v1/admin",
    "quality": "/api/v1/quality",
    "relations": "/api/v1/relations",
    "recipes": "/api/v1/recipes",
    "ai": "/api/v1/ai",
    # 本地账号管理与登录审计（login/refresh/me/logout/change-password 另见白名单）
    "auth": "/api/v1/auth",
}

# 已认证即可访问的自服务端点（不要求 admin 角色）
AUTH_SELF_SERVICE_EXACT = {
    "/api/v1/auth/me",
    "/api/v1/auth/logout",
    "/api/v1/auth/change-password",
    "/api/v1/permissions/me",
}


def _check_token(db, token: str) -> tuple[bool, str | None, object | None]:
    """Validate opaque API key. Returns (ok, error, key_row)."""
    from .models.governance import ApiKey
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    key = db.scalar(
        select(ApiKey).where(
            ApiKey.enabled.is_(True),
            (ApiKey.token_hash == token_hash) | (ApiKey.token == token),
        )
    )
    if not key:
        return False, "无效或已禁用的 API Token", None
    from datetime import datetime, timezone
    if hasattr(ApiKey, "expires_at") and key.expires_at and datetime.now(timezone.utc) > key.expires_at:
        return False, "API Token 已过期", None
    # Remove a legacy plaintext token after it has been authenticated once.
    if not key.token_hash:
        key.token_hash = token_hash
        key.token = None
        db.commit()
        return True, None, key
    # QA ST-032：last_used_at 写节流——5 分钟内重复请求不再逐次 commit（写放大）。
    now_utc = datetime.now(timezone.utc)
    if key.last_used_at is None or (now_utc - key.last_used_at).total_seconds() > 300:
        key.last_used_at = now_utc
        db.commit()
    return True, None, key


def _lookup_roles(db, user_identifier: str | None) -> list[str]:
    """Return roles for a bound user; unbound credentials have no elevated permissions."""
    if not user_identifier:
        return []
    from .core.security import _effective_role_codes
    return sorted(_effective_role_codes(db, user_identifier))


def _resolve_jwt_roles(db, jwt_payload: dict) -> list[str]:
    """Resolve request roles, treating JWT roles only as an unbound display cache."""
    user_identifier = jwt_payload.get("user_identifier") or jwt_payload.get("username")
    if user_identifier:
        return _lookup_roles(db, user_identifier)
    return list(jwt_payload.get("roles") or [])


# 174 S4 + 200 R03：端点级细粒度 RBAC 接管的 URL 前缀。每个路由显式
# require_permission（缺码会被 security_audit 静态扫描抓出），因此豁免对应
# 粗前缀角色门禁——自定义角色（如"字典审核员"持 dict.medical.* 细码）不再
# 被 dict_admin/platform_admin 前缀误拦。
FINE_GRAINED_Rbac_PREFIXES_174 = (
    "/api/v1/quality-issues",
    "/api/v1/quality-controls",
    "/api/v1/quality-observations",
    # 207：三个新路由族逐条挂 quality.run/vendor/notification 权限码
    "/api/v1/quality-runs",
    "/api/v1/quality-vendors",
    "/api/v1/quality-notifications",
    # 200 R03：dict-medical 全部路由已逐条挂 dict.medical.* 端点权限码。
    "/api/v1/dict-medical",
)

# 195 缺陷1（AI 上下文可达性）：下列 /api/v1/ai 路由已逐条挂
# require_permission("ai.context.read")（路由级依赖自保护），粗前缀角色门禁
# （ai: platform_admin/quality_admin）对它们只是冗余的第二层，却把仅持
# ai.context.read 的合法角色（ai_user、自定义协作角色）整体拦在门外。
# 精确放行这批自带端点权限码的路径；其余 /api/v1/ai* 路由（含
# /api/v1/ai-accuracy 与未挂码的 sessions/tool-calls/drafts 等）仍走粗门禁。
# /api/v1/ai/context/ 为前缀（GET /context/{context_id} 带路径参数），该前缀
# 下仅有 resolve（POST）与 {context_id}（GET）两条，均已挂码。
FINE_GRAINED_RBAC_EXACT_195 = {
    "/api/v1/ai/propose-sql",
    "/api/v1/ai/export-context",
    "/api/v1/ai/system-context",
    "/api/v1/ai/ai-sql/generate",
    "/api/v1/ai/ai-sql/history",
    "/api/v1/ai/tool-execute",
}
FINE_GRAINED_RBAC_PREFIXES_195 = ("/api/v1/ai/context/",)


def _enforce_rbac(path: str, method: str, token_roles: list[str]) -> str | None:
    """
    L9: 高权限 URL 前缀默认拒绝；未绑定角色的 Token 不得访问管理写模块。
    写方法（POST/PUT/PATCH/DELETE）在受控前缀上同样默认拒绝。
    """
    if path in AUTH_SELF_SERVICE_EXACT:
        return None
    if path in {"/api/v1/auth/login", "/api/v1/auth/refresh", "/get-async-routes"}:
        return None
    if any(path.startswith(p) for p in FINE_GRAINED_Rbac_PREFIXES_174):
        return None  # 174：端点级细粒度权限接管（见上方注释）
    if path in FINE_GRAINED_RBAC_EXACT_195 or any(
        path.startswith(p) for p in FINE_GRAINED_RBAC_PREFIXES_195
    ):
        return None  # 195：路由级 ai.context.read 已自保护（见上方注释）

    method_u = (method or "GET").upper()
    for role_key, url_prefix in ROLE_PATH_MAP.items():
        if not path.startswith(url_prefix):
            continue
        if role_key == "auth" and path in AUTH_SELF_SERVICE_EXACT:
            return None
        required_roles = ROLE_REQUIRED[role_key]
        # 生产强制绑定：无角色一律拒绝
        if settings.rbac_require_bound_token and not token_roles:
            return "权限不足：Token 未绑定用户角色"
        # 默认拒绝：高权限模块必须命中角色
        if not any(r in token_roles for r in required_roles):
            return "权限不足"
        break

    # 额外：对只读资产前缀的写操作，要求至少绑定任意业务角色或 platform_admin
    write_methods = {"POST", "PUT", "PATCH", "DELETE"}
    readonly_prefixes = (
        "/api/v1/tables",
        "/api/v1/graph",
        "/api/v1/lineage",
        "/api/v1/candidates",
        "/api/v1/summary",
        "/api/v1/dashboard/summary",
        "/api/v1/columns",
    )
    if method_u in write_methods and any(path.startswith(p) for p in readonly_prefixes):
        if not token_roles:
            return "权限不足：写操作需要绑定角色"
    return None


@app.middleware("http")
async def auth_and_logging_middleware(request: Request, call_next):
    # 111 S6：为每个请求生成关联 ID，供异常响应对账（request_id）。
    request.state.request_id = uuid.uuid4().hex
    start = time.perf_counter()
    path = request.url.path.rstrip("/") or "/"

    is_public = path in PUBLIC_EXACT or any(path.startswith(p) for p in PUBLIC_PREFIXES)

    if not is_public:
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            return JSONResponse(status_code=401, content={"code": 401, "message": "缺少 Authorization: Bearer <token>", "data": None})

        token = auth_header[7:]
        db = SessionLocal()
        try:
            # 双凭证：先尝试 JWT（人类登录），失败再回退 ApiKey（机器/部署）
            jwt_payload = decode_access_token(token)
            if jwt_payload:
                request.state.auth_via = "jwt"
                token_roles = list(jwt_payload.get("roles") or [])
                # 200 R05：以 JWT 稳定 sub=AuthUser.id 定位本地账号并核对状态，
                # 修复"无绑定账号登录成功但受保护请求按 user_identifier 查不到
                # 账号"；不再以用户名回退绕过账号状态检查。
                auth_user = None
                sub = jwt_payload.get("sub")
                if sub:
                    try:
                        auth_user = db.scalar(
                            select(AuthUser).where(AuthUser.id == int(sub))
                        )
                    except (TypeError, ValueError):
                        auth_user = None
                jwt_identifier = jwt_payload.get("user_identifier") or jwt_payload.get("username")
                if auth_user is None and jwt_identifier:
                    auth_user = db.scalar(
                        select(AuthUser).where(AuthUser.user_identifier == jwt_identifier)
                    )
                if auth_user is None or not auth_user.enabled:
                    db.close()
                    return JSONResponse(
                        status_code=401,
                        content={
                            "code": 401,
                            "message": "账号已禁用或不存在，请重新登录",
                            "data": None,
                            "request_id": request.state.request_id,
                        },
                    )
                # 绑定一致性：换绑后旧 token 携带的 user_identifier 与账号当前
                # 绑定不一致 → 旧 access token 立即失效（R05/T34）。
                if (
                    auth_user.user_identifier
                    and jwt_payload.get("user_identifier")
                    and jwt_payload.get("user_identifier") != auth_user.user_identifier
                ):
                    db.close()
                    return JSONResponse(
                        status_code=401,
                        content={
                            "code": 401,
                            "message": "账号绑定已变更，请重新登录",
                            "data": None,
                            "request_id": request.state.request_id,
                        },
                    )
                if auth_user.must_change_password and path not in AUTH_SELF_SERVICE_EXACT:
                    db.close()
                    return JSONResponse(
                        status_code=403,
                        content={
                            "code": 403,
                            "message": "首次登录必须先修改密码",
                            "data": {"must_change_password": True},
                            "detail": "首次登录必须先修改密码",
                            "request_id": request.state.request_id,
                        },
                    )
                current_identifier = auth_user.user_identifier or auth_user.username
                request.state.user_identifier = current_identifier
                request.state.auth_user_id = str(auth_user.id)
                # 可信用户的实时角色是唯一授权来源。即使数据库返回空列表，
                # 也必须覆盖 JWT 缓存，确保撤权立即生效；查询异常由外层失败关闭。
                token_roles = _resolve_jwt_roles(db, {
                    "user_identifier": current_identifier,
                    "username": auth_user.username,
                })
                request.state.roles = token_roles
            else:
                ok, err, key = _check_token(db, token)
                if not ok:
                    db.close()
                    return JSONResponse(status_code=403, content={
                        "code": 403, "message": err, "data": None,
                        "detail": err,  # DEF-01 统一信封：detail 兼容镜像
                        "request_id": request.state.request_id,
                    })
                request.state.user_identifier = key.user_identifier if key else None
                request.state.auth_via = "api_key"
                token_roles = _lookup_roles(db, request.state.user_identifier)
                request.state.roles = token_roles

            rbac_err = _enforce_rbac(path, request.method, token_roles)
            if rbac_err:
                db.close()
                return JSONResponse(status_code=403, content={
                    "code": 403, "message": rbac_err, "data": None,
                    "detail": rbac_err,  # DEF-01 统一信封：detail 兼容镜像
                    "request_id": request.state.request_id,
                })
            db.close()
        except Exception:
            db.close()
            # 111 S6：异常细节只进服务端日志并关联 request_id，不泄漏 str(exc)。
            logger.exception(
                "auth_error request_id=%s %s %s",
                getattr(request.state, "request_id", ""),
                request.method,
                path,
            )
            return JSONResponse(status_code=500, content={
                "code": 500, "message": "服务异常，请联系管理员", "data": None,
                "request_id": getattr(request.state, "request_id", ""),
            })

    try:
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        # 215 E9：成功访问日志贯穿 request_id（与异常信封同一关联口径）
        logger.info(
            "%s %s %d %.2fms request_id=%s",
            request.method, request.url.path, response.status_code, duration_ms,
            getattr(request.state, "request_id", ""),
        )
        return response
    except Exception:
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        logger.error(
            "%s %s 500 %.2fms request_id=%s",
            request.method, request.url.path, duration_ms,
            getattr(request.state, "request_id", ""),
        )
        raise


app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(SQLAlchemyError, sqlalchemy_exception_handler)
app.add_exception_handler(Exception, generic_exception_handler)


@app.exception_handler(StarletteHTTPException)
async def unified_403_envelope_handler(request: Request, exc: StarletteHTTPException):
    """DEF-01 / 214 E-A2：全站 403 统一信封。

    契约见 开发起步包/output_r214/DEF-01_兼容性清单.md §4：
    {code:403, message:"权限不足"(权限拒绝族)/原文, data:{"resource_code"}|null,
     detail:旧文案镜像, request_id}。仅重塑 403，其余状态委托 FastAPI 默认形状。
    """
    if exc.status_code != 403:
        return await _fastapi_http_exception_handler(request, exc)
    resource_code = getattr(exc, "resource_code", None)
    if resource_code is not None:
        message = "权限不足"
        data: object = {"resource_code": resource_code}
        detail = getattr(exc, "legacy_detail", None) or f"缺少权限: {resource_code}"
    elif isinstance(exc.detail, str) and exc.detail:
        message = exc.detail
        data = None
        detail = exc.detail
    else:
        message = "权限不足"
        data = None
        detail = json.dumps(exc.detail, ensure_ascii=False) if exc.detail is not None else "权限不足"
    return JSONResponse(
        status_code=403,
        content={
            "code": 403,
            "message": message,
            "data": data,
            "detail": detail,
            "request_id": getattr(request.state, "request_id", ""),
        },
        headers=getattr(exc, "headers", None),
    )

app.include_router(auth.router)
app.include_router(graph.router)
app.include_router(graph_analysis.router)
app.include_router(health.router)
app.include_router(tables.router)
app.include_router(relations.router)
app.include_router(relation_reviews.router)
app.include_router(lineage.router)
app.include_router(candidates.router)
app.include_router(quality.router)
app.include_router(ai_quality.router)
app.include_router(queries.router)
app.include_router(metrics.router)
app.include_router(data_products.router)
app.include_router(ai.router)
app.include_router(ai_accuracy.router)
from .api.v1 import datasets as datasets_api  # noqa: E402
app.include_router(datasets_api.router)
app.include_router(admin.router)
app.include_router(governance.router)
app.include_router(governance_ops.router)
app.include_router(metadata_changes.router)
app.include_router(ops_tools.router)
app.include_router(permissions.router)
app.include_router(permission_requests.router)
app.include_router(identity.router)
app.include_router(identity_sync.router)
app.include_router(dict_general_api.router)
app.include_router(dict_medical_api.router)
app.include_router(dict_medical_import_api.router)
app.include_router(dict_medical_push_api.router)
app.include_router(systems.router)
app.include_router(recipes.router)
# 149 P1b: 字段值域知识库（独立路由模块，不塞 tables.py）
app.include_router(value_domains.router)
app.include_router(probe.router)
# 174 S5: 数据质量主动治理台账（Control/Observation/Issue 三前缀）
app.include_router(quality_controls.router)
app.include_router(quality_observations.router)
app.include_router(quality_issues.router)
app.include_router(quality_runs.router)
app.include_router(quality_vendors.router)
app.include_router(quality_notifications.router)

# 224 B1（S121 安全化）：三甲监控路由防御式条件挂载。本地仓库/部分分支没有
# app/api/sanjia_monitor.py 时 ImportError 优雅跳过（check_openapi_drift 与
# 单测保持原基线）；部署到 8.83 且 apply_overlay.sh 注入该模块后自动挂载，
# 并把 /api/sanjia-monitor 加入公开前缀（匿名可读，与 S121 overlay 版一致）。
# 中间件按请求读模块级 PUBLIC_PREFIXES（main.py auth middleware L621 附近），
# 此处重赋值在任一请求到来前完成，时序安全。
try:
    from .api import sanjia_monitor as sanjia_monitor_api  # noqa: E402
except ImportError:
    sanjia_monitor_api = None  # type: ignore[assignment]
if sanjia_monitor_api is not None:
    PUBLIC_PREFIXES = (*PUBLIC_PREFIXES, "/api/sanjia-monitor")
    app.include_router(sanjia_monitor_api.router)

@app.get("/", summary="根")
def root() -> dict[str, str]:
    return {"name": "data-asset-platform", "docs": "/docs"}


@app.get("/get-async-routes", summary="前端动态路由占位（返回空，使用静态菜单）")
def get_async_routes() -> dict:
    """兼容 pure-admin 模板；本平台不从后端下发动态菜单。"""
    return {"success": True, "data": []}
