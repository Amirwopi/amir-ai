from benchmarks.replay_benchmark import run


def test_bounded_replay_benchmark_replays_every_record():
    count, elapsed = run(250)

    assert count == 254  # create + three lifecycle transitions + observations
    assert elapsed >= 0
