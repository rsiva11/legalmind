"""Deterministic lifecycle, date-window and concurrency regression checks."""
import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from app.llm.rate_limiter import TokenRateLimiter, RequestTooLarge
from app.orchestration.router import route
from app.orchestration.state import WorkflowRequest, WorkflowState
from app.orchestration.task_manager import TaskManager
from app.utils.date_window import get_date_window, date_window_query


class Store:
    def __init__(self):
        self.docs, self.history = {}, []

    async def save(self, job_id, doc):
        self.docs[job_id] = json.loads(json.dumps(doc))
        self.history.append((job_id,doc['status'],doc.get('initiator_id')))

    async def get(self, job_id):
        return json.loads(json.dumps(self.docs[job_id])) if job_id in self.docs else None

    async def create_or_get_active(self, job_id, doc):
        for existing, record in self.docs.items():
            if record.get('active_dedupe_key') == doc['active_dedupe_key'] and record['status'] in ('queued','running'):
                return existing,False
        await self.save(job_id,doc)
        return job_id,True

    async def fail_orphans(self, finished_at):
        count = 0
        for doc in self.docs.values():
            if doc['status'] in ('queued','running'):
                doc.update(status='failed',failed_step='server_restarted',finished_at=finished_at,active_dedupe_key=None)
                count += 1
        return count


def state():
    req = WorkflowRequest(document_id='d1',mode='full_analysis')
    return WorkflowState.start(req,route(req),initiator_id='alice')


def test_job_lifecycle_persists_owner_before_execution_and_deduplicates():
    async def main():
        gate, started = asyncio.Event(), asyncio.Event()
        store = Store()
        async def run(s,deps=None):
            started.set()
            await gate.wait()
            s.complete()
        manager = TaskManager(store,runner=run,max_concurrent=1,timeout_seconds=5)
        try:
            a,b = state(),state()
            first = await manager.submit(a,active_dedupe_key='a'*64)
            await asyncio.wait_for(started.wait(),2)
            second = await manager.submit(b,active_dedupe_key='a'*64)
            assert first == second == a.request_id
            assert store.history[0] == (first,'queued','alice')
            assert (await manager.get(first)).status == 'running'
            gate.set()
            await manager.wait_all()
            job = await manager.get(first)
            assert job.status == 'completed' and job.active_dedupe_key is None
            assert job.result.initiator_id == 'alice'
        finally:
            gate.set()
            await manager.shutdown()
    asyncio.run(main())


def test_job_timeout_reaches_terminal_state():
    async def main():
        async def run(s,deps=None):
            await asyncio.Event().wait()
        manager = TaskManager(Store(),runner=run,max_concurrent=1,timeout_seconds=.05)
        try:
            job_id = await manager.submit(state())
            await asyncio.wait_for(manager.wait_all(),2)
            job = await manager.get(job_id)
            assert job.status == 'timed_out' and job.failed_step == 'timeout'
        finally:
            await manager.shutdown()
    asyncio.run(main())


def test_rate_limit_capacity_and_reconciliation():
    async def main():
        limiter = TokenRateLimiter(1000)
        ticket = await limiter.acquire(800)
        limiter.reconcile(ticket,100)
        await limiter.acquire(800)
        assert limiter.used() == 900
        with pytest.raises(RequestTooLarge):
            await limiter.acquire(1001)
    asyncio.run(main())


def test_rate_limit_waiters_are_served_in_arrival_order():
    async def main():
        now = 0.0
        async def sleep(seconds):
            nonlocal now
            now += seconds
            await asyncio.sleep(0)
        limiter = TokenRateLimiter(1000,clock=lambda:now,sleep=sleep)
        await limiter.acquire(600)
        order = []
        async def wait(name,tokens):
            await limiter.acquire(tokens)
            order.append(name)
        await asyncio.wait_for(asyncio.gather(wait('A',600),wait('B',300)),2)
        assert order == ['A','B']
    asyncio.run(main())


@pytest.mark.parametrize('minutes',[5,15,60,360,1440,10080,43200,86400])
def test_supported_analytics_windows(minutes):
    end = datetime(2026,12,14,tzinfo=timezone.utc)
    start = end - timedelta(minutes=minutes)
    assert get_date_window(start,end) == (start,end)
    conditions = date_window_query('created_at',(start,end))['$expr']['$and']
    assert conditions[0]['$gte'][1] == start
    assert conditions[1]['$lt'][1] == end


@pytest.mark.parametrize('case',['reverse','too_long','naive','missing'])
def test_invalid_analytics_windows(case):
    end = datetime(2026,12,14,tzinfo=timezone.utc)
    start = {'reverse':end+timedelta(seconds=1),'too_long':end-timedelta(days=61),'naive':end.replace(tzinfo=None),'missing':None}[case]
    with pytest.raises(HTTPException) as exc:
        get_date_window(start,end)
    assert exc.value.status_code == 422


def test_rate_limiter_cancelled_head_releases_admission():
    async def main():
        limiter = TokenRateLimiter(1000)
        reservation = await limiter.acquire(800)
        head = asyncio.create_task(limiter.acquire(600))
        tail = None
        try:
            await asyncio.sleep(0)
            tail = asyncio.create_task(limiter.acquire(300))
            await asyncio.sleep(0)
            head.cancel()
            with pytest.raises(asyncio.CancelledError):
                await head
            limiter.reconcile(reservation, 100)
            await asyncio.wait_for(tail, timeout=1)
            assert limiter.used() == 400
        finally:
            for task in (head, tail):
                if task is not None and not task.done():
                    task.cancel()
            await asyncio.gather(*(t for t in (head, tail) if t is not None),
                                 return_exceptions=True)
    asyncio.run(main())


def test_rate_limiter_queue_wait_budget_and_immediate_admission():
    from app.llm.rate_limiter import RateLimitWaitExceeded

    async def main():
        limiter = TokenRateLimiter(1000)
        reservation = await limiter.acquire(800, max_wait_seconds=0)
        head = asyncio.create_task(limiter.acquire(600))
        try:
            await asyncio.sleep(0)
            with pytest.raises(RateLimitWaitExceeded):
                await limiter.acquire(100, max_wait_seconds=0)
            with pytest.raises(RateLimitWaitExceeded):
                await limiter.acquire(100, max_wait_seconds=0.02)
            assert limiter.used() == 800
        finally:
            head.cancel()
            await asyncio.gather(head, return_exceptions=True)
        limiter.reconcile(reservation, 100)
        await limiter.acquire(100, max_wait_seconds=0)
        assert limiter.used() == 200
    asyncio.run(main())
