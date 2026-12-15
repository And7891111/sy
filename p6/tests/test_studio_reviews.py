from types import SimpleNamespace
import io
import json

import pytest

from p6.studio_reviews import StudioReviews
from p6.store import P6Store
from p6.api import make_handler


BRIEF={"project_name":"校园笔记","brief_id":"BRIEF-TEST","goal":"学习笔记查询",
       "requirements":[{"requirement_id":"REQ-001","title":"笔记查询",
       "acceptance_id":"AC-001","acceptance_criteria":"查询显示匹配笔记"}]}


class FixtureClient:
    mode="real"
    config=SimpleNamespace(model="test-fixture")
    def call_json(self,role,prompt,**kwargs):
        assert role=="product"
        assert "REQ-001" in prompt
        assert "Never provide attack instructions" in kwargs["system"]
        response=SimpleNamespace(call_id="CALL-TEST",record=SimpleNamespace(request_ref="req",response_ref="res"),
                                 finish_reason="stop",usage={"total_tokens":20})
        return response,{"summary":"检查需求","findings":[{"requirement_id":"REQ-001","issue":"补充边界","suggestion":"定义空结果"}],"next_steps":["人工确认"]}


def test_review_records_and_decisions(tmp_path):
    path=tmp_path/"studio.sqlite"
    service=StudioReviews(path,FixtureClient)
    record=service.review({"role":"product","brief":BRIEF})
    assert record["status"]=="SUCCEEDED"
    assert record["usage"]["total_tokens"]==20
    assert record["input"]["requirements"][0]["requirement_id"]=="REQ-001"
    reopened=StudioReviews(path,FixtureClient)
    assert reopened.list()[0]["review_id"]==record["review_id"]
    assert reopened.decide(record["review_id"],"ACCEPTED")["decision"]=="ACCEPTED"
    with pytest.raises(ValueError):
        reopened.decide(record["review_id"],"REJECTED")


def test_failed_call_retains_safe_error(tmp_path):
    class Failed(FixtureClient):
        def call_json(self,*a,**kw):
            raise RuntimeError("secret-provider-body")
    service=StudioReviews(tmp_path/"failed.sqlite",Failed)
    record=service.review({"role":"product","brief":BRIEF})
    assert record["status"]=="FAILED"
    assert "secret-provider-body" not in record["error"]
    assert service.list()[0]["status"]=="FAILED"


def test_missing_model_and_unknown_role_blocked(tmp_path):
    class Unconfigured(FixtureClient):
        mode="mock"
    service=StudioReviews(tmp_path/"unconfigured.sqlite",Unconfigured)
    with pytest.raises(ValueError,match="LLM_API_KEY"):
        service.review({"role":"product","brief":BRIEF})
    with pytest.raises(ValueError,match="Invalid review role"):
        service.review({"role":"developer","brief":BRIEF})
    assert service.list()==[]


def test_http_handlers_without_network(tmp_path,monkeypatch):
    monkeypatch.delenv("P6_API_TOKEN",raising=False)
    monkeypatch.setattr("p6.api.StudioReviews",lambda path:StudioReviews(path,FixtureClient))
    store=P6Store(tmp_path/"routes.sqlite")
    cls=make_handler(store)
    def request(method,path,body=None):
        handler=cls.__new__(cls)
        handler.path=path
        raw=json.dumps(body or {}).encode()
        handler.headers={"Content-Length":str(len(raw)),"Content-Type":"application/json"}
        handler.rfile=io.BytesIO(raw)
        result=[]
        handler._send_json=lambda status,value:result.append((status,value))
        getattr(handler,"do_"+method)()
        return result[0]
    status,payload=request("POST","/api/studio/review",{"role":"product","brief":BRIEF})
    assert status==200 and payload["review"]["status"]=="SUCCEEDED"
    rid=payload["review"]["review_id"]
    assert request("GET","/api/studio/reviews")[1]["reviews"][0]["review_id"]==rid
    assert request("GET","/api/studio/reviews/"+rid)[1]["review"]["input"]["brief_id"]=="BRIEF-TEST"
    assert request("POST","/api/studio/reviews/"+rid+"/decision",{"decision":"ACCEPTED"})[1]["review"]["decision"]=="ACCEPTED"
    store.close()
