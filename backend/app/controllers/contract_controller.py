"""Contract-specific HTTP controller using the shared document lifecycle controller."""
from fastapi import HTTPException, status

from app.controllers.document_controller import DocumentController
from app.core.security import Actor
from app.guardrails.result import GuardrailBlocked
from app.orchestration.orchestrator import Submission
from app.orchestration.router import RoutingError
from app.schemas.contract import ContractAnalysisRequest
from app.services.contract_service import ContractService
from app.services.document_service import DocumentAccessError


class ContractController(DocumentController):
    """Translate contract application operations into HTTP responses."""

    def __init__(self, service: ContractService) -> None:
        super().__init__(service)
        self._contracts = service

    async def submit_analysis(
        self, *, contract_id: str, body: ContractAnalysisRequest, actor: Actor
    ) -> Submission:
        try:
            return await self._contracts.submit_analysis(
                contract_id=contract_id, body=body, actor=actor,
            )
        except DocumentAccessError as exc:
            raise self._translate_error(exc) from None
        except GuardrailBlocked as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail=exc.message,
            ) from None
        except RoutingError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc),
            ) from None
