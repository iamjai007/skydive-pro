"""Tests for artifact memory-only default, 7-day cleanup, secret scrubbing, and MD/JSON exports."""

import time

from PIL import Image

from skydive_pro.artifacts import ArtifactStore
from skydive_pro.models import ClockMetrics, ExecutionMode, RunRecord, StepRecord


def test_memory_only_images_and_retention_cleanup(tmp_path):
    store = ArtifactStore(base_dir=tmp_path / "runs", retention_days=7)
    img = Image.new("RGB", (64, 64), (10, 20, 30))

    # Default save_to_disk=False keeps image strictly in memory
    b_rel, a_rel = store.store_step_images("runA", 1, img, img, save_to_disk=False)
    assert b_rel is None and a_rel is None
    assert not (tmp_path / "runs" / "runA" / "images").exists()
    assert store.load_step_image("runA", 1, "before") is not None

    # Save an old run (> 7 days) and verify cleanup deletes it
    old = RunRecord(
        run_id="oldrun1",
        started_at=time.time() - (9 * 86400),
        task="Old test",
        provider="demo",
        model_id="demo-scripted-v1",
        mode=ExecutionMode.DRY_RUN,
        target_app_label="Practice",
        destination_disclosure="local",
        stop_reason="done",
    )
    store.save_run(old)
    assert store.get_run("oldrun1") is not None
    removed = store.cleanup_expired()
    assert removed == 1
    assert store.get_run("oldrun1") is None


def test_export_scrubs_secrets_and_delete_clear(tmp_path):
    store = ArtifactStore(base_dir=tmp_path / "runs")
    run = RunRecord(
        run_id="exp1",
        task="Check export with AIzaSyLEAKEDKEY1234567890ABCDEFGHIJ",
        provider="demo",
        model_id="demo-scripted-v1",
        mode=ExecutionMode.DRY_RUN,
        target_app_label="Practice",
        destination_disclosure="local",
        stop_reason="done",
        steps=[
            StepRecord(
                step_index=1,
                mode=ExecutionMode.DRY_RUN,
                sanitized_action="click (0.5, 0.3) on Practice field",
                action_type="click",
                target_label="Practice field",
                expected_change="Focus",
                reason="Test",
                approval_decision="dry-run",
                clocks=ClockMetrics(observation_ms=10, inference_ms=20, dispatch_ms=5),
            )
        ],
    )
    store.save_run(run)
    md = store.render_export_markdown(run)
    js = store.render_export_json(run)
    assert "AIzaSyLEAKEDKEY" not in md
    assert "AIzaSyLEAKEDKEY" not in js
    assert "35ms" in md

    written = store.export_run(run, tmp_path / "out", fmt="json")
    assert len(written) == 1 and written[0].exists()
    assert store.delete_run("exp1") is True
    assert store.list_runs() == []
