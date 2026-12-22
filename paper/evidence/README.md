# TCSI revision experiment evidence

These snapshots support the December 2026 revision. They are separate from generated `scale_results_paper/` outputs, which `make paper-clean` can remove.

| Manuscript result | Evidence | Run and analysis scripts |
| --- | --- | --- |
| Independent contact expiry and guarded coverage gap | `handover_pilot_orbstack.csv` | `scripts/orbitgraph_run_pilot_1214.py`, `scripts/orbitgraph_observe_1214.py`, `scripts/orbitgraph_guarded_gap_1214.py`, `scripts/orbitgraph_report_1214.py` |
| Update timing and incremental installation, Fig. 5 | `priority2_ablation_orbstack.csv` | `scripts/orbitgraph_priority2_trials.py`, `scripts/orbitgraph_priority2_summary.py`, `scripts/orbitgraph_plot_priority2_dec15.py` |
| Control-plane scaling and modeled delivery | `priority3_emulation.csv`, `priority3_offline_scale.csv`, `priority3_delivery_sensitivity.csv` | `scripts/orbitgraph_p3_*_dec15.py` |
| OpenSN replay of the 27-node swap | `priority4_opensn/summary.csv`, `plan.json`, and the per-run timing and probe files in that directory | Replay and analysis scripts in `priority4_opensn/`. OpenSN commit `548b243355c61d62ef06d7cca53c018b1ec8ac00`. |
| Submitted figure audit | `priority5_submitted_audit.json` | `experiments/audit_submitted_results.py` |

Run the archived scripts from the repository root. Some analysis scripts require the original revision run directories and `/tmp` console logs. The OpenSN runner uses the pinned upstream link implementation in a Linux environment with network namespace support.

The larger P1–P3 run directories and console logs are archived separately. See the shared review tracker for the audit status. Use the tracked CSVs as read-only snapshots. For a fresh paper sweep, pass an output directory under `runs/`, for example `make paper-5x5 PAPER_OUT=./runs/paper-sweep`. Pass the same `PAPER_OUT` to later sweep and plot targets.

The submitted-run archive was recovered from the adjacent `orbit-graph-rl` checkout and copied to `runs/priority5-recovered/submitted-run-archive.tar.gz`. Its SHA-256 is `5922b80672d6f2788c3dc83e2f8b242db88cf8301c57fb59929948e062568346`. The archive stays outside Git. Run `python -m experiments.audit_submitted_results runs/priority5-recovered/submitted-run-archive.tar.gz` to reproduce the figure hashes, sample counts, and ping denominators. With the archive's probe logs and event snapshots extracted under `runs/priority5-recovered/orbit-graph`, pass that directory as `--extracted` to verify the archived outage rows against the underlying measurements.

On OrbStack, run `python -m experiments.run_priority5 --gap-only`, then `python -m experiments.run_priority5 --pilot`, then `python -m experiments.run_priority5`. The full sweep validates both 66-node gap controls and skips trials with completion records under `runs/priority5-verified/`. Earlier `runs/priority5*` folders contain diagnostic trials. The current runner disables the Docker management interface, blocks fallback through any Docker default gateway for emulated ground addresses, and verifies the outgoing link interfaces are down or absent before recording teardown.

Retried trials use new attempt directories. `python -m experiments.summarize_priority5 runs/priority5-verified runs/priority5-verified/summary` can summarize completed trials while the batch is running. The full runner writes candidate figures under `runs/priority5-verified/candidate_figures` for review before manuscript replacement.

The manuscript's eight scaling-sweep figures use the corrected 120-trial batch. To reproduce them after the sweep, regenerate its summary with the command above and run `python -m experiments.plot_results --in-dir runs/priority5-verified/summary --out-dir runs/priority5-verified/candidate_figures`. The phase-loss figure marks 125 local no-route attempts separately from measured packet loss. The coverage-preserving ECDF uses one worst outage per repetition, with 50 repetitions for each mode. The coverage-gap plot uses ten repetitions per mode at 66 nodes. The archived submitted-result audit records why the original ECDF contained 49 OSPF observations.

The corrected run archive records the configuration and invocation in each attempt's `base_config.json` and `inputs.json`. The generated BIRD configurations are under `artifacts/conf/bird-*/B*.conf` in the OSPF attempts. All archived configurations use a one-second Hello interval and interface cost 256. The continuous-probe event parser is in `experiments/outage.py`. The two-second cadence comparison uses a separate event-entry anchor in `experiments/summarize_priority5.py`.

For the submitted-figure hash check, pass `--figures` pointing to the `paper/figures` tree from commit `d3e5540`, which predates the figure replacement. The current manuscript figure files contain the corrected sweep.
