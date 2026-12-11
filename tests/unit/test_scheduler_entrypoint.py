"""Contract tests for the scheduler module entrypoint (INC-11)."""


from autonomedia import scheduler


def test_main_configures_logging_then_awaits_the_loop(monkeypatch):
    calls: list[str] = []

    async def fake_loop() -> None:
        calls.append("loop")

    monkeypatch.setattr(scheduler, "process_ready_ideas", fake_loop)
    monkeypatch.setattr(
        scheduler, "configure_logging", lambda *a, **k: calls.append("logging")
    )

    scheduler.main()

    assert calls == ["logging", "loop"]


def test_process_ready_ideas_is_an_async_loop():
    assert scheduler.process_ready_ideas.__doc__ is not None
    result = scheduler.process_ready_ideas()
    result.close()  # never awaited: the loop only ends on cancellation
