# Pydantic AI: quickstart and human approval — developer experience review

A small reproduction harness for evaluating the no-key onboarding path, deferred tools, and the resume-token form of `HandleDeferredToolCalls` (introduced in v2.69.0).

## Reproduce

Recorded environment: Python **3.14.4**, Pydantic AI **2.81.0**. No API key is required. From a clean checkout with Python and pip installed:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python validate.py 2>&1 | tee results-local.txt
```

`validate.py` is the original harness used for the recorded run; its opening comment describes the initial drafting environment. `results.txt` contains the actual local run, with personal filesystem paths redacted and runtime output otherwise preserved. Expected-error tracebacks are intentional. The negative credential check skips when `OPENAI_API_KEY` is configured. No real external actions are performed.

## Recorded findings

| Check | Observation |
| --- | --- |
| Q1–Q2: no-key agent and tool call | `success (no tool calls)`; registered tool invoked with synthetic argument `a` |
| Q3: missing credentials | `UserError` with provider-key and no-key testing guidance |
| P1–P3: deferred output, persistence, call ID | Missing output type raises `UserError`; paused conversation restores; unknown call ID raises `ValueError` |
| P4–P5: deny and approve | Independent restored conversations; zero side effects on denial, one on approval |
| H1: inline policy | Denied; zero side effects |
| H2: optional token | Handler receives default `None`; unresolved call raises `UserError` |
| H3: required token | Run waits without effects, then executes after an external approval |

The log reports **zero unexpected test-group failures**. There are 11 labelled checks across five executed groups; expected exceptions are printed for inspection (the original helper does not assert their exact type). A successful single approval is not an exactly-once production guarantee. TestModel exercises framework mechanics, not live model reasoning, native provider tools, or model behavior after denial.

## Main documentation recommendation

The optional third parameter is already addressed in the capability documentation. The improvement is to make the runtime diagnostic more actionable: when an attached handler leaves deferred calls unresolved, point developers who intended to wait toward a required third positional `token` parameter, and explain that the two-parameter form declines resolution when it returns `None`.

## References

- [Overview](https://pydantic.dev/docs/ai/overview/)
- [Testing](https://pydantic.dev/docs/ai/guides/testing/)
- [Deferred Tools](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/)
- [Handle Deferred Tool Calls](https://pydantic.dev/docs/ai/capabilities/handle-deferred-tool-calls/)
- [Troubleshooting](https://pydantic.dev/docs/ai/overview/troubleshooting/)
- [v2.69.0 release](https://github.com/pydantic/pydantic-ai/releases/tag/v2.69.0)
