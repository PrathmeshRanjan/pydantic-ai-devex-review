"""Local validation for the Studio1 Pydantic AI documentation review.
Designed against the v2.81.0 docs; syntax-checked, not runtime-verified here.
No real files, accounts, or payment services are modified. All effects are in memory.
"""
import asyncio
import inspect
import os
import platform
import sys
import traceback
from importlib.metadata import version

from pydantic_ai import (
    Agent, ConversationTypeAdapter, DeferredToolRequests, DeferredToolResults,
    RunContext, ToolDenied,
)
from pydantic_ai.capabilities import HandleDeferredToolCalls
from pydantic_ai.external_events import resolve_external_event
from pydantic_ai.models.test import TestModel


def test_model():
    return TestModel(call_tools='all')


def error_case(name, fn):
    try:
        fn()
    except Exception as exc:
        print(f'{name}: {type(exc).__name__}: {exc}')
        traceback.print_exc(file=sys.stdout)
        return True
    print(f'{name}: NO EXCEPTION (check actual behavior before writing conclusions)')
    return False


def quickstart():
    print('Q1 no-key output:', repr(Agent('test').run_sync('Hello').output))
    seen = []
    agent = Agent(test_model())

    @agent.tool_plain
    def get_balance(account_id: str) -> str:
        seen.append(account_id)
        return f'Simulated account {account_id}: 420'

    result = agent.run_sync('Check a balance')
    assert len(seen) == 1, seen
    print('Q2 tool output:', repr(result.output), '| observed calls:', seen)

    # Optional negative credentials test. Never use or unset an actual user's API key.
    if not os.environ.get('OPENAI_API_KEY'):
        error_case('Q3 missing provider credentials', lambda: Agent('openai:gpt-6.1-sol').run_sync('Hello'))
    else:
        print('Q3 skipped: OPENAI_API_KEY exists; avoid a billable hosted call.')


def pause_resume():
    effects = []
    bad_agent = Agent(test_model())

    @bad_agent.tool_plain(requires_approval=True)
    def archive_draft() -> str:
        effects.append('archived')
        return 'archived'

    error_case('P1 missing output type', lambda: bad_agent.run_sync('Archive the draft'))
    assert effects == [], effects

    agent = Agent(test_model(), output_type=[str, DeferredToolRequests])

    @agent.tool_plain(requires_approval=True)
    def archive_draft() -> str:
        effects.append('archived')
        return 'archived'

    def paused_conversation():
        paused = agent.run_sync('Archive the draft')
        assert isinstance(paused.output, DeferredToolRequests), type(paused.output)
        assert len(paused.output.approvals) == 1
        payload = ConversationTypeAdapter.dump_json(paused.conversation)
        restored = ConversationTypeAdapter.validate_json(payload)
        requests = restored.deferred_tool_requests
        assert requests is not None and len(requests.approvals) == 1
        call = requests.approvals[0]
        print('P2 restored:', call.tool_name, call.tool_call_id, '| bytes:', len(payload))
        return restored, requests, call

    conv, requests, call = paused_conversation()
    error_case('P3 invalid call ID', lambda: requests.build_results(approvals={'wrong_id': True}))
    denied = agent.run_sync(conversation=conv, deferred_tool_results=requests.build_results(
        approvals={call.tool_call_id: ToolDenied('Rejected in validation test')}))
    assert effects == [], effects
    assert not isinstance(denied.output, DeferredToolRequests), denied.output
    print('P4 deny:', repr(denied.output), '| effects:', effects)

    # Independent pause for approval; do not treat double-resume as a normal pattern.
    conv, requests, call = paused_conversation()
    approved = agent.run_sync(conversation=conv, deferred_tool_results=requests.build_results(
        approvals={call.tool_call_id: True}))
    assert effects == ['archived'], effects
    assert not isinstance(approved.output, DeferredToolRequests), approved.output
    print('P5 approve:', repr(approved.output), '| effects:', effects)

    # One execution in this test is not an exactly-once production guarantee.


def inline_policy():
    effects = []

    def policy(ctx: RunContext, requests: DeferredToolRequests) -> DeferredToolResults:
        return requests.build_results(approvals={c.tool_call_id: ToolDenied('Blocked by policy')
                                                for c in requests.approvals})

    agent = Agent(test_model(), capabilities=[HandleDeferredToolCalls(policy)])

    @agent.tool_plain(requires_approval=True)
    def archive_draft() -> str:
        effects.append('archived')
        return 'archived'

    result = agent.run_sync('Archive the draft')
    assert effects == [], effects
    print('H1 inline policy:', repr(result.output), '| effects:', effects)


def optional_token_trap():
    seen = []
    effects = []

    def handler(ctx: RunContext, requests: DeferredToolRequests, token=None):
        seen.append(token)
        return None

    agent = Agent(test_model(), capabilities=[HandleDeferredToolCalls(handler)])

    @agent.tool_plain(requires_approval=True)
    def archive_draft() -> str:
        effects.append('archived')
        return 'archived'

    error_case('H2 optional token; unresolved approval', lambda: agent.run_sync('Archive the draft'))
    assert effects == [], effects
    print('H2 observed handler tokens:', seen, '| effects:', effects)


async def token_wait():
    effects = []
    queue = asyncio.Queue()

    def handler(ctx: RunContext, requests: DeferredToolRequests, token: str):
        queue.put_nowait((token, requests))
        return None

    agent = Agent(test_model(), capabilities=[HandleDeferredToolCalls(handler)])

    @agent.tool_plain(requires_approval=True)
    def archive_draft() -> str:
        effects.append('archived')
        return 'archived'

    task = asyncio.create_task(agent.run('Archive the draft'))
    pending = asyncio.create_task(queue.get())
    try:
        done, _ = await asyncio.wait({task, pending}, timeout=10,
                                     return_when=asyncio.FIRST_COMPLETED)
        if task in done:
            # Propagate a real run exception instead of hiding it behind a poll timeout.
            result = task.result()
            raise AssertionError(f'Run completed before external decision: {result.output!r}')
        if pending not in done:
            raise TimeoutError('Handler did not deliver a token within 10 seconds')
        token, requests = pending.result()
        assert len(requests.approvals) == 1
        assert not task.done() and effects == [], effects
        print('H3 before approval: waiting; no side effect')
        answers = requests.build_results(approvals={requests.approvals[0].tool_call_id: True})
        resolved = resolve_external_event(token, answers)
        # Handle sync/async resolver variants without assuming an unverified signature.
        if inspect.isawaitable(resolved):
            await resolved
        result = await asyncio.wait_for(task, timeout=10)
        assert effects == ['archived'], effects
        print('H3 after approval:', repr(result.output), '| effects:', effects)
    finally:
        for future in (task, pending):
            if not future.done():
                future.cancel()
        await asyncio.gather(task, pending, return_exceptions=True)


def main():
    print('Python:', platform.python_version(), '| pydantic-ai:', version('pydantic-ai'))
    failures = 0
    for fn in (quickstart, pause_resume, inline_policy, optional_token_trap,
               lambda: asyncio.run(token_wait())):
        try:
            fn()
        except Exception:
            failures += 1
            traceback.print_exc(file=sys.stdout)
    print('Unexpected failed test groups:', failures)
    return int(bool(failures))


if __name__ == '__main__':
    sys.exit(main())
