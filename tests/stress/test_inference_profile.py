from benchmarks.inference_profile import InferenceProfiler


def test_inference_profile_reports_latency_cpu_memory_and_unavailable_gpu():
    counter = {"value": 0}

    def operation():
        counter["value"] += 1
        return {"sequence": counter["value"]}

    profile = InferenceProfiler(operation).run(iterations=3, keep_outputs=True)

    assert profile.iterations == 3
    assert profile.requests_per_second > 0
    assert profile.elapsed_seconds >= 0
    assert profile.python_peak_bytes >= 0
    assert profile.cpu_user_seconds.available
    assert profile.cpu_system_seconds.available
    assert profile.rss_peak_bytes.available or profile.rss_peak_bytes.source == "unavailable"
    assert not profile.gpu_memory_bytes.available
    assert profile.outputs == ({"sequence": 1}, {"sequence": 2}, {"sequence": 3})


def test_inference_profile_accepts_explicit_gpu_sampler():
    profile = InferenceProfiler(lambda: "ok", gpu_memory_sampler=lambda: 1234).run()

    assert profile.gpu_memory_bytes.available
    assert profile.gpu_memory_bytes.value == 1234
    assert profile.gpu_memory_bytes.source == "injected_sampler"
