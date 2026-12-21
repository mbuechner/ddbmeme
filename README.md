![DDBmeme](https://github.com/mbuechner/ddbmeme/actions/workflows/ddbmeme.yml/badge.svg)
# DDBmeme: A meme generator for Deutsche Digitale Bibliothek

DDBmeme is an [internet meme](https://en.wikipedia.org/wiki/Internet_meme) generator based on images from the [Deutsche Digitale Bibliothek](https://www.deutsche-digitale-bibliothek.de), Germany's central national portal for culture and science. To create a meme, paste the URL of a DDB object such as [https://www.deutsche-digitale-bibliothek.de/item/CRHMM44XWLG7ZNH55BQ5GSAHTYLXJ7Z4](https://www.deutsche-digitale-bibliothek.de/item/CRHMM44XWLG7ZNH55BQ5GSAHTYLXJ7Z4) into the generator and add your text.

Try it here: https://labs.ddb.de/app/ddbmeme

You can find suitable source images in the [DDB search results](https://www.deutsche-digitale-bibliothek.de/searchresults?isThumbnailFiltered=true&query=Klaus+Kinski&viewType=grid&rows=1000&offset=0).

## Screenshot
![Screenshot of DDBmeme](https://raw.githubusercontent.com/mbuechner/ddbmeme/master/DDBmeme.png "DDBmeme")

## Run with Docker
Build locally until the first verified GHCR release is available.

```bash
docker build --platform linux/amd64 -t ddbmeme .
docker run -d --rm --read-only --cap-drop=ALL --user 1000710000:0 -p 127.0.0.1:8080:8080 ddbmeme
curl --retry 30 --retry-connrefused --retry-delay 1 -fsS http://localhost:8080/healthz
```

Open http://localhost:8080/ in your browser.

### Environment variables
| Variable             | Description                                                                                                                                                                    |
|----------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| SECRET_KEY           | Secret string for Django. Set this explicitly in every non-local deployment.                                                                                                    |
| USE_X_FORWARDED_HOST | Set to `1` behind a trusted reverse proxy or OpenShift Route that sets the forwarded host and protocol headers.                                                                |
| ALLOWED_HOSTS        | Comma-separated list of allowed hosts such as `ddbmeme.example.org` or `localhost`.                                                                                             |
| PATH_PREFIX          | Optional URL prefix such as `foo/bar/`. The UI is then available at `http://localhost:8080/foo/bar/`.                                                                          |
| GUNICORN_WORKERS     | Optional number of Gunicorn worker processes for the Django app. Default: `1` (safer for single-container memory pressure).                                                     |
| GUNICORN_THREADS     | Optional number of Gunicorn threads per worker. Default: `2`.                                                                                                                    |
| GUNICORN_TIMEOUT     | Optional Gunicorn request timeout in seconds. Default: `180`.                                                                                                                    |
| MEMEGEN_BASE_URL     | Optional base URL for the local meme generation service. Default: `http://localhost:5001`.                                                                                      |
| MEMEGEN_TIMEOUT      | Optional memegen connect/read timeout as `connect,read` in seconds. Default: `5,180`.                                                                                            |
| MEMEGEN_RETRY_TOTAL  | Optional retry count for memegen GET requests. Default: `0` to avoid duplicate long-running requests under load.                                                                |
| MEMEGEN_MAX_CONCURRENCY | Max concurrent requests from Django to memegen. Default: `2`.                                                                                                                 |
| MEMEGEN_QUEUE_WAIT_SECONDS | Max wait time in seconds for a free memegen slot before returning `503`. Default: `30`.                                                                                   |
| MEMEGEN_GUNICORN_TIMEOUT | Memegen gunicorn worker timeout in seconds. Default: `180`.                                                                                                                  |
| MEMEGEN_WORKERS      | Number of memegen gunicorn workers. Default: `1`.                                                                                                                                |
| MEMEGEN_PREWARM_ENABLED | Set to `0` to skip the sample image request during startup. Default: `1`.                                                                                                      |
| MEMEGEN_MAX_REQUESTS | Restart memegen worker after this many requests to limit long-term memory growth. Default: `200`.                                                                               |
| MEMEGEN_MAX_REQUESTS_JITTER | Random jitter for memegen worker recycling. Default: `30`.                                                                                                                |
| WEB_CONCURRENCY      | Upstream memegen worker setting. In this deployment mapped to memegen gunicorn workers. Recommended upstream baseline: `2`; current robust default here: `1`.                  |
| MAX_REQUESTS         | Upstream memegen worker recycle setting. Upstream default: `0` (disabled); current robust default here: `200`.                                                                  |
| MAX_REQUESTS_JITTER  | Upstream memegen recycle jitter setting. Upstream default: `0`; current robust default here: `30`.                                                                              |
| TIMEOUT              | Upstream memegen gunicorn timeout. Upstream container default: `20`; for slow custom backgrounds current robust default here: `180`.                                            |

No DDB API key is required.

### Health check
The container exposes a lightweight health endpoint at `http://localhost:8080/healthz`.
It does not render templates and does not depend on external APIs, which makes it suitable for Kubernetes and OpenShift probes.

### OpenShift

Delivery is pinned to GHCR only. The [manifest](openshift/ddbmeme.yaml) targets a future approved test namespace. It expects an ImageStream tracking `:rolling`, the `app` container and a `ddbmeme-secret` with `SECRET_KEY`. Set the Route hostname in `ALLOWED_HOSTS` and retain `localhost` for the probes. Follow [Digestwerk namespace setup](https://github.com/mbuechner/digestwerk/blob/56b281c21174a277294ab227e365f2c596605792/openshift/README.md) for scoped access before enabling deployment.

### Runtime behavior
Gunicorn serves Django. Supervisor monitors both Gunicorn processes, retries failures, and shuts down the container if a process reaches the `FATAL` state.

When downstream image generation is slow, DDBmeme now applies controlled backpressure:

- requests to the local memegen service are concurrency-limited
- excess requests wait briefly in-process and return `503` if the service stays saturated
- memegen worker timeouts are aligned with Django request timeouts

Upstream memegen baseline (from the project deployment defaults) is typically `WEB_CONCURRENCY=2`, `MAX_REQUESTS=0`, `MAX_REQUESTS_JITTER=0`, and a relatively short `TIMEOUT` around `20` seconds.
For this combined-container OpenShift setup with external background images, more conservative and slower-timeout values are usually more stable.

To avoid a first-request cold start, this setup uses a built-in zero-config startup sequence:

- wait for Memegen to answer `http://127.0.0.1:5001/test` within the bounded startup window
- optionally send one internal prewarm request to `/images/fry/warmup/_.jpg`
- start Django once Memegen is ready

Startup logs include explicit `"[Startup] ..."` messages so readiness and prewarm behavior are visible in container logs.

### Container releases

[Digestwerk](https://github.com/mbuechner/digestwerk/tree/56b281c21174a277294ab227e365f2c596605792) checks the pinned Python base, pip requirements and Django tests in `ddbmeme / checks`. Memegen uses its pinned source archive and upstream `poetry.lock`. The two Gunicorn processes share one Linux amd64 image built from the repository root. Django starts after Memegen answers on port 5001. No separate worker needs a probe.

After checks on `master`, the publisher creates the stable GitHub Release `ddbmeme-<commit>`, checks out its tag and reuses or builds `candidate-<commit>`. The root context includes documentation commits. Syft must find Django and OS packages. Trivy blocks CRITICAL and fixable HIGH findings. An anonymous pull, HTTP 200 on `/healthz` and Cosign verification of both image and CycloneDX attestation precede `:verified`. A held release fails the result job and leaves the tag unchanged. The daily run at 06:17 UTC rechecks the candidate.

```bash
python -m pip install -r DDBmeme/requirements.txt && python -m pip check
(cd DDBmeme && python manage.py check && python manage.py test)
# Once the workflow is on master
gh workflow run ddbmeme.yml --ref master
image=ghcr.io/mbuechner/ddbmeme/ddbmeme
digest=$(regctl image digest "$image:verified")
gh workflow run ddbmeme.yml --ref master -f digest="$digest"  # audit only
gh workflow run rehearsal.yml --ref master                  # isolated registry and pods
```

#### Verification record

[PR #9](https://github.com/mbuechner/ddbmeme/pull/9) ran the [isolated rehearsal](https://github.com/mbuechner/ddbmeme/actions/runs/50749068301). One build, two Trivy scans without blockers, 85 Python and 67 Alpine components, image and SBOM verified with a temporary key. Three checks of one injected HIGH finding produced a single simulated issue and no change to local `rolling`. A forced HTTP 404 then restored the healthy manifest in a new Podman pod with HTTP 200 and the original config ID. The withdrawn digest stayed blocked.

```text
healthy   sha256:4c35ccb8dc1481ba943550390c3d1b576a19949313565da44fc0055a75d821df
withdrawn sha256:a8cc25e0c17f8cace5f4eb2c80baaca234dbe9cb330392c4664e8b019c342922
imageID   sha256:af52e6a8f6d63e93771071c6c0c07515afdd0f5ab8ec12f21b3f8b1aa758dc29
```

The [test workflow](.github/workflows/rehearsal.yml) retains evidence for 30 days. Check the digest, both pod IDs and the two scan times with the following commands.

```bash
gh run download 50749068301 -n rehearsal -D evidence
jq '{builds,scans,notifications,rolling,before,after}' evidence/rollback.json
jq -r '.components[].purl // empty' evidence/*.cdx.json | grep -E '^pkg:(apk/|pypi/(django|sanic|urllib3)@)'
```

The self-hosted Renovate CLI proposed both changes independently against the migration branch. Each passed `ddbmeme / checks`, GitGuardian and its own isolated rehearsal before merge into [PR #9](https://github.com/mbuechner/ddbmeme/pull/9). These are runner-local manifests. Each rehearsal builds once and rescans the same candidate without rebuilding. The migration PR also tests the combined tree separately.

| Update | Rehearsal manifest |
| --- | --- |
| [#10](https://github.com/mbuechner/ddbmeme/pull/10) changed only the Python base from `b47659d2…` to `2dafa4c9…` | [`sha256:57902867ff42aa9b157137f53fc7c29578d985f3a188dc2ba9160057e555b5d1`](https://github.com/mbuechner/ddbmeme/actions/runs/50750112658) |
| [#11](https://github.com/mbuechner/ddbmeme/pull/11) changed urllib3 2.8.0 → 2.8.1, confirmed in the signed SBOM | [`sha256:a9ebe8c65417b4775c35f60bab0503762d83d03000e68b78e1d010a182d9a9d7`](https://github.com/mbuechner/ddbmeme/actions/runs/50750188609) |

[Python 3.15](https://github.com/mbuechner/ddbmeme/pull/12) remains open for review.

Still pending are the merge to `master`, branch protection for `ddbmeme / checks`, platform auto-merge for eligible updates, and confirmation of the published release, anonymous GHCR pull and OIDC signatures. Major versions require review. No test namespace was available for a live ImageStream import, deployment trigger or OpenShift rollback.

### Docker Compose example
```
services:
  ddbmeme:
    build: .
    platform: linux/amd64
    environment:
      SECRET_KEY: ${DDBMEME_SECRET_KEY:?Set DDBMEME_SECRET_KEY}
      USE_X_FORWARDED_HOST: '0'
      ALLOWED_HOSTS: 127.0.0.1,localhost
    ports:
      - "127.0.0.1:8080:8080"
    restart: always
```
