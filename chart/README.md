# Soak Helm chart

The `soak/` chart follows the DS2 hackathon module template.
It renders a Flux `HelmRelease` that deploys the shared `ds2modulebase4` chart.
It also renders one Kubernetes `Secret` for the dataset tokens.

## What gets deployed

- One container: the Soak image, listening on port 8000.
- A Service on port 8080 and an ingress at `https://soakcomponent1.<domain>`.
- A ConfigMap with the plain settings from `soakcomponent1.config`.
- A Secret with the tokens, loaded with `envFrom`.
- Startup, readiness and liveness probes on `/healthz`.

`ds2modulebase4` has no probes and no Secret env.
The `HelmRelease` adds both with a Flux post-renderer patch.

The app answers `/healthz` as soon as it starts.
It then loads data in the background for about 2 minutes.
Check `/api/status`. It reports `loading`, then `ready`.

## Build and publish the image

```bash
cd ~/soak
docker buildx build --platform linux/amd64 -t soak:1.0.0 --load .
docker save -o soak-1.0.0.tar soak:1.0.0
```

The base chart pulls `<registry>/ds2-eu/mkt-<release name>/soak:1.0.0`.
The Marketplace upload sets the registry path.
Keep `image.tag` in the template equal to `appVersion` in `Chart.yaml`.

## Package the chart for the Marketplace

```bash
cd ~/soak/chart
helm lint soak
zip -r soak-1.0.0.zip soak -x '*.DS_Store'   # the zip must contain the soak/ folder
```

Publish it as an on-premise asset in the DS2 Module Marketplace.
See `marketplace/README.md` in the DS2 hackathon repo.

## Values to set

Plain values live under `soakcomponent1.config` in `values.yaml`.

| Key | Meaning |
|---|---|
| `SOAK_IRRIGATION_ENDPOINT` | Irrigation dataset endpoint from the Local Catalog |
| `SOAK_SENSORS_ENDPOINT` | Soil sensor dataset endpoint |
| `SOAK_YIELDS_ENDPOINT` | Yield dataset endpoint |
| `SOAK_WEATHER_ENDPOINT` | Optional weather endpoint. Leave empty if unused |
| `SOAK_PAGE_SIZE`, `SOAK_PAGING`, `SOAK_MAX_PAGES`, `SOAK_TIMEOUT_S` | Paging and request limits |
| `SOAK_REFINE_WORKERS`, `SOAK_HOURLY_REFINE` | Background refine step |
| `SOAK_SENSOR_YEARS`, `SOAK_SEASON_FROM`, `SOAK_SEASON_TO` | Which seasons to load |
| `SOAK_RISE_POINTS`, `SOAK_RAIN_MM`, `SOAK_WINDOW_*`, `SOAK_STUCK_HOURS` | Verdict rules |
| `SOAK_LANG` | Default language (`el` or `en`) |
| `LLM_BASE_URL`, `LLM_MODEL` | Optional language model. Empty means built-in text |

The endpoints default to the public DS2 data plane:
`https://ds2dataplane.idt.digiagro.ds2.agronit.gr/api/public`.

Probe timings live under `probes`.
Resources live under `soakcomponent1.resources`.

## Secret keys

Tokens never go in `soakcomponent1.config`.
They go in the Secret. The chart ships them empty.

| Key | Meaning |
|---|---|
| `SOAK_IRRIGATION_TOKEN` | Token for the irrigation endpoint |
| `SOAK_SENSORS_TOKEN` | Token for the sensor endpoint |
| `SOAK_YIELDS_TOKEN` | Token for the yield endpoint |
| `SOAK_WEATHER_TOKEN` | Optional weather token |
| `LLM_API_KEY` | Optional language model key |

Get each token from the Local Catalog, under API Access Details.

Option 1: let the chart create the Secret. Pass tokens at install time.

```bash
helm install soak ./soak -n soak --create-namespace \
  --set-string secret.data.SOAK_IRRIGATION_TOKEN="$IRRIGATION_TOKEN" \
  --set-string secret.data.SOAK_SENSORS_TOKEN="$SENSORS_TOKEN" \
  --set-string secret.data.SOAK_YIELDS_TOKEN="$YIELDS_TOKEN"
```

Option 2: create the Secret yourself and point the chart at it.

```bash
kubectl -n soak create secret generic soak-tokens \
  --from-literal=SOAK_IRRIGATION_TOKEN="$IRRIGATION_TOKEN" \
  --from-literal=SOAK_SENSORS_TOKEN="$SENSORS_TOKEN" \
  --from-literal=SOAK_YIELDS_TOKEN="$YIELDS_TOKEN"
helm install soak ./soak -n soak --set secret.create=false --set secret.name=soak-tokens
```

The cluster needs Flux and the `ds2charts` GitRepository in the `ds2` namespace.
The DS2 sandbox already has both.

## Run the image locally

```bash
docker run --rm -p 8010:8000 --env-file .env.local soak:1.0.0
curl -s localhost:8010/healthz
curl -s localhost:8010/api/status
```
