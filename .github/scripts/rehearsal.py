"""Run Digestwerk against a loopback registry and real DDBmeme Podman pods."""

import json
import os
import tempfile
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError

from delivery.audit import Inspector, smoke
from delivery.cluster import RolloutFailure
from delivery.publish import reconcile
from delivery.release import candidate
from delivery.tools import Registry, run
from tests.registry_acceptance import FixedDatabase, PodCluster, local_http
from tests.test_delivery import MemoryIssues


class DDBPod(PodCluster):
    def wait_ready(self, value):
        assert self.running() == {value}
        path = "/intentionally-missing" if value == self.bad_probe else "/healthz"
        for _ in range(60):
            try:
                with local_http("http://" + self.address + path, timeout=3) as reply:
                    if reply.status == 200 and reply.read() == b"ok":
                        return
            except HTTPError as exc:
                if exc.code == 404 and value == self.bad_probe:
                    raise RolloutFailure("Injected HTTP 404") from exc
                raise
            except OSError:
                time.sleep(1)
        raise TimeoutError("DDBmeme did not start")

    def snapshot(self):
        manifest, = self.running()
        self.wait_ready(manifest)
        image_id = run("podman", "inspect", "--format", "{{.Image}}", self.container)
        assert image_id.removeprefix("sha256:") == self.registry.config_digest(manifest)[7:]
        return dict(pod=self.pod, manifest=manifest, imageID=image_id, healthz=200)


def exercise(registry, pod, evidence):
    builds = []
    sha = os.environ["GITHUB_SHA"]

    def stage(tag):
        builds.append(tag)
        run("docker", "buildx", "build", "--platform=linux/amd64", "--provenance=false",
            "--load", "-t", tag, "source")
        run("docker", "push", tag)

    healthy, built = candidate(registry, sha, stage)
    assert built
    inspector = Inspector(registry, evidence, "pkg:pypi/django@", [], print)
    sbom = inspector.inventory(healthy)
    bom = json.loads(sbom.read_bytes())
    purls = [c.get("purl", "") for c in bom["components"]]
    for package in ("django", "sanic", "urllib3"):
        print(sorted({p for p in purls if p.startswith(f"pkg:pypi/{package}@")}))
        assert any(p.startswith(f"pkg:pypi/{package}@") for p in purls)
    version = next(line.split("==")[1] for line in Path("source/DDBmeme/requirements.txt")
                   .read_text().splitlines() if line.startswith("urllib3=="))
    assert f"pkg:pypi/urllib3@{version}" in purls

    def scan():
        scanner = Inspector(registry, evidence, "pkg:pypi/django@", [], print)
        blocked = scanner.scan(healthy)
        assert not blocked, blocked
        return json.loads((evidence / (healthy[7:] + ".trivy.json")).read_bytes())["CreatedAt"]

    first = scan()
    run("docker", "pull", registry.ref(healthy))
    smoke("docker", registry.ref(healthy), 8080, "/healthz")

    # This key never leaves the runner. GHCR uses the publisher's OIDC identity.
    prefix = os.environ["REGCTL_CONFIG"] + ".keypair"
    os.environ["COSIGN_PASSWORD"] = uuid.uuid4().hex
    run("cosign", "generate-key-pair", "--output-key-prefix", prefix)
    config = prefix + ".json"
    run("cosign", "signing-config", "create", "--out", config)
    inspector.sign(healthy, sbom,
                   signing=["--allow-http-registry", "--key", prefix + ".key", "--signing-config", config],
                   verification=["--allow-http-registry", "--key", prefix + ".pub", "--insecure-ignore-tlog"])
    (evidence / "rehearsal.pub").write_bytes(Path(prefix + ".pub").read_bytes())
    assert candidate(registry, sha, stage) == (healthy, False) and len(builds) == 1
    second = scan()
    assert first != second

    # The fixture exercises the hold path independently of the current Trivy DB.
    feed, issues = FixedDatabase(), MemoryIssues()
    issues.marker = "<!-- delivery/ddbmeme/active -->"

    def deliver(value):
        problems = reconcile(value, registry, pod, feed, lambda _: None, lambda: True)
        issues.sync(problems, "http://localhost/drill")
        return problems

    assert not deliver(healthy)
    before = pod.snapshot()
    cid = run("docker", "create", registry.ref(healthy))
    try:
        run("docker", "commit", "--change", "LABEL drill=rollback", cid, registry.image + ":drill")
        run("docker", "push", registry.image + ":drill")
    finally:
        run("docker", "rm", "-v", cid)
    bad = registry.lookup("drill")
    assert bad and bad != healthy
    feed.blocked = bad
    held = []
    for _ in range(3):
        assert deliver(bad)
        held.append(registry.lookup("rolling"))
    assert held == [healthy] * 3 and issues.writes == ["POST"]
    feed.blocked = None
    pod.bad_probe = bad
    assert "Injected HTTP 404" in deliver(bad)
    after = pod.snapshot()
    assert before["imageID"] == after["imageID"] and before["pod"] != after["pod"]
    assert registry.lookup("rolling") == after["manifest"] == healthy
    assert registry.lookup("withdrawn-" + bad[7:]) == bad
    assert deliver(bad) and pod.attempts == [healthy, bad, healthy]
    trace = dict(before=before, after=after, blocked=bad, rolling=held, notifications=1,
                 builds=len(builds), scans=[first, second], revision=sha, urllib3=version)
    print(json.dumps(trace, indent=2))
    (evidence / "rollback.json").write_text(json.dumps(trace, indent=2))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        os.environ.update(REGCTL_CONFIG=str(Path(work) / "regctl.json"),
                          SYFT_REGISTRY_INSECURE_USE_HTTP="true", TRIVY_INSECURE="true")
        host = os.environ["LOCAL_REGISTRY"]
        assert host.startswith("127.0.0.1:")
        run("regctl", "registry", "set", host, "--tls", "disabled")
        registry = Registry(host + "/ddbmeme")
        pod = DDBPod(registry)
        try:
            exercise(registry, pod, Path("evidence"))
        finally:
            pod.stop()
