from app.v16_evolution_api import STAGES, TRANSITIONS, ALLOWED_PROOF_TRANSITIONS, CONFIRMATION

def test_studio_stage_graph_is_linear_and_server_enforced():
    assert STAGES == ("review", "evidence", "draft", "approval", "ready")
    assert TRANSITIONS == {"review":"evidence", "evidence":"draft", "draft":"approval", "approval":"ready"}
    assert len(set(TRANSITIONS.values())) == len(TRANSITIONS)

def test_submission_proof_state_machine_is_terminal_where_expected():
    assert "submitted" in ALLOWED_PROOF_TRANSITIONS["attempted"]
    assert "submission_pending_verification" in ALLOWED_PROOF_TRANSITIONS["attempted"]
    assert "receipt_confirmed" not in ALLOWED_PROOF_TRANSITIONS["submitted"]
    assert ALLOWED_PROOF_TRANSITIONS["receipt_confirmed"] == set()
    assert ALLOWED_PROOF_TRANSITIONS["failed"] == set()

def test_submission_confirmation_is_explicit():
    assert CONFIRMATION == "CONFIRM SUBMISSION ATTEMPT"
