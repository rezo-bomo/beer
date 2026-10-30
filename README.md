# Beer 0.1.0-dev.3

Beer has now rendered three frames submitted by ARM64 code running in a real iOS 14 restore environment. The path is:

**iOS 14 test executable -> Beer guest Metal source API frontend -> bidirectional QEMU UART -> MSL source translation -> validated SPIR-V -> Vulkan -> Intel UHD Graphics.**

The guest waits for the host's acknowledgement after Vulkan fence completion and readback verification. It then reports `MTLCommandBufferStatusCompleted`. The host checks center/background pixels, distinct frame hashes, shader-source integrity and the QEMU socket peer. No CPU rasterizer is used to generate the triangle.

**This is Beer's limited replacement Metal implementation. It does not run Apple's Metal.framework or the archived Intel macOS driver, and it does not establish that arbitrary Apple Metal applications or the iOS UI work.** The actual Apple Objective-C runtime, CoreFoundation and libSystem run inside the guest. Only the Beer test frontend, executable and their trusted code hashes are added to a separate ramdisk copy.

## Reproduce the iOS guest proof

```bash
/home/rezo_bomo/beer/bin/beer guest-triangle
```

Allow roughly half a minute for the guest to boot. A host window shows the GPU frames submitted by the guest. The test renders three orientations, saves PNGs and the trace, verifies completion, then stops the VM. Its default output is a new timestamped directory under `/home/rezo_bomo/beer/run/ios-metal-proof/`.

For headless capture:

```bash
/home/rezo_bomo/beer/bin/beer guest-triangle --headless
```

Use `--output /absolute/new/folder` for a specific new capture directory. An existing directory is rejected to keep runs separate. This command uses isolated copied base disks and QEMU snapshot mode. It does not need the companion VM, a completed iOS restore, or software-rendering patches to the system image.

The guest test prerequisites are already staged in this installation: the pinned emulator and firmware, local cross compiler/linker, pyasn1 venv, HFS helper, and clean pre-restore disk copies. The source-only archive does not include Apple firmware, guest system libraries or a ready-made iOS image.

## Native Linux moving triangle

```bash
/home/rezo_bomo/beer/bin/beer triangle
```

This is the native Linux Metal source API test. It runs continuously at a target 60 frames per second. **S** saves a BMP capture under `/home/rezo_bomo/beer/run/triangle`; **Esc** closes it. The desktop launcher is `/home/rezo_bomo/beer/Beer-Triangle.desktop`.

```bash
/home/rezo_bomo/beer/bin/beer triangle --headless
/home/rezo_bomo/beer/bin/beer triangle --frames 180
/home/rezo_bomo/beer/bin/beer doctor
/home/rezo_bomo/beer/bin/beer test-metal
```

The GPU default is **Intel UHD Graphics**. Native, guest, and system tests can select another hardware Vulkan device with `--gpu`. Software Vulkan devices are rejected by default.

## Coverage and evidence

The native frontend covers shared vertex buffers (`contents`, lengths and offsets), `setVertexBytes`, viewport and scissor state, source library/pipeline/texture creation, a clear/store pass, one three-vertex draw, completion and RGBA8 readback. Shared float binding 0 lowers to a Vulkan push constant. See `src/beer-metal/API-COVERAGE.json` for precise limits.

The guest frontend currently implements the narrower path used by its triangle: source-library/pipeline/texture creation, one clear/store pass, a float `setVertexBytes` binding, triangle draw, command submission and host-acknowledged completion. Guest buffers, viewport/scissor commands and guest texture readback are not implemented. Native coverage must not be assumed to exist in the guest.

The MSL compiler supports one vertex/fragment pair, float/vector varyings, `vertex_id`, one float `buffer(0)`, fixed arrays and scalar/vector expressions. Unsupported shader features fail; there is no fixed-shader substitution. AIR/metallib decoding, full Apple framework binary ABI, CoreAnimation/IOSurface integration, compute, texture sampling and general resource management remain open.

Twelve native hardware integration tests passed with Vulkan validation enabled, including changed MSL output and negative cases. The iOS round trip passed repeatedly with three distinct frames, checked pixels and guest completion acknowledgements. Eight ASR mock-transport tests cover partial sends, stalled sends, errors and checksum framing. Reports are in `logs/metal-verification.json`, `logs/ios-metal-vulkan-proof.json` and `logs/asr-fix-build-and-tests.log`.

## Full iOS restoration and UI

A KVM Linux USB companion was prepared and detected the emulated iPhone. The full restore reached ASR filesystem transfer, but failed: a retry in the restore tool skipped a 131072-byte source block. The failed guest's decompression bytes matched the source exactly one block ahead. The repair handles partial sends, avoids skipping data, uses checksum framing only when negotiated, and returns failure when transfer is incomplete. Its eight transport tests pass. A later restore boot hit a kernel data abort before this repair could be validated end to end.

The incomplete virtual disk set is preserved as `state-incomplete-restore-2026-10-29`; the active `state/` was restored from the clean pre-restore backup. The full restore is not reported as successful. No iOS UI boot has been verified. Software-rendering dyld patch tools were researched and built but were **not applied**: the requested proof required the Metal-to-Vulkan route.

The emulator also includes the simulated-SEP unencrypted lab configuration and reviewed Linux restore fixes for display scanout, A13 interrupts and NVMe completion delivery. Their source revisions and backups are recorded in `logs/linux-restore-patch-provenance.json`. Upstream copyrights and licences remain in place.

## Source and rebuilding

Active source: `/home/rezo_bomo/beer/src/beer-metal`.
Original mounted project copy: `/media/rezo_bomo/WinStorage/Codex/metal-qemu-research/engine`.

```bash
python3 /home/rezo_bomo/beer/src/beer-metal/tools/bootstrap.py
/home/rezo_bomo/beer/bin/beer build-metal
/home/rezo_bomo/beer/bin/beer test-metal
```

The local dependency bootstrap extracts Ubuntu packages into Beer's `toolchain/` without changing installed system packages. `toolchain/packages.json` records downloaded package hashes. Native source changes trigger rebuilding and invalidate old verification status. `guest-triangle` rebuilds its guest code and prepares a separate ramdisk copy each time.

## System integration experiment (2026-10-29)

The full iOS 14 restore completed. Experimental system Metal factory interception
and a guest APFS installer are in `src/beer-metal/guest/system/README.md`. The clean
restore and disposable test disks are kept separately. No boot screen or lockscreen
has been verified through Beer. The AMD driver remains in a failed runtime-resume state. Intel hardware Vulkan is
now the default and has passed native tests and both guest rendering probes.

The full-system probe calls Apple's Metal factory and uses Apple's real Metal
descriptor classes. Beer now handles the required `functionType` metadata, and
three probe draws have rendered on Intel. These are triangle captures; the boot
logo and lockscreen remain unverified.
