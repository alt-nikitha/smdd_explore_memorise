# Hosted Boltz-2 and ADMET-AI services (issue #2)

Researched 2026-11-10. Primary sources only (vendor docs, official repos, PyPI). Items I could not verify from a primary source are marked UNVERIFIED.

## Verdict

- **Boltz-2:** hosted APIs exist (Boltz's own API, and NVIDIA's NIM trial endpoint). Neither is a drop-in match for the benchmark's outputs except the NVIDIA NIM, which returns `affinity_pred_value` and `affinity_probability_binary`. Boltz's own API does not document those fields. Hosting is only worth it if local GPU is unavailable.
- **ADMET-AI:** the only hosted service is a browser web server. No REST API is documented. Run locally via pip (CPU, MIT).

## Boltz-2

### Reference semantics (what the benchmark expects)
- Boltz repo (https://github.com/jwohlwend/boltz): `affinity_pred_value` = log10 of IC50 with IC50 in micromolar; `affinity_probability_binary` = 0-1 probability the ligand is a binder. MIT license.
- PyPI (https://pypi.org/project/boltz/): latest `boltz` is 2.2.1 (2025-09-08). This is the benchmark's pinned version.

### Option A: NVIDIA Boltz-2 NIM (build.nvidia.com trial endpoint, or self-hosted container)
- Docs: https://docs.nvidia.com/nim/bionemo/boltz2/latest/inference.html, https://docs.api.nvidia.com/nim/reference/mit-boltz2
- API: `POST /biology/mit/boltz2/predict`. Affinity enabled per ligand with `ligands[].predict_affinity=true`; only one ligand per request may have it, and it increases runtime.
- Response `affinities[ligand_id]` contains `affinity_pred_value` ("predicted log(IC50)"), `affinity_pic50`, `affinity_probability_binary` (0-1), plus per-ensemble-model variants.
- Output match: field names match the benchmark. The NIM page does not state log base or uM; assuming it follows upstream Boltz (log10, uM) is plausible but UNVERIFIED for the NIM. NIM docs version is 1.10.0; which upstream boltz version it wraps (vs 2.2.1) is not stated in the pages I read, so numbers may differ slightly from 2.2.1.
- Limits: max 4096 residues/chain, 12 polymers, 20 ligands per request.
- Cost / rate limits: the hosted endpoint is described as "trial service governed by the NVIDIA API Trial Service Terms of Use". I found no rate limit or credit numbers on the pages I could read. UNVERIFIED (check build.nvidia.com and the trial terms).
- Self-hosting the NIM needs a >=48 GB GPU (A100/H100/L40S etc.), 12 CPU cores, 64 GB RAM (https://docs.nvidia.com/nim/bionemo/boltz2/latest/support-matrix.html). License terms not on that page. This is no easier than running Boltz locally.

### Option B: Boltz API (api.boltz.bio), run by the Boltz team
- Docs: https://api.boltz.bio/docs ; guides at /docs/api/guides/{costs,errors,predictions,concepts}/index.md
- API: REST under `/compute/v1/predictions/structure-and-binding` (Start/List/Retrieve/Delete/Estimate Cost), Python SDK and CLI. Model id in docs: `boltz-2.1` (not 2.2.1; no mapping to the open-source package version is documented).
- Output match: poor. Binding results are `binding_confidence` (0-1, "combining affinity probability with structural quality") and `optimization_score` (0-1, relative ranking within a run). The docs do not expose `affinity_pred_value` (log10 IC50 uM) or `affinity_probability_binary`. These cannot be substituted for the benchmark's metrics without validating.
- Cost: billed by measured compute; no public rate card in the docs (examples are "illustrative, not a price quote"). `estimate-cost` endpoints give per-input estimates. New accounts "are granted credits" for free testing (quickstart page, amount not stated). Test-mode keys return synthetic results, free. A third-party blog snippet quoted "$0.025 per prediction"; I did not verify this from a Boltz primary source, so treat as UNVERIFIED.
- Rate limits (https://api.boltz.bio/docs/api/guides/errors/index.md): 100 requests per 10-second sliding window per organization; 429 with `Retry-After`; queue caps 5,000 pending predictions per org, 1,000 per workspace. Higher limits via support@boltz.bio.

### Other
Neurosnap and AWS Marketplace listings of Boltz-2 appeared in search; I did not read their primary docs, so no claims made.

## ADMET-AI

- Repo (https://github.com/swansonk14/admet_ai): MIT. `pip install admet-ai`; Python API `ADMETModel().predict(smiles)` returns dict (one SMILES) or DataFrame (list); CLI `admet_predict`; local web server via `pip install admet-ai[web]` + `admet_web`. A Dockerfile exists.
- PyPI (https://pypi.org/project/admet-ai/): 1.0.0 (2023-12-04), 1.1.0, 1.2.0, 1.3.0, 1.3.1, 1.4.0 (2025-09-16), 2.0.0 (2026-02-17), 2.0.1 (2026-02-22). `requires-python >=3.11` on latest. The repo README states `main` is v2 (Chemprop v2, no RDKit fingerprints) and v2 predictions will not exactly match v1; v1.4.0 is available at a specific commit. So pin `admet-ai==1.4.0` (or 1.x) to match the benchmark.
- Hosted: https://admet.ai.greenstonebio.com/ is a browser web server (the paper's server is based on v1). Limit 1,000 molecules per submission; no documented API, rate limits or ToS; results downloadable as CSV via a button; uploaded molecules are not kept. Free. Because it is v1-based it would match the benchmark's v1.x semantics, but there is no documented programmatic access, and scripting the form is fragile and not endorsed.
- Output match: the same models back the web server and the pip package (classification = probabilities, regression in dataset units). I did not verify the exact column names for hERG/BBB/solubility/CYP3A4/clearance/Caco2/PPB/AMES from a primary source; take them from the package output of the pinned version.
- Recommendation: run locally on CPU; hosting adds nothing.

## Recommendation for the benchmark
1. ADMET-AI: local, pinned `admet-ai==1.x`.
2. Boltz 2.2.1: run locally if a GPU is available. If not, the NVIDIA NIM endpoint is the only hosted option returning the same fields; validate a handful of ligands against local 2.2.1 first (version and unit equivalence unverified). Boltz's own API is not suitable for these metrics.

## Open items
- NVIDIA trial credits, rate limits and terms (build.nvidia.com, API Trial Service Terms).
- Which upstream boltz version NIM 1.10.0 wraps; whether `affinity_pred_value` is log10 uM there.
- Boltz API price list and mapping of `boltz-2.1` to open-source versions.
