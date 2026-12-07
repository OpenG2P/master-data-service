"""Catalogue AWE JWT helpers: list tasks and submit decisions (alongside HMAC callback)."""

import pytest
from catalogue_helpers import CHECKER, MAKER, svc, values
from openg2p_gen2_master_data.helpers import catalogue_integrations as integrations
from openg2p_gen2_master_data.schemas.g2p_catalogue import (
    CreateListPayload,
    DecideDraftPayload,
    SubmitAweTaskDecisionPayload,
    SubmitDraftPayload,
)
from openg2p_gen2_master_data.services import G2PCatalogueAweCallbackService
from openg2p_gen2_master_data.services.catalogue_common import CatalogueError

pytestmark = pytest.mark.asyncio(loop_scope="session")


def awe():
    return G2PCatalogueAweCallbackService.get_component()


def ok(resp):
    assert resp["response_header"]["response_status"] == "SUCCESS", resp["response_header"]
    return resp["response_body"]["response_payload"]


def err(resp):
    assert resp["response_header"]["response_status"] == "ERROR"
    return resp["response_header"]["response_error_code"], resp["response_header"]["response_error_message"]


async def _submit_awe_list(settings, monkeypatch, code="AWPX"):
    settings.catalogue_approval_mode = "awe"
    settings.awe_base_url = "http://awe"

    async def fake_create_request(self, token, **kw):
        return {"request_id": "awe-req-proxy-1", "status": "pending"}

    monkeypatch.setattr(integrations.CatalogueAweHelper, "create_request", fake_create_request)
    s = svc()
    await s.create_list(CreateListPayload(list_code=code, display=code.title()), MAKER)
    await s.upsert_draft_values(code, values("A"), MAKER)
    _, draft = await s.submit_draft(SubmitDraftPayload(list_code=code), MAKER)
    assert draft.approval_ref == "awe-req-proxy-1"
    return draft


async def test_list_tasks_for_request_happy_path(settings, monkeypatch):
    draft = await _submit_awe_list(settings, monkeypatch)
    tasks = {
        "items": [
            {
                "id": "task-1",
                "request_id": "awe-req-proxy-1",
                "stage_order": 1,
                "assignee": "checker",
                "status": "open",
                "created_at": "2026-10-02T00:00:00Z",
            }
        ],
        "total": 1,
        "page": 1,
        "page_size": 100,
        "pages": 1,
    }

    async def fake_list(self, token, *, request_id, page_size=100):
        assert token == "maker-token"
        assert request_id == draft.approval_ref
        return tasks

    monkeypatch.setattr(integrations.CatalogueAweHelper, "list_tasks_for_request", fake_list)
    result = await awe().list_tasks_for_request(draft.approval_ref, MAKER)
    assert result.items[0]["id"] == "task-1"


async def test_list_tasks_unknown_request_id(settings, monkeypatch):
    settings.catalogue_approval_mode = "awe"
    settings.awe_base_url = "http://awe"
    with pytest.raises(CatalogueError) as e:
        await awe().list_tasks_for_request("missing-req", MAKER)
    assert e.value.code == "G2P-CAT-404"


async def test_list_tasks_permission_mode_blocked(settings):
    settings.catalogue_approval_mode = "permission"
    with pytest.raises(CatalogueError) as e:
        await awe().list_tasks_for_request("any", MAKER)
    assert e.value.code == "G2P-CAT-409"


async def test_submit_decision_happy_path(settings, monkeypatch):
    draft = await _submit_awe_list(settings, monkeypatch, code="AWPD")

    async def fake_decide(self, token, task_id, *, action, comment=None, attachments_ref=None):
        assert token == "checker-token"
        assert task_id == "task-9"
        assert action == "approve"
        return {"id": "dec-1", "task_id": task_id, "action": action}

    monkeypatch.setattr(integrations.CatalogueAweHelper, "submit_decision", fake_decide)
    result = await awe().submit_task_decision(
        SubmitAweTaskDecisionPayload(
            task_id="task-9",
            action="approve",
            comment="ok",
            artifact_id=f"AWPD:{draft.version_no}",
            artifact_type="master_data.list_version",
            current_stage=1,
        ),
        CHECKER,
    )
    assert result.decision["id"] == "dec-1"


async def test_submit_decision_rejects_non_submitted(settings, monkeypatch):
    settings.catalogue_approval_mode = "awe"
    settings.awe_base_url = "http://awe"
    s = svc()
    await s.create_list(CreateListPayload(list_code="AWDR", display="Draft only"), MAKER)
    await s.upsert_draft_values("AWDR", values("A"), MAKER)
    with pytest.raises(CatalogueError) as e:
        await awe().submit_task_decision(
            SubmitAweTaskDecisionPayload(
                task_id="task-1",
                action="approve",
                artifact_id="AWDR:1",
                artifact_type="master_data.list_version",
                current_stage=1,
            ),
            CHECKER,
        )
    assert e.value.code == "G2P-CAT-409"


async def test_submit_decision_rejects_published(settings, monkeypatch):
    settings.catalogue_approval_mode = "permission"
    s = svc()
    await s.create_list(CreateListPayload(list_code="AWPP", display="Published"), MAKER)
    await s.upsert_draft_values("AWPP", values("A"), MAKER)
    await s.submit_draft(SubmitDraftPayload(list_code="AWPP"), MAKER)
    await s.approve_draft(DecideDraftPayload(list_code="AWPP"), CHECKER)

    settings.catalogue_approval_mode = "awe"
    settings.awe_base_url = "http://awe"
    with pytest.raises(CatalogueError) as e:
        await awe().submit_task_decision(
            SubmitAweTaskDecisionPayload(
                task_id="task-1",
                action="approve",
                artifact_id="AWPP:1",
                artifact_type="master_data.list_version",
                current_stage=1,
            ),
            CHECKER,
        )
    assert e.value.code == "G2P-CAT-409"


async def test_awe_http_envelope(settings, monkeypatch, client):
    draft = await _submit_awe_list(settings, monkeypatch, code="AWHP")

    async def fake_list(self, token, *, request_id, page_size=100):
        return {
            "items": [{"id": "t1", "request_id": request_id, "stage_order": 1, "status": "open"}],
            "total": 1,
        }

    async def fake_decide(self, token, task_id, *, action, comment=None, attachments_ref=None):
        return {"id": "d1", "task_id": task_id, "action": action}

    monkeypatch.setattr(integrations.CatalogueAweHelper, "list_tasks_for_request", fake_list)
    monkeypatch.setattr(integrations.CatalogueAweHelper, "submit_decision", fake_decide)

    listed = ok(
        await client.call("/catalogue/awe/list_tasks_for_request", {"request_id": draft.approval_ref})
    )
    assert listed["items"][0]["id"] == "t1"

    decided = ok(
        await client.call(
            "/catalogue/awe/submit_task_decision",
            {
                "task_id": "t1",
                "action": "approve",
                "artifact_id": f"AWHP:{draft.version_no}",
                "artifact_type": "master_data.list_version",
                "current_stage": 1,
            },
            user="checker",
        )
    )
    assert decided["decision"]["id"] == "d1"

    missing = err(await client.call("/catalogue/awe/list_tasks_for_request", {"request_id": "nope"}))
    assert missing[0] == "G2P-CAT-404"
