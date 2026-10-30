# Experimental iOS system Metal provider

This is an incomplete system-integration experiment, not a working iOS UI renderer.
No boot screen or lockscreen has been verified through Beer.

The clean, fully restored iOS 14 18A5351d disk remains in
`ui-lab/full-boot-low-memory/state`. All installation attempts target a separate
`ui-lab/system-metal-hook/state` copy. Do not point these scripts at the clean disk.

`build_provider.py` compiles the existing Beer guest source-API subset without
redefining Apple's Metal descriptor classes. The factory is exported under a
Beer-specific name. Unknown device selectors log an error and terminate the caller;
they are not silently reported as supported. General compiled-shader coverage,
sampled/private textures, IOSurface and CoreAnimation rendering are incomplete.
The independent compiled subset and its guest probes are described below.

`prepare_installer.py` makes a separate signed research ramdisk. Its installer uses
the guest APFS driver to allocate `/usr/lib/libBeerSystem.dylib`. The installer is
ad-hoc signed with disk-access entitlements for the research VM and added to that
ramdisk's separate trust cache. Host privileges are not involved. Boot it with
auto-boot enabled and `rd=md0`, without NAND reformat mode; otherwise NVMe can expose
only a dummy device. Installation must print `BEER_INSTALL PASS`, then the VM must
be shut down before the offline step.

`make_hook.py` generates an ARM64 cache patch for one pinned cache UUID. It refuses
an unexpected factory instruction or occupied header padding. It redirects Apple's
`MTLCreateSystemDefaultDevice` to a trampoline which calls `dlopen` and `dlsym` on the
Beer provider. The trampoline preserves callee-saved registers and uses PAC return
instructions. It returns nil on load failure. The original graphics backend is not
changed to software rendering.

`install_test.py` verifies the installed dylib, prepares forward/reverse diffs and
uses the checked APFS extent helper to apply and fully verify the cache patch. It
also writes a separate augmented **system** trust cache. It never runs the software
rendering patcher. A factory hook alone does not prove a UI frame reached Vulkan.

The provider installer completed successfully, and the offline cache hook was fully
verified. Two full-system probe boots reached Apple's Metal factory, loaded Beer, and created a
Beer device and command queue. The caller was the probe only, and no UI frame was
submitted to Vulkan. The framebuffer remained black. The full 4 GB file-backed
RAM test hit a guest kernel spinlock timeout before the probe.

The first attempt to reuse Apple's `libMTLCapture.dylib` was refused because it is
APFS-compressed. That method was abandoned without writes; Apple libraries are now
preserved. The RAM-disk installer must have its own disk-access entitlements; root
alone was denied by iOS system policy.

The AMD device developed a host runtime-resume failure on 2026-10-29 at 17:50:16:
`sdma0 test failed (-110)`, `amdgpu_device_ip_resume failed (-110)`. The native
regression test consequently failed device selection. No software fallback is used.
The earlier AMD GPU proof remains historical; do not treat it as current validation
of these system changes.

The system uses `/System/Library/xpc/launchd.plist`; adding only a LaunchDaemon
file is insufficient. The installer now adds the probe to this cached configuration
and redirects SpringBoard/backboardd stdout/stderr to separate files under
`/private/var/tmp/beer-<service>.{stdout,stderr}.log`. Redirecting these mobile-user
services to `/dev/console` produced launch exit status 78; the file-based diagnostic
boot observed a running backboardd instead (with an earlier signal 11 termination
recorded). Logs and crash reports must still explain that separate failure. The
probe uses the existing liblaunch API for GetJob/StartJob diagnostics; it does not
require the absent `/bin/launchctl`. Provider failures use exit 86 and per-process
`/private/var/tmp/beer-metal-<pid>.log` files to distinguish them from launch exit 78.

Repeat the isolated experiment with:

```sh
/home/rezo_bomo/beer/bin/beer system-metal-test --duration 360 --memory 3G --cpus 4
```

`--memory 4G --file-backed-ram` is available for investigation; the completed test
with that configuration panicked in the guest. The runner prevents concurrent tests,
records kernel panics separately from QEMU's exit status, and deletes its RAM backing
file after shutdown. `beer doctor` distinguishes the successful restore and factory
probe from the unverified UI, and reports the current AMD runtime status.

## Intel hardware rendering (2026-10-29)

The AMD failure is bypassed using Intel UHD Graphics (`0x8086:0x8a56`) via hardware
Vulkan. `beer.json` stores the default selector, and `--gpu` propagates through
native, guest and full-system bridge launchers. Software Vulkan devices remain
rejected. GPU names in the guest frontend are no longer hardcoded to AMD.

The full-system render probe initially exposed a missing `MTLFunction.functionType`
method. The guest library now derives vertex/fragment metadata from declarations
in its supported MSL subset, ignoring comments and function bodies and rejecting
unknown/duplicate entries. AddressSanitizer/UndefinedBehaviorSanitizer checks cover
that scanner. Apple's real pipeline descriptors now accept the functions, and three
full-system probe draws completed on Intel with distinct GPU readbacks and guest
completion acknowledgements. No UI frame has been verified.

The metadata follows Apple's documented
[`MTLFunction.functionType`](https://developer.apple.com/documentation/metal/mtlfunction/functiontype)
contract. Full Metal compatibility, compiled libraries, textures, and IOSurface
presentation are still pending.

## Broker and compiled-shader investigation

The system provider now submits one RPC per command buffer through
`/private/var/run/beer-metal.sock`. A root broker owns the console UART, accepts
root or mobile callers, and correlates each host reply with a broker token. A
stale GPU completion cannot satisfy a later caller. The host transport test
exercises 16 KiB fragmented requests, console noise, stale replies, explicit
errors, and UID rejection. The installed ARM64 broker was also exercised in iOS:
both root and UID 501 completed three Intel hardware GPU draws, including the
mobile probe's own completion acknowledgements. These are probe frames, not UI.

The fifteen-minute unmodified-renderer boot remained black without a guest
kernel panic. Its last stackshot shows Launch Services seeding completed and
SpringBoard in `checkInAndWaitForDataMigration:`. A CoreLocation migration was
waiting through locationd/analytics on unavailable cellular services. The separate
compatibility experiment selects only Inferno's `LibTelephonyUtilDynamicPatches`,
plus expanded loader-error diagnostics in the existing Beer factory trampoline.
It does not select the patcher's rendering changes. Forward/undo records and
whole-cache hashes are checked by the offline APFS helper. The optional
`baseband-loader-compatibility/manifest.json` must say `verified` before a boot.

QuartzCore's actual library contains 123 functions whose version metadata records
AIR 2.3 and MSL 2.3. The source probe's MSL 1.2 option is not the compositor's
shader-version requirement. A pinned metal2vulkan checkout
(`219f01365dc4c8eb346816c405b5b17403793764`) translated a selected vertex/fragment
specialization from that library and passed Vulkan 1.2 SPIR-V validation under a
20-second / 500 MiB isolated worker cap. This was offline translation with supplied
test constants and a vertex descriptor; the compiled-shader path is not integrated
into Beer's guest renderer and no UI compatibility follows from this result.

`run_test.py` accepts an experiment-local `stop-requested` file to capture the
framebuffer and shut down the run early. The runner also refuses a live installer
QMP socket and records loader errors, broker UIDs, and observed duration.

ARM64e system callers initially refused the ARM64-only provider with `not a
compatible arch`. `build_provider.py --universal` now builds separate ARM64 and
ARM64e implementations and joins their signed slices. ARM64 uses the existing
Clang 18/LLD path; ARM64e requires Clang 21.1.8 and cctools ld64 956.6. The latter
uses explicit exports in generated, host-only SDK link stubs and refuses unresolved
symbols. These stubs are never installed: the guest supplies the real Apple
Objective-C, CoreFoundation and system libraries. The installer trust cache includes
each slice's own CodeDirectory hash. A universal binary being built and installed
does not yet prove it works in the compositor.

The trampoline uses `blraaz` for the function pointer returned by `dlsym`, whose
arm64e implementation signs code pointers. The optional
`ptrauth-hook-compatibility/manifest.json` journals this additional verified cache
layer. UART corruption can occur when kernel console output interrupts a command;
the bridge requests an identical-packet retransmission on a CRC/length failure,
bounded by the broker's retry count and deadline. It never submits the corrupted
command to Vulkan.

## Real UI callers and queue integration (2026-10-30)

The universal provider and authenticated trampoline have now been exercised by
the actual ARM64e `backboardd`, alongside icon and migration services. This proves
the loader/ABI entry path, not UI rendering. The first backboardd failure was
`BGQueue.setLabel:`. Queue labels now have copying ownership, queues retain their
device, and the root/mobile probes check identity, label lifetime, and nil clearing.
The subsequent 15-minute boot completed six Intel GPU probe frames without a
kernel panic, but its display stayed black and backboardd stopped at the private
`setSubmissionQueue:` method.

Read-only inspection of the pinned cache's `_MTLCommandQueue` implementation shows
that this setter retains the selected dispatch queue and submissions run on that
queue. Beer retains the selection and runs its actual transport/fence operation
using `dispatch_sync_f`; no successful GPU completion is fabricated. The updated
probe selects a dispatch queue, releases its caller reference, submits three GPU
frames, then clears the selection. A short diagnostic boot confirmed that real
backboardd passed this setter and reached `setCompletionQueue:`. It ended before
the probe draws completed; a longer follow-up verified both root/mobile probes.

Completion-queue support retains the selected queue and copies command-buffer
completion blocks. Callbacks execute in registration order on that queue after
the actual transport reports success or failure; a successful callback status
requires the host fence acknowledgement. The probe checks callback status, order,
and queue-specific context. Both root and mobile probes passed: six Intel GPU
frames, two ordered callbacks per frame on the selected queue, no transport
errors, and no kernel panic during the 260-second diagnostic run. Actual
backboardd passed both queue setters and next requested depth/stencil state.

The depth/stencil implementation currently accepts only Always/no-depth-write
and Always/Keep stencil on both faces, which exactly matches the Vulkan
backend's disabled depth/stencil state. Active configurations are refused with
a diagnostic. The probe exercises that refusal and renders with disabled state.
Both root/mobile probes verified this path with six Intel frames, and real
backboardd requested and accepted the disabled state. It then queried
`supportsMemorylessRenderTargets`, which Beer now answers false. The error
completion test also verified one callback with Error status for a command
rejected before any GPU submission.

The device answers feature-set/family queries conservatively: it implements no
complete advertised family. Compiled shader libraries, IOSurface resources, and
presentation remain necessary work before a Beer-rendered boot logo can be claimed.

Before each normal boot, `verify_runtime.py` reads back the three installed Beer
binaries, checks their complete SHA-256 hashes against the prepared payload, and
checks that every architecture's CodeDirectory hash is included in the prepared
trust-cache manifest. It records payload verification separately from UI results.

After a boot exits, `capture_diagnostics.py` reads the committed Beer per-process
and service logs. The runner includes callers and unsupported selectors from
those files, because mobile/UI callers cannot reliably write the UART. A live
inspection explicitly pauses the VM for its read and resumes it in a `finally`
block. These read-only snapshots may lag guest memory.

The constant-buffer allocation policy reserves 256-byte slots. The read-only
Intel Vulkan capability query measured a 64-byte uniform-offset requirement,
which those slots satisfy. `newLibraryWithFile:error:` currently records the
requested path and returns nil plus a real CFError/NSError in the
`BeerMetalTranslationError` domain. This is a diagnostic refusal, not compiled
library support. The offline metal2vulkan experiment remains separate.

The process/launchd diagnostic probe now runs after rendering: process enumeration
was observed delaying the graphics proof while backboardd repeatedly aborted.
Failed system command buffers expose a CFError/NSError instead of a nil error.
The final 541-second guest run verified the non-nil error, failure callback,
success callbacks, disabled depth state, and six Intel GPU frames across root
and mobile. No kernel panic or transport errors were observed; backboardd still
restarted at the compiled-library refusal and the framebuffer stayed black.
Startup remained slow after moving enumeration, so that change did not remove
the entire delay.

A separate consumer of metal2vulkan-runtime at the pinned revision executed its
owned compiled-AIR fixture on Intel hardware: a render pass, six vertices, a GPU
blit/readback, and checks of all 65,536 pixels passed. The isolated process used
about 68 MiB sampled resident memory and 0.22 seconds; Vulkan validation reported
zero errors with the locally extracted Khronos 1.4.366 layer. The older 1.3.275
layer had rejected newer formats/extension structures during device setup. The
runtime records its native precision/degradation notices. This host-only test
neither executes QuartzCore's shader nor implements the guest compiled-library
path. The original upstream checkout remains unchanged on development.

## Current compiler direction

The metal2vulkan evaluations above are historical experiments. Per the project's
direction, that checkout is now study material only. The independent compiler in
`../../air/` uses Beer's own metallib reader, AIR metadata parser and SSA lowering,
with generic LLVM disassembly/verification and glslang/SPIR-V tools. It does not
import, link or execute metal2vulkan. The current host suite passes 23 checks and
600 measured Intel frames. It includes typed indexed/named function constants,
defined queries, generic static initialization, conditional interfaces, and basic
half arithmetic/conversions/varyings. Half values use GPU float32 operations with
binary16 rounding; this does not claim bit-exact Apple math. Detailed scope is in
`../../air/README.md`.

The guest now opens metallib containers, lists function names/types, copies real
Apple `MTLFunctionConstantValues` through their own accessors, and sends a separate
pipeline-preparation RPC to the host. A supported pipeline is accepted only after
the independent compiler and real Vulkan pipeline creation succeed. Draw RPCs
require the prepared artifact, submit to Intel, and acknowledge actual fence
completion. Missing required values and unsupported descriptor contracts return
NSError. This remains a narrow implementation; returning function metadata does
not mean arbitrary library execution works.

Known local library mirrors are matched to guest container length/CRC. These are
trusted research inputs: CRC is not authentication. Selected host modules are
SHA-256-checked and LLVM-verified before compilation. The owned installed test
libraries receive complete-file SHA-256 readback checks before a boot, alongside
each signed Beer binary and architecture's trust-cache entry. Artifacts record
compiler/tool identity. The broker verifies UID; packets also record the guest's
self-reported process/PID. Do not treat that latter field as authentication.

Both UID 0 and UID 501 have completed the compiled route with indexed and named
constants. Compiled rotations matched the independent MSL reference byte for byte;
changed constants produced magenta GPU pixels at 384x256. Ordinary frame/queue
methods no longer write diagnostic files in the system provider. Errors and
library/pipeline events still retain diagnostics. Compilation occurs during
pipeline preparation, with zero compiler workers during subsequent draws.

The initial QuartzCore library-loading barrier is passed. Actual backboardd now
opens its 123-function library and requests `downsample_4_frag_lph` and
`downsample_blur_vert_lph`. Their selected modules were independently extracted,
hash-checked and inspected. These first observed modules are straight-line AIR,
with no function constants. The fragment needs 2D sampling, buffer/half loads and
vector shuffles; the vertex needs attribute input and matrix/texture-transform
buffers. These requirements are not replaced with a demo shader.

Resource setup currently refuses private textures including pixel formats 80 and
43 at 776x24, and sampled-resource binding remains unimplemented. Capability
queries advertise zero fragment textures/samplers, one color attachment, no YCbCr,
and no complete Metal family. An unavailable pipeline-library cache returns
nil/NSError. GPU-priority setters return NO because the host queue policy cannot
be changed. `blitCommandEncoder` returns nil and marks its command Error; it never
reports a successful GPU blit. A probe checks the actual error callback.

The next main objective is QuartzCore rendering: implement GPU texture resources,
uploads/blits, attribute/constant-buffer binding, sampling and IOSurface/display
integration for the observed workload. No boot logo or lockscreen has been
verified through Beer.

After a complete probe run, verify its GPU readbacks with:

```sh
python3 guest/system/verify_compiled.py /absolute/path/to/attempt
```

This checks each root/mobile source, indexed, named, and half probe against
independent reference/numeric expectations. It explicitly certifies probes only.

The completed `20261030-123935` run passed this verifier: 24 hardware frames,
including 18 compiled-AIR frames, split equally between root and mobile. All
submission/completion/error-callback and disabled-depth checks passed for both.
The half-arithmetic probe produced its expected binary16-derived color on Intel.
Five compiler workers ran during cold preparation/negative tests and zero during
draws. The two recorded missing-constant errors were deliberate unspecialized
QuartzCore pipeline probes, each returning NSError as expected. Two UART packets
required CRC/length retransmission; all GPU probes verified after recovery. The
run had no kernel panic, and its iOS framebuffer stayed black.
