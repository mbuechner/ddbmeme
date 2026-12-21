![DDBmeme](https://github.com/mbuechner/ddbmeme/actions/workflows/ddbmeme.yml/badge.svg)
# DDBmeme: A meme generator for Deutsche Digitale Bibliothek

DDBmeme is an [internet meme](https://en.wikipedia.org/wiki/Internet_meme) generator based on images from the [Deutsche Digitale Bibliothek](https://www.deutsche-digitale-bibliothek.de), Germany's central national portal for culture and science. To create a meme, paste the URL of a DDB object such as [https://www.deutsche-digitale-bibliothek.de/item/CRHMM44XWLG7ZNH55BQ5GSAHTYLXJ7Z4](https://www.deutsche-digitale-bibliothek.de/item/CRHMM44XWLG7ZNH55BQ5GSAHTYLXJ7Z4) into the generator and add your text.

Try it here: https://labs.ddb.de/app/ddbmeme

You can find suitable source images in the [DDB search results](https://www.deutsche-digitale-bibliothek.de/searchresults?isThumbnailFiltered=true&query=Klaus+Kinski&viewType=grid&rows=1000&offset=0).

## Screenshot
![Screenshot of DDBmeme](https://raw.githubusercontent.com/mbuechner/ddbmeme/master/DDBmeme.png "DDBmeme")

## Run with Docker
Run the latest verified Linux amd64 image from GHCR.

```bash
docker run -d --rm --platform linux/amd64 --read-only --cap-drop=ALL --user 1000710000:0 \
  -p 127.0.0.1:8080:8080 ghcr.io/mbuechner/ddbmeme/ddbmeme:verified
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

[Digestwerk](https://github.com/mbuechner/digestwerk/tree/56b281c21174a277294ab227e365f2c596605792) delivers one Linux amd64 image from `.`. Django uses pip and `DDBmeme/requirements.txt`. Memegen uses the pinned archive's `poetry.lock`. Both run under Supervisor. The startup script waits for Memegen on `:5001/test` before Django exposes `:8080/healthz`.

The [master ruleset](https://github.com/mbuechner/ddbmeme/rules/30099350) requires an up-to-date PR and `ddbmeme / checks`. The [Renovate preset](https://github.com/mbuechner/digestwerk/blob/main/default.json) allows eligible digest and patch updates to auto-merge. Major versions require review. [Python 3.15](https://github.com/mbuechner/ddbmeme/pull/12) remains open. The migration used the self-hosted Renovate CLI.

Every changed root commit, including documentation, gets a published `ddbmeme-<commit>` release. The publisher builds its tag once and retains `candidate-<commit>` for daily scans at 06:17 UTC. Trivy blocks CRITICAL and fixable HIGH findings. Only a public candidate with a successful probe and verified Cosign image signature and CycloneDX attestation advances to `:verified`.

#### Verified on 2026-12-21

- Renovate [#10](https://github.com/mbuechner/ddbmeme/pull/10) changed only the Python base from `b47659d2…` to `2dafa4c9…`. The [isolated run](https://github.com/mbuechner/ddbmeme/actions/runs/50750112658) built once and scanned `sha256:57902867ff42aa9b157137f53fc7c29578d985f3a188dc2ba9160057e555b5d1` twice.
- Renovate [#11](https://github.com/mbuechner/ddbmeme/pull/11) updated urllib3 2.8.0 → 2.8.1. Both updates passed checks and landed via [#9](https://github.com/mbuechner/ddbmeme/pull/9). The [GitHub Release](https://github.com/mbuechner/ddbmeme/releases/tag/ddbmeme-03419adca4e1efc14a9e0927bd9d16d218dbde25) produced the GHCR digest below in [one build](https://github.com/mbuechner/ddbmeme/actions/runs/50751372357). The [rescan](https://github.com/mbuechner/ddbmeme/actions/runs/50751915094) reused it. Both scans were clear. The signed inventory included 85 Python components (Django, Sanic and urllib3 2.8.1) and 67 Alpine packages. All 12 layers passed anonymous download and checksum verification.
- In the [isolated Podman test](https://github.com/mbuechner/ddbmeme/actions/runs/50750942056), three checks of an injected HIGH finding created one simulated issue and kept local `rolling` at `sha256:6dc55fb36e91d6b5fbe0cebb2fa8dcf41ec34ca220ed06dbb026cabe8a86f9ee`. After a forced 404, a new pod returned HTTP 200 with the original `imageID` of `sha256:02a25b1ca6357fe25a5e4b8e518b3f9e3ef21f80098981ee622e57a4720be74a`. The withdrawn digest stayed blocked. No approved test namespace was available. Live ImageStream import, deployment trigger and OpenShift rollback remain untested.

```bash
python -m pip install -r DDBmeme/requirements.txt && python -m pip check
(cd DDBmeme && python manage.py check && python manage.py test)
docker build --platform linux/amd64 -t ddbmeme .

digest=sha256:d09ac546f7c38181157e05f37a5966bed8f9e107e0fc49d1074654c82a566832
image="ghcr.io/mbuechner/ddbmeme/ddbmeme@$digest"
identity=(--certificate-identity https://github.com/mbuechner/digestwerk/.github/workflows/delivery.yml@56b281c21174a277294ab227e365f2c596605792
          --certificate-oidc-issuer https://token.actions.githubusercontent.com
          --certificate-github-workflow-repository mbuechner/ddbmeme)
cosign verify "${identity[@]}" "$image"
cosign verify-attestation "${identity[@]}" --type cyclonedx "$image"
gh workflow run ddbmeme.yml --ref master -f digest="$digest"  # historical audit only
gh workflow run ddbmeme.yml --ref master                     # recheck current candidate
gh workflow run rehearsal.yml --ref master                   # isolated drill
gh run download 50750942056 -n rehearsal -D evidence         # available for 30 days
jq '{builds,scans,notifications,rolling,before,after}' evidence/rollback.json
```

### Docker Compose example
```
services:
  ddbmeme:
    image: ghcr.io/mbuechner/ddbmeme/ddbmeme:verified
    platform: linux/amd64
    environment:
      SECRET_KEY: ${DDBMEME_SECRET_KEY:?Set DDBMEME_SECRET_KEY}
      USE_X_FORWARDED_HOST: '0'
      ALLOWED_HOSTS: 127.0.0.1,localhost
    ports:
      - "127.0.0.1:8080:8080"
    restart: always
```
