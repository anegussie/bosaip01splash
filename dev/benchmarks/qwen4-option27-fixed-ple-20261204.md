# Splash option 27 fixed n-gram cache experiment

Same Qwen4-35B-A3B UD-IQ3_XXS build and DFlash2 draft, INT8 KV, one lane,
9 GiB Metal limit, 3 GiB SSD quota, automatic verify rows and thinking off.
Baseline was tested before the candidate on the same Mac. Each profile
ran one cold 29,956-token request and one 59,921-token appended turn.
Both 60K turns reused 29,920 tokens. Splash reported fair thermals and
warning pressure during both arms. All four functions passed the same
independent fixtures. Three responses hit the 512-token cap, which
truncated their trailing example assertions.

| Profile | Workload | Reused tokens | PP tok/s | Decode tok/s | Expert MB/output token | TTFT s |
|---|---|---:|---:|---:|---:|---:|
| baseline | 30K | 0 | 523.7 | 28.6 | 192.4 | 58.20 |
| baseline | 60K | 29,920 | 473.1 | 29.8 | 176.5 | 64.09 |
| candidate | 30K | 0 | 674.2 | 31.4 | 174.3 | 45.09 |
| candidate | 60K | 29,920 | 471.2 | 29.8 | 174.2 | 64.34 |

60K PP counts only the uncached suffix. Expert bytes include read-ahead
and count cumulative reads, including repeated reads of the same weights.

The candidate added 118.9 MiB to the expert store and increased slots from
1,302 to 1,387. The n-gram row cache stayed exactly 208,142,336 bytes.
Planned resident context fell from 155,633 to 139,249 tokens. The server
context stayed at 284,128. There is one sample per case, and the rollout
order and output variation can affect throughput. The 30K response had
494 baseline tokens and 512 candidate tokens. The two 60K responses each
had 512 output tokens.

The installed and repository launcher apply this split for the default
9G / 3G / automatic context profile, with explicit memory overrides
retained. Cold and cached requests passed on the live server.

## Metal and filesystem trace

An 18-second Instruments recording covered prefill and most of the decode
of a separate short coding request. The trace includes its completed
GPU activity from the first to last recorded interval for the Splash
native process. The report merges overlapping intervals before summing.

- Splash compute intervals covered 15.84 s of a 17.30 s span (91.6%).
- Filesystem read calls covered 16.06 s of that span. 14.73 s overlapped Splash GPU activity, and 1.34 s did not.
- The detailed disk operation table was empty and recorded filesystem
  paths were unlabeled. GPU command events had no repack kernel labels.
  Filesystem syscall overlap does not measure SSD service time or identify
  which read blocked a dependent GPU pass. Read-ahead stays at its default.

Raw traces, request bodies, status snapshots, and counter deltas were
kept on the benchmark machine.

## Client reasoning defaults

In Pi's global settings, set the `modelThinkingLevels` entry for
`splash-local/qwen4-35b-a3b-iq3-xxs-splash` to `low`.
Use `--thinking off` to reproduce the benchmark.

The runtime OpenCode profile `local-llama/qwen4-35b-a3b-iq3-xxs-splash`
defaults to reasoning effort `none`. The `thinking` variant selects `low`.
