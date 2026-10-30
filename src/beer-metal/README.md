# Beer engine

See the installed Beer README for usage and the explicit implementation scope.

Source layout:
- include/Metal/Metal.h: public source-compatible Objective-C subset.
- metal_runtime.m: library compilation, object lifetimes, validation and command encoding.
- tools/msl_to_spirv.py: source translation and SPIR-V validation.
- vulkan_backend.c: hardware renderer and SDL readback presenter.
- build.py: local compiler and dependency environment.
- tests/verify.py: positive, changed-input and negative hardware integration tests.
- tools/bootstrap.py: stage Ubuntu packages into the installation's toolchain directory.
- air/: independent compiled-AIR reader/lowering/cache and hardware tests; see air/README.md.

Install this directory as PREFIX/src/beer-metal with the fixture in PREFIX/metal-triangle/triangle.m. No original Apple SDK/framework files are included. This is a limited source API implementation, not an Apple ABI replacement or an iOS driver.
