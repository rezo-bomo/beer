# Beer compiled-AIR runtime evaluation

This consumer adapts metal2vulkan's public render-to-texture example at revision
219f01365dc4c8eb346816c405b5b17403793764 (https://github.com/steelbrain/metal2vulkan).
The included license notices and public owned fixtures retain its dual license.
No upstream source is modified. The consumer selects Intel integrated hardware,
enables Vulkan validation, and checks all 65,536 pixels after a real draw and blit.
It does not load an iOS UI shader, run in the guest, or prove iOS presentation.
Run under an isolated 20-second / 500-MiB process-group boundary; builds are separate.
