"""Reproducible Windows-local S2-FIX-02C admission microbenchmark.

No external requests, ENFORCED startup change or production data mutation.
Synthetic in-process fixtures only. Reports latency CPU and manifest read counts.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
import statistics
import time
import tracemalloc
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from se.src.runtimes.agent.resolver import AgentPolicyError
from se.tests.architecture.mod01_s2_fix02a_admission_red_oracles import (
    registered_pipeline, request_event,
)


def quantiles(values_ns):
    ordered = sorted(values_ns)
    n = len(ordered)
    return {
        "n": n,
        "p50_ms": round(ordered[int((n - 1) * 0.50)] / 1e6, 4),
        "p95_ms": round(ordered[int((n - 1) * 0.95)] / 1e6, 4),
        "p99_ms": round(ordered[int((n - 1) * 0.99)] / 1e6, 4),
        "mean_ms": round(statistics.mean(ordered) / 1e6, 4),
        "throughput_per_s": round(1e9 / statistics.mean(ordered), 2),
    }


async def benchmark(samples: int):
    pipeline = await registered_pipeline()
    workflow = pipeline.workflow
    event = request_event()
    identity = event.payload["identity"]
    body = event.payload["request_body"]
    observed = {
        "verify_invocations": 0,
        "read_bytes_calls": 0,
        "read_bytes_total": 0,
    }
    verify_original = pipeline.container.support_loader.verify_product_agent
    path_read_original = Path.read_bytes

    def observed_verification(policy):
        observed["verify_invocations"] += 1
        return verify_original(policy)

    def observed_read_bytes(path):
        content = path_read_original(path)
        observed["read_bytes_calls"] += 1
        observed["read_bytes_total"] += len(content)
        return content

    pipeline.container.support_loader.verify_product_agent = observed_verification
    pipeline.session.event_bus = SimpleNamespace(publish=AsyncMock())

    async def delivered(command):
        await pipeline.session._on_admitted_request(command)

    workflow.event_bus = SimpleNamespace(publish=delivered)
    data = {}
    with patch.object(Path, "read_bytes", observed_read_bytes):
        # First-observed is NOT an uncached physical cold disk measurement:
        # source_loader() has already indexed the canonical files.
        t0 = time.perf_counter_ns()
        workflow._select_authorized_agent(body, identity)
        data["first_observed_ms"] = round((time.perf_counter_ns() - t0) / 1e6, 4)

        for _ in range(12):
            workflow._select_authorized_agent(body, identity)

        before = dict(observed)
        cpu0 = time.process_time_ns()
        durations = []
        for _ in range(samples):
            t0 = time.perf_counter_ns()
            workflow._select_authorized_agent(body, identity)
            durations.append(time.perf_counter_ns() - t0)
        cpu_ms = (time.process_time_ns() - cpu0) / 1e6
        data["single_verification"] = {
            **quantiles(durations),
            "cpu_ms_total": round(cpu_ms, 3),
            "verify_calls": observed["verify_invocations"] - before["verify_invocations"],
            "manifest_instruction_reads": observed["read_bytes_calls"] - before["read_bytes_calls"],
            "bytes_read": observed["read_bytes_total"] - before["read_bytes_total"],
        }

        before = dict(observed)
        cpu0 = time.process_time_ns()
        durations = []
        for index in range(samples):
            sample = request_event()
            sample.turn_id = f"synthetic-bench-turn-{index}"
            sample.payload["turn_id"] = sample.turn_id
            t0 = time.perf_counter_ns()
            await workflow._on_chat_request_received(sample)
            durations.append(time.perf_counter_ns() - t0)
        cpu_ms = (time.process_time_ns() - cpu0) / 1e6
        data["admission_plus_precommit_fake_uow"] = {
            **quantiles(durations),
            "cpu_ms_total": round(cpu_ms, 3),
            "verify_calls": observed["verify_invocations"] - before["verify_invocations"],
            "manifest_instruction_reads": observed["read_bytes_calls"] - before["read_bytes_calls"],
            "bytes_read": observed["read_bytes_total"] - before["read_bytes_total"],
            "fake_uow_commits": pipeline.uow.commits,
        }

        before = dict(observed)
        parallelism = 8
        durations = []
        wall_begin = time.perf_counter_ns()
        cpu0 = time.process_time_ns()

        async def parallel_request(index: int):
            sample = request_event()
            sample.turn_id = f"synthetic-parallel-bench-turn-{index}"
            sample.payload["turn_id"] = sample.turn_id
            started = time.perf_counter_ns()
            await workflow._on_chat_request_received(sample)
            return time.perf_counter_ns() - started

        for batch_start in range(0, samples, parallelism):
            measured = await asyncio.gather(
                *(
                    parallel_request(index)
                    for index in range(
                        batch_start, min(samples, batch_start + parallelism)
                    )
                )
            )
            durations.extend(measured)
        wall_seconds = (time.perf_counter_ns() - wall_begin) / 1e9
        data["concurrent_admission_fake_uow"] = {
            **quantiles(durations),
            "parallelism": parallelism,
            "wall_seconds": round(wall_seconds, 4),
            "completed_per_second_wall": round(samples / wall_seconds, 2),
            "cpu_ms_total": round(
                (time.process_time_ns() - cpu0) / 1e6, 3
            ),
            "verify_calls": observed["verify_invocations"] - before["verify_invocations"],
            "manifest_instruction_reads": observed["read_bytes_calls"] - before["read_bytes_calls"],
            "bytes_read": observed["read_bytes_total"] - before["read_bytes_total"],
        }

        # The denied selector is checked by the same shared selection owner.
        denied_body = request_event(agent_id="agent-web-researcher").payload["request_body"]
        before = dict(observed)
        durations = []
        for _ in range(samples):
            t0 = time.perf_counter_ns()
            try:
                workflow._select_authorized_agent(denied_body, identity)
                raise AssertionError("Unexpected unauthorized admission")
            except AgentPolicyError as exc:
                assert exc.code == "AGENT_SELECTOR_NOT_APPROVED"
            durations.append(time.perf_counter_ns() - t0)
        data["rejected_selector"] = {
            **quantiles(durations),
            "verify_calls": observed["verify_invocations"] - before["verify_invocations"],
            "manifest_instruction_reads": observed["read_bytes_calls"] - before["read_bytes_calls"],
        }

    # Measure an independent short traced allocation batch: do not mix
    # tracemalloc overhead with latency data above.
    tracemalloc.start()
    for _ in range(12):
        workflow._select_authorized_agent(body, identity)
    current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    data["allocation_probe"] = {
        "batch": 12,
        "python_traced_current_bytes": current,
        "python_traced_peak_bytes": peak,
    }
    data["metadata"] = {
        "samples_per_scenario": samples,
        "mode": "ENFORCED synthetic isolated harness, not enabled on Host",
        "backend": "real manifest SHA verification, fake in-memory Session UoW",
        "caveats": [
            "physical cold-cache not measured",
            "not network ASGI or PostgreSQL",
            "filesystem read_bytes may hit Windows file cache",
            "CPU timing process scoped; single process",
            "tracemalloc measured separately from timing",
        ],
    }
    return data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--samples", type=int, default=150)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not 10 <= args.samples <= 3000:
        raise SystemExit("samples must be between 10 and 3000")
    result = asyncio.run(benchmark(args.samples))
    rendered = json.dumps(result, indent=2, sort_keys=True)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print("S2_FIX02C_ADMISSION_BENCHMARK")
    print(rendered)


if __name__ == "__main__":
    main()
