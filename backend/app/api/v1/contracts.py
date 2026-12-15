"""Versioned contract resource API; all operations require account authorization."""
from typing import Annotated

from fastapi import APIRouter, Depends, File, Path, Query, Request, Response, UploadFile, status

from app.controllers.contract_controller import ContractController
from app.core.roles import ADMIN, USER
from app.core.security import Actor, require_role
from app.dependencies import get_audit_service, get_document_service, get_orchestrator
from app.orchestration.orchestrator import Orchestrator, Submission
from app.schemas.contract import ContractAnalysisRequest, DocumentView
from app.services.analysis_service import AnalysisService
from app.services.audit_service import AuditService
from app.services.contract_service import ContractService
from app.services.document_service import DocumentService


router = APIRouter()

ContractId = Annotated[
    str, Path(pattern=r"^[a-f0-9]{32}$", description="ID returned by contract upload")
]
ContractActor = Annotated[Actor, Depends(require_role(USER, ADMIN))]


def get_contract_controller(
    request: Request,
    documents: DocumentService = Depends(get_document_service),
    audit: AuditService | None = Depends(get_audit_service),
) -> ContractController:
    return ContractController(ContractService(
        documents=documents, audit=audit,
        reviews=getattr(request.app.state, "reviews", None),
    ))


def get_contract_analysis_controller(
    documents: DocumentService = Depends(get_document_service),
    orchestrator: Orchestrator = Depends(get_orchestrator),
) -> ContractController:
    return ContractController(ContractService(
        documents=documents,
        analysis=AnalysisService(orchestrator=orchestrator, documents=documents),
    ))


@router.post("/upload", response_model=DocumentView, status_code=status.HTTP_202_ACCEPTED)
async def upload_contract(
    actor: ContractActor,
    file: UploadFile = File(...),
    controller: ContractController = Depends(get_contract_controller),
) -> DocumentView:
    """Upload a contract and begin asynchronous processing."""
    return await controller.upload_document(file=file, actor=actor)


@router.get("", response_model=list[DocumentView])
async def list_contracts(
    actor: ContractActor,
    limit: int = Query(50, ge=1, le=200),
    controller: ContractController = Depends(get_contract_controller),
) -> list[DocumentView]:
    """List contracts owned by the authenticated account."""
    return await controller.list_documents(actor=actor, limit=limit)


@router.get("/{contract_id}", response_model=DocumentView)
async def get_contract(
    contract_id: ContractId,
    actor: ContractActor,
    controller: ContractController = Depends(get_contract_controller),
) -> DocumentView:
    """Retrieve an owned contract and its processing status."""
    return await controller.get_document(document_id=contract_id, actor=actor)


@router.delete("/{contract_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def delete_contract(
    contract_id: ContractId,
    actor: ContractActor,
    controller: ContractController = Depends(get_contract_controller),
) -> Response:
    """Delete an owned contract using the existing lifecycle cleanup."""
    return await controller.delete_document(document_id=contract_id, actor=actor)


@router.post("/{contract_id}/analysis", response_model=Submission, status_code=status.HTTP_202_ACCEPTED)
async def submit_contract_analysis(
    contract_id: ContractId,
    body: ContractAnalysisRequest,
    actor: ContractActor,
    controller: ContractController = Depends(get_contract_analysis_controller),
) -> Submission:
    """Start or reuse an authorized full-analysis job for a ready contract."""
    return await controller.submit_analysis(contract_id=contract_id, body=body, actor=actor)
