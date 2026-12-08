import logging
from datetime import datetime
from typing import Any, Awaitable, Callable, Iterable, Type

from fastapi import Request
from fastapi.responses import Response
from iam_core.user_auth.decorators import require_permissions
from openg2p_fastapi_common.controller import BaseController
from openg2p_fastapi_common.schemas import G2PResponseHeader, G2PResponseStatus
from pydantic import BaseModel

from ..config import Settings
from ..helpers.catalogue_integrations import AweWebhookSignatureError
from ..schemas.g2p_catalogue import (
    AweWebhookResponse,
    CatalogueRequest,
    CatalogueResponse,
    CatalogueResponseBody,
    ListAweTasksPayload,
    ListAweTasksResponsePayload,
    SubmitAweTaskDecisionPayload,
    SubmitAweTaskDecisionResponsePayload,
)
from ..services import G2PCatalogueAweCallbackService
from ..services.catalogue_common import CatalogueError, actor_from_request

_config = Settings.get_config()
_logger = logging.getLogger(_config.logging_default_logger_name)

TAG_AWE = "/catalogue — AWE"
READ = frozenset()


class G2PCatalogueAweController(BaseController):
    """Catalogue ↔ AWE: HMAC callback and JWT task list / decision proxies (list + geo)."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.router.prefix = "/catalogue/awe"
        self.router.tags = [TAG_AWE]
        self.awe = G2PCatalogueAweCallbackService.get_component()
        self._register_routes()

    @staticmethod
    def _header(req, status: G2PResponseStatus, code: str = "", message: str = "") -> G2PResponseHeader:
        request_id = req.request_header.request_id if req is not None and req.request_header else ""
        return G2PResponseHeader(
            request_id=request_id,
            response_status=status,
            response_error_code=code,
            response_error_message=message,
            response_timestamp=datetime.now(),
        )

    def _route(
        self,
        path: str,
        payload_model: Type[BaseModel],
        result_model: Type[BaseModel],
        handler: Callable[[Request, Any, Any], Awaitable[Any]],
        *,
        permissions: Iterable[str],
        summary: str,
        description: str,
    ) -> None:
        request_model = CatalogueRequest[payload_model]
        response_model = CatalogueResponse[result_model]
        body_model = CatalogueResponseBody[result_model]
        header = self._header

        async def endpoint(http_request: Request, catalogue_request: request_model):
            try:
                payload = catalogue_request.request_body.request_payload
                result = await handler(http_request, catalogue_request, payload)
                if isinstance(result, Response):
                    return result
                return response_model(
                    response_header=header(catalogue_request, G2PResponseStatus.SUCCESS),
                    response_body=body_model(response_payload=result, pagination_response=None),
                )
            except Exception as exc:  # noqa: BLE001
                if isinstance(exc, CatalogueError):
                    _logger.info("%s: %s %s", path, exc.code, exc.message)
                    code, message = exc.code, exc.message
                elif hasattr(exc, "code") and hasattr(exc, "message"):
                    code, message = str(exc.code), exc.message
                else:
                    _logger.error("%s failed: %s", path, exc, exc_info=True)
                    code, message = "G2P-CAT-500", str(exc)
                return response_model(
                    response_header=header(catalogue_request, G2PResponseStatus.ERROR, code, message),
                    response_body=body_model(response_payload=None),
                )

        endpoint.__name__ = path.strip("/").replace("/", "_")
        endpoint.__qualname__ = f"G2PCatalogueAweController.{endpoint.__name__}"
        require_permissions(set(permissions))(endpoint)
        perms = sorted(permissions)
        description += (
            "\n\nPermission: " + ", ".join(f"`{p}`" for p in perms)
            if perms
            else "\n\nPermission: any authenticated caller."
        )
        self.router.add_api_route(
            path,
            endpoint,
            methods=["POST"],
            responses={200: {"model": response_model}},
            tags=[TAG_AWE],
            summary=summary,
            description=description,
        )

    def _register_routes(self) -> None:
        r = self._route
        A = self.awe

        async def list_tasks_for_request(req, body, p):
            return await A.list_tasks_for_request(p.request_id, actor_from_request(req))

        async def submit_task_decision(req, body, p):
            return await A.submit_task_decision(p, actor_from_request(req))

        r(
            "/list_tasks_for_request",
            ListAweTasksPayload,
            ListAweTasksResponsePayload,
            list_tasks_for_request,
            permissions=READ,
            summary="List AWE tasks for a catalogue approval request",
            description=(
                "``request_id`` must be ``approval_ref`` on a list or geo version (open or closed). "
                "Forwards to AWE with the caller's bearer token so stages remain visible after publish."
            ),
        )
        r(
            "/submit_task_decision",
            SubmitAweTaskDecisionPayload,
            SubmitAweTaskDecisionResponsePayload,
            submit_task_decision,
            permissions=READ,
            summary="Submit an AWE task decision for a catalogue draft",
            description=(
                "Forwards to AWE ``POST /v1/awe/tasks/{task_id}/decision`` after checking the "
                "catalogue artifact is still SUBMITTED. "
                "``artifact_type`` is ``master_data.list_version`` or ``master_data.geo_version``. "
                "AWE enforces assignee."
            ),
        )
        self.router.add_api_route(
            "/callback",
            self.awe_callback,
            methods=["POST"],
            response_model=AweWebhookResponse,
            tags=[TAG_AWE],
            summary="AWE decision callback",
            description=(
                "Called by the Approval Workflow Engine (awe mode). Authenticated by HMAC, not JWT: "
                '`X-Approval-Signature: sha256=HMAC_SHA256(secret, "<X-Approval-Timestamp>." + body)`, '
                "with `X-Approval-Timestamp` (unix seconds) and `X-Approval-Event-Id`. Body: AWE WebhookEvent "
                "(`event_id, event_type, request_id, artifact_type, artifact_id, status, stage_order, actor, "
                "occurred_at`). `request_approved` publishes the submitted version "
                "(artifact `master_data.list_version` `<list_id>:<version_no>`, or `master_data.geo_version` "
                "`geography:<version_no>`); `request_rejected` / `request_cancelled` reject it. Idempotent on "
                "event_id. 401 on a bad signature, 422 when the event cannot be applied."
            ),
        )

    async def awe_callback(self, request: Request):
        raw = await request.body()
        try:
            result = await self.awe.handle(
                raw_body=raw,
                signature_header=request.headers.get("X-Approval-Signature"),
                timestamp_header=request.headers.get("X-Approval-Timestamp"),
                header_event_id=request.headers.get("X-Approval-Event-Id"),
            )
            return AweWebhookResponse(**result)
        except AweWebhookSignatureError as exc:
            _logger.warning("AWE callback signature rejected: %s", exc)
            return Response(
                content='{"detail":"invalid signature"}', status_code=401, media_type="application/json"
            )
        except CatalogueError as exc:
            _logger.error("AWE callback could not be applied: %s", exc.message)
            return Response(
                content='{"detail":"webhook processing failed"}',
                status_code=422,
                media_type="application/json",
            )
        except Exception:
            _logger.exception("Unexpected error handling the AWE callback")
            return Response(
                content='{"detail":"internal error"}', status_code=500, media_type="application/json"
            )
