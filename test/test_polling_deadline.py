"""Regression tests for elapsed-time deadlines in all polling clients."""

from unittest.mock import Mock

import pytest

from apihub_client import client, doc_splitter, generic_client
from apihub_client.client import ApiHubClientException


class FakeClock:
    def __init__(self) -> None:
        self.elapsed = 0.0
        self.wall_offset = 0.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.elapsed

    def time(self) -> float:
        return self.elapsed + self.wall_offset

    def sleep(self, duration: float) -> None:
        self.sleeps.append(duration)
        self.elapsed += duration
        self.wall_offset += 1000  # A wall-clock adjustment during polling.


CLIENTS = [
    (client, client.ApiHubClient, "get_status", "wait_for_complete", ("hash",)),
    (
        doc_splitter,
        doc_splitter.DocSplitterClient,
        "get_job_status",
        "wait_for_completion",
        ("job",),
    ),
    (
        generic_client,
        generic_client.GenericUnstractClient,
        "get_result",
        "wait_for_completion",
        ("invoice", "execution"),
    ),
]


@pytest.mark.parametrize("module,cls,status_method,wait_method,args", CLIENTS)
def test_polling_sleep_respects_remaining_time(
    monkeypatch: pytest.MonkeyPatch,
    module: object,
    cls: type,
    status_method: str,
    wait_method: str,
    args: tuple[str, ...],
) -> None:
    clock = FakeClock()
    monkeypatch.setattr(module, "time", clock)
    sdk = cls(api_key="test", base_url="https://example.invalid")
    status = Mock(return_value={"status": "PROCESSING"})
    monkeypatch.setattr(sdk, status_method, status)

    with pytest.raises(ApiHubClientException, match="Timeout waiting for completion"):
        getattr(sdk, wait_method)(*args, timeout=2, polling_interval=10)

    assert clock.sleeps == [2.0]
    assert status.call_count == 1


@pytest.mark.parametrize("module,cls,status_method,wait_method,args", CLIENTS)
def test_wall_clock_jump_does_not_skip_next_poll(
    monkeypatch: pytest.MonkeyPatch,
    module: object,
    cls: type,
    status_method: str,
    wait_method: str,
    args: tuple[str, ...],
) -> None:
    clock = FakeClock()
    monkeypatch.setattr(module, "time", clock)
    sdk = cls(api_key="test", base_url="https://example.invalid")
    finished = {"status": "COMPLETED"}
    status = Mock(side_effect=[{"status": "PROCESSING"}, finished])
    monkeypatch.setattr(sdk, status_method, status)
    if cls is client.ApiHubClient:
        monkeypatch.setattr(sdk, "retrieve", Mock(return_value=finished))

    result = getattr(sdk, wait_method)(*args, timeout=2, polling_interval=1)

    assert result == finished
    assert clock.sleeps == [1]
    assert status.call_count == 2
