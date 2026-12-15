"""Contract resource operations backed by the existing document and analysis services."""
from app.core.security import Actor
from app.orchestration.orchestrator import Submission
from app.orchestration.state import WorkflowRequest
from app.schemas.contract import ContractAnalysisRequest
from app.services.analysis_service import AnalysisService
from app.services.audit_service import AuditService
from app.services.document_lifecycle_service import DocumentLifecycleService, DocumentReviewCleanup
from app.services.document_service import DocumentService


class ContractService(DocumentLifecycleService):
    """Reuse the document lifecycle; coordinate contract-scoped analysis.

    A contract is an existing document record, not a second database entity.
    Ownership, readiness, audit and deduplication remain in shared services.
    """

    def __init__(
        self,
        documents: DocumentService,
        *,
        audit: AuditService | None = None,
        reviews: DocumentReviewCleanup | None = None,
        analysis: AnalysisService | None = None,
    ) -> None:
        super().__init__(documents=documents, audit=audit, reviews=reviews)
        self._analysis = analysis

    async def submit_analysis(
        self, *, contract_id: str, body: ContractAnalysisRequest, actor: Actor
    ) -> Submission:
        if self._analysis is None:
            raise RuntimeError("Contract analysis service is not configured")

        request = WorkflowRequest(
            document_id=contract_id,
            mode="full_analysis",
            jurisdiction=body.jurisdiction,
            contract_type=body.contract_type,
        )
        return await self._analysis.submit(request=request, actor=actor)
