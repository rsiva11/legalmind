"""Standard agent execution with cancellation-safe usage tracking."""

import asyncio
import logging
import time

from abc import ABC, abstractmethod
from typing import Generic, Literal, TypeVar

from opentelemetry.trace import Status, StatusCode
from pydantic import BaseModel, SerializeAsAny

from app.llm import token_manager
from app.llm.groq_client import LLMResult, chat
from app.llm.structured_output import chat_structured
from app.observability.agent_metrics import record_agent_result
from app.observability.tracing import trace_agent


logger = logging.getLogger(__name__)

InT = TypeVar("InT", bound=BaseModel)
OutT = TypeVar("OutT", bound=BaseModel)
SchemaT = TypeVar("SchemaT", bound=BaseModel)


class AgentUsage(BaseModel):
    llm_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0

    uncertain_tokens: int = 0
    unknown_usage_calls: int = 0


class AgentResult(BaseModel):
    agent: str
    status: Literal["ok", "failed"]

    output: SerializeAsAny[BaseModel] | None = None

    error_type: str | None = None
    duration_ms: int

    usage: AgentUsage


class BaseAgent(ABC, Generic[InT, OutT]):

    name: str
    description: str

    input_schema: type[InT]
    output_schema: type[OutT]

    @abstractmethod
    async def execute(
        self,
        data: InT,
    ) -> OutT:
        """Implement the specialized agent operation."""

    async def run(
        self,
        data: InT,
    ) -> AgentResult:

        started = time.perf_counter()

        agent_usage, usage_token = (
            token_manager.start_agent_tracking()
        )

        output: OutT | None = None
        error_type: str | None = None

        try:

            async with trace_agent(
                self.name
            ) as span:

                try:

                    if not isinstance(
                        data,
                        self.input_schema,
                    ):
                        raise TypeError(
                            "Invalid agent input schema"
                        )

                    output = await self.execute(
                        data
                    )

                    if not isinstance(
                        output,
                        self.output_schema,
                    ):
                        raise TypeError(
                            "Invalid agent output schema"
                        )

                except asyncio.CancelledError:

                    span.set_attribute(
                        "agent.status",
                        "cancelled",
                    )

                    span.set_attribute(
                        "error.type",
                        "CancelledError",
                    )

                    span.set_status(
                        Status(StatusCode.ERROR)
                    )

                    logger.info(
                        "Agent cancelled: agent=%s",
                        self.name,
                    )

                    raise

                except Exception as exc:

                    output = None
                    error_type = type(exc).__name__

                    span.set_attribute(
                        "error.type",
                        error_type,
                    )

                    span.set_status(
                        Status(StatusCode.ERROR)
                    )

                    logger.error(
                        "Agent failed: agent=%s type=%s",
                        self.name,
                        error_type,
                    )

                duration_ms = int(
                    (
                        time.perf_counter()
                        - started
                    ) * 1000
                )

                usage = AgentUsage(
                    llm_calls=agent_usage.calls,
                    prompt_tokens=(
                        agent_usage.prompt_tokens
                    ),
                    completion_tokens=(
                        agent_usage.completion_tokens
                    ),
                    uncertain_tokens=(
                        agent_usage.uncertain_tokens
                    ),
                    unknown_usage_calls=(
                        agent_usage.unknown_usage_calls
                    ),
                )

                status: Literal["ok", "failed"] = (
                    "failed"
                    if error_type
                    else "ok"
                )

                span.set_attribute(
                    "agent.status",
                    status,
                )

                span.set_attribute(
                    "agent.duration_ms",
                    duration_ms,
                )

                span.set_attribute(
                    "agent.llm_calls",
                    usage.llm_calls,
                )

                span.set_attribute(
                    "agent.tokens",
                    usage.prompt_tokens
                    + usage.completion_tokens,
                )

                span.set_attribute(
                    "agent.uncertain_tokens",
                    usage.uncertain_tokens,
                )

                span.set_attribute(
                    "agent.unknown_usage_calls",
                    usage.unknown_usage_calls,
                )

                if status == "ok":
                    span.set_status(
                        Status(StatusCode.OK)
                    )

                result = AgentResult(
                    agent=self.name,
                    status=status,
                    output=output,
                    error_type=error_type,
                    duration_ms=duration_ms,
                    usage=usage,
                )

        finally:

            # Always restore the task-local tracker,
            # including cancellation and tracing failures.
            token_manager.stop_agent_tracking(
                usage_token
            )

        try:
            record_agent_result(result)

        except Exception as exc:
            logger.warning(
                "Agent metrics unavailable: type=%s",
                type(exc).__name__,
            )

        logger.info(
            "Agent completed: agent=%s status=%s "
            "duration_ms=%d calls=%d tokens=%d "
            "uncertain_tokens=%d unknown_usage_calls=%d",
            self.name,
            result.status,
            result.duration_ms,
            result.usage.llm_calls,
            result.usage.prompt_tokens
            + result.usage.completion_tokens,
            result.usage.uncertain_tokens,
            result.usage.unknown_usage_calls,
        )

        return result

    async def ask(
        self,
        messages: list[dict[str, str]],
        **kwargs,
    ) -> LLMResult:

        return await chat(
            messages,
            **kwargs,
        )

    async def ask_structured(
        self,
        messages: list[dict[str, str]],
        schema: type[SchemaT],
        **kwargs,
    ) -> SchemaT:

        return await chat_structured(
            messages,
            schema,
            **kwargs,
        )
