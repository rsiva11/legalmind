from fastapi import Request


def get_orchestrator(request: Request):
    return request.app.state.orchestrator


def get_review_service(request: Request):
    return request.app.state.reviews


def get_approval_service(request: Request):
    return request.app.state.approvals


def get_job_store(request: Request):
    return request.app.state.job_store


def get_document_service(request: Request):
    return request.app.state.documents

def get_auth_service(request: Request):
    return request.app.state.auth

def get_escalation_service(request: Request):
    return request.app.state.escalations

def get_audit_service(request: Request):
    return getattr(request.app.state, "audit", None)