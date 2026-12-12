import asyncio
import httpx
import pytest
from app import sources
from app.source_operations import record_source_health


def test_collector_execution_error_preserves_partial_observation():
    exc=sources.CollectorExecutionError("board two failed",new_records=7,completed_units=1,failed_units=1)
    assert exc.new_records==7
    assert exc.completed_units==1
    assert exc.failed_units==1


def test_source_health_marks_partial_provider_run_without_counting_as_success():
    class Snap:
        def __init__(self,ref): self.ref=ref
        def to_dict(self): return self.ref.data
    class Ref:
        def __init__(self): self.data={}
        def get(self): return Snap(self)
        def set(self,payload,merge=True): self.data={**self.data,**payload}
    class Col:
        def __init__(self): self.ref=Ref()
        def document(self,key): return self.ref
    class DB:
        def __init__(self): self.col=Col()
        def collection(self,name): return self.col
    db=DB()
    result=record_source_health(db,"ATS",{"status":"partial_failure","new_records":7,"completed_units":1,"failed_units":1,"error":"second board timed out","observation_complete":False})
    assert result["status"]=="partial_failure"
    assert result["last_new_vacancies"]==7
    assert result["last_observation_complete"] is False
    assert result["success_count"]==0
    assert result["failure_count"]==1


def test_pinned_backend_rejects_any_private_dns_answer(monkeypatch):
    class Loop:
        async def getaddrinfo(self,*args,**kwargs):
            return [(2,1,6,"",("93.184.216.34",443)),(2,1,6,"",("127.0.0.1",443))]
    class Backend:
        async def connect_tcp(self,*args,**kwargs): raise AssertionError("must reject before connect")
        async def sleep(self,seconds): pass
    backend=sources._PublicDNSPinnedBackend.__new__(sources._PublicDNSPinnedBackend)
    backend._backend=Backend()
    monkeypatch.setattr(sources.asyncio,"get_running_loop",lambda:Loop())
    with pytest.raises(ValueError,match="non-public DNS"):
        asyncio.run(backend.connect_tcp("example.test",443))


def test_bounded_get_rejects_oversized_streamed_response():
    async def run():
        async def handler(request): return httpx.Response(200,content=b"x"*1024,request=request)
        transport=httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            with pytest.raises(ValueError,match="size limit"):
                await sources._bounded_get(client,"https://example.test",max_bytes=100)
    asyncio.run(run())


def test_pinned_transport_disables_environment_proxy_inheritance():
    transport=sources._PinnedAsyncHTTPTransport()
    assert transport._pool.__class__.__name__=="AsyncConnectionPool"
    assert isinstance(transport._pool._network_backend,sources._PublicDNSPinnedBackend)


def test_source_operations_telemetry_requires_operator_authority(monkeypatch):
    from app.shared_api import require_source_operator
    from app.firebase_runtime import Principal
    from fastapi import HTTPException
    monkeypatch.delenv("VARDINAL_OPERATOR_UIDS",raising=False)
    candidate=Principal("candidate-1",None,True,"password",{})
    with pytest.raises(HTTPException) as exc:
        require_source_operator(candidate)
    assert exc.value.status_code==403
    operator=Principal("operator-1",None,True,"password",{"roles":["operator"]})
    assert require_source_operator(operator) is operator
    monkeypatch.setenv("VARDINAL_OPERATOR_UIDS","candidate-1")
    assert require_source_operator(candidate) is candidate
