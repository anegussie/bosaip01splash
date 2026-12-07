# Splash documentation

These documents run from using Splash to working on it:

- [Server](server.md): building and running Splash, its server's options, where
  models are kept, API model aliases, reasoning and thinking settings, agent
  launchers, and upgrading.
- [API](api.md): the endpoints, request fields and limits, sampling, streaming,
  tool calls, structured output, images and PDFs, status and errors.
- [Models](models.md): the model formats Splash loads, drafts, vision, chat
  templates, local model files and Splash packages.
- [Internals](internals.md): the code's boundaries, installation, weight
  loading, kernels, sparse attention, Neural Engine prefill, host steps,
  residency, admission and eviction, sliding windows, the disk tier, the native
  protocol, and failures.
- [Validate](validate.md): the checks, the release check and local benchmarks.
- [Package](package.md): the release archive and bottle, the desktop app, its
  updates and releases, and private test releases.
- [Performance](performance.md): measurements, option-20 Mac planning
  estimates with prefill and generation TPS, and how they were derived.
- [Qwen4 launcher option 27](qwen4-option27.md): setup on a 16 GiB Mac, the
  expert and KV memory split, Pi and OpenCode defaults, and performance logs.
- [Interactive Tutorials Hub](slides/index.html): math-first self-contained
  browser course with cross-deck search across all 118 slides (6 decks), automatic
  resume progress tracking, interactive **Trace One Prompt** request call stack,
  role-based playlists, uniform `Hide Code (C)` + print-to-PDF support, and an
  offline verifier (`python3 docs/slides/check_slides.py --update-index`):
  - [Math Behind Splash: SWE Primer, Proofs &amp; Eq &harr; Code](slides/math-foundations-tutorial.html):
    16-slide math-first starting point for software engineers: symbol-to-array
    primer, Qwen4 tensor-shape ledger, per-topic systems analogies &amp; failure modes,
    Roofline/GDN/RoPE/Split-KV/MoE/rejection/wave derivations + 4 labs (2&times;2 &amp;
    bf16 router-flip stepper, live Equation &harr; Metal Code synchronizer,
    Roofline/Coupon, Split-KV/GDN stability).
  - [Metal Kernel Optimizations &amp; Architecture Tutorial](slides/kernel-optimizations.html):
    54-slide deck &amp; searchable 31-file codebase directory covering Splash's
    5-layer stack, Metal register/INT8/MoE/GDN/QSA kernels, Option 27 Passes 1–3,
    math-first symbol maps, and Mac hardware scaling.
  - [Quantization Formats &amp; In-Register Decode Tutorial](slides/quantization-and-roofline-tutorial.html):
    10-slide bit-level walkthrough of `quant_formats.h`, ABI/image contracts
    (`QuantFormat.h`, `GgufImage.hpp`), interactive Bit Block Inspector, Bandwidth
    Roofline &amp; Weight Footprint Calculator.
  - [Write Your First Metal Kernel Workshop](slides/metal-kernel-workshop.html):
    14-slide practitioner walkthrough with Linear Algebra paired alongside ABI
    structs, interactive GDN Equation &harr; Code highlighting, C++ `CommandGraph` ops,
    and 3 GPU labs (TGM Occupancy, 32-Lane SIMD Butterfly &amp; Memory Ladder,
    and Spot the Real Kernel Bug).
  - [DFlash2 Speculative Tree &amp; ARC Memory Governor Tutorial](slides/speculative-and-memory-tutorial.html):
    14-slide walkthrough + interactive Tree Verify TPS Simulator, Live ARC
    `scan_` Cache Simulator, and verbatim `VerifyTree.h`/`MemoryGovernor.hpp`/`SlotRecycler.hpp`
    contracts.
  - [ANE Hybrid Prefill &amp; Mid-Command Host Steps](slides/ane-and-host-steps-tutorial.html):
    10-slide deep dive into Walsh-Hadamard `H(Dx)` outlier dispersion, zero-copy
    `IOSurface` packing, `SharedEvent` handoffs, and `coherent(system)` CPU host
    steps + 2 interactive labs.

Building from source needs Apple Silicon with macOS 26.4+, Xcode 26 or newer,
Python 3.12–3.14, and a Metal 4 compiler with `uint4b_format` tensor support.
The macOS 26.2 SDK can compile the host code, but Xcode 26.2's default Metal
component cannot compile the kernels; select a newer Metal toolchain when
using that SDK. Packaged users need none of these development tools.
