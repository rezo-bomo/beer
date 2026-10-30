#!/usr/bin/env python3
"""Beer development CLI: project status and experimental iOS emulator launchers."""
import argparse
import json
import os
import platform
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

def metal_engine():
    engine = ROOT / "src" / "beer-metal"
    if not engine.is_dir():
        raise RuntimeError("The Beer Metal source frontend is not installed")
    sys.path.insert(0, str(engine))
    return engine

def triangle(args):
    metal_engine()
    from build import BUILD, build, environment, source_fingerprint
    binary = BUILD / "beer-metal-triangle"
    stamp = BUILD / "source-sha256"
    if not binary.is_file() or not stamp.is_file() or stamp.read_text().strip() != source_fingerprint():
        build()
    env = environment()
    env["BEER_GPU"] = args.gpu
    # The default is a continuously moving, visible triangle. --headless runs the three reference frames.
    if not args.headless or args.live:
        env["BEER_TRIANGLE_LIVE"] = "1"
    else:
        env.pop("BEER_TRIANGLE_LIVE", None)
    if not args.headless:
        env["BEER_WINDOW"] = "1"
    else:
        env.pop("BEER_WINDOW", None)
    if args.frames is not None:
        if args.frames < 1:
            raise RuntimeError("--frames must be positive")
        env["BEER_FRAMES"] = str(args.frames)
    else:
        env.pop("BEER_FRAMES", None)
    env["BEER_VK_VALIDATION"] = "1"
    output = Path(args.output).expanduser().resolve() if args.output else ROOT / "run" / "triangle"
    output.mkdir(parents=True, exist_ok=True)
    env["BEER_CAPTURE_DIR"] = str(output)
    print("Beer: Metal source API subset -> MSL -> SPIR-V -> Vulkan -> " + args.gpu, flush=True)
    print("Native Linux test. guest-triangle tests the iOS frontend; full iOS UI integration remains pending.", flush=True)
    print(f"Captures: {output} | S: screenshot | Esc: close", flush=True)
    return subprocess.run([str(binary), str(output)], env=env).returncode

def beer_metadata(root=ROOT):
    path = root / "beer.json"
    if not path.is_file():
        return {"name": "Beer", "version": "unversioned", "channel": "development"}
    return json.loads(path.read_text(encoding="utf-8-sig"))

def firmware_directory(root=ROOT):
    installed = root / "firmware"
    return installed if installed.exists() else root / "payload"

def configuration(root=ROOT):
    return json.loads((firmware_directory(root) / "firmware.json").read_text())

def command(root=ROOT, persistent=False, headless=False, boot=False):
    manifest = configuration(root)
    firmware = root / "firmware"
    socket = root / "run" / "usb.sock"
    if len(str(socket).encode()) > 100:
        raise RuntimeError("Install path is too long for the guest USB Unix socket")
    trustcache = "StaticTrustCache" if boot else "RestoreTrustCache"
    boot_mode = "exit_recovery" if boot else "enter_recovery"
    machine = (f"t8030,trustcache={firmware / manifest['files'][trustcache]['path']},"
               f"ticket={firmware / 'root_ticket.der'},boot-mode={boot_mode},"
               f"usb-conn-type=unix,usb-conn-addr={socket}")
    args = [str(root / "build" / "inferno" / "qemu-system-aarch64"), "-M", machine,
            "-accel", "tcg", "-smp", "4", "-m", "4G",
            "-kernel", str(firmware / manifest["files"]["KernelCache"]["path"]),
            "-dtb", str(firmware / manifest["files"]["DeviceTree"]["path"]),
            "-append", "debug=0x14e kextlog=0xffff serial=3 -v wdt=-1",
            "-serial", "mon:stdio", "-display", "none" if headless else "sdl"]
    if not boot:
        args += ["-initrd", str(firmware / manifest["files"]["RestoreRamDisk"]["path"])]
    namespaces = [(1, 1, "32G", "qcow2"), (2, 2, "8M", "raw"), (3, 3, "128K", "raw"),
                  (4, 4, "8K", "raw"), (6, 6, "4K", "raw"), (7, 8, "1M", "raw")]
    for nsid, nstype, size, fmt in namespaces:
        disk = root / "state" / f"nvme.{nsid}.{fmt}"
        args += ["-drive", f"file={disk},format={fmt},if=none,id=drive.{nsid}", "-device",
                 f"nvme-ns,drive=drive.{nsid},bus=nvme-bus.0,nsid={nsid},nstype={nstype},logical_block_size=4096,physical_block_size=4096"]
    args += ["-drive", f"file={root / 'state' / 'nvram.raw'},format=raw,if=none,id=nvram",
             "-device", "apple-nvram,drive=nvram,bus=nvme-bus.0,nsid=5,nstype=5,id=nvram,logical_block_size=4096,physical_block_size=4096"]
    if not persistent:
        args.append("-snapshot")
    return args, namespaces

def doctor(root=ROOT):
    metadata = beer_metadata(root)
    emulator = root / "build" / "inferno" / "qemu-system-aarch64"
    result = {"project": metadata["name"], "version": metadata["version"],
              "channel": metadata["channel"], "status": metadata.get("status", "unknown"),
              "host": platform.system(), "emulator_binary": emulator.is_file(),
              "matching_firmware": False, "ios_boot": "NOT VERIFIED",
              "installed_ios_rootfs": "NOT VERIFIED", "metal_translation": "NOT VERIFIED",
              "ios_guest_metal": "NOT IMPLEMENTED", "default_gpu": os.environ.get("BEER_GPU") or metadata.get("rendering", {}).get("gpu", "AMD Radeon 530")}
    engine_report = root / "logs" / "metal-verification.json"
    if engine_report.is_file():
        report = json.loads(engine_report.read_text())
        fingerprint = None
        if (root / "src" / "beer-metal").is_dir():
            metal_engine()
            from build import source_fingerprint
            fingerprint = source_fingerprint()
        if report.get("source_fingerprint") != fingerprint:
            result["metal_translation"] = "SOURCE CHANGED; RUN beer test-metal"
        elif report.get("tests") and all(item.get("passed") for item in report["tests"]):
            result["metal_translation"] = "NATIVE LINUX SOURCE SUBSET VERIFIED"
            result["metal_verification"] = {"timestamp": report["timestamp"], "gpu": report["gpu"],
                "tests_passed": len(report["tests"]), "evidence": str(engine_report)}
    emulator_report = root / "logs" / "emulator-verification.json"
    if emulator_report.is_file():
        report = json.loads(emulator_report.read_text())
        if report.get("restore_ramdisk_boot_verified"):
            result["ios_boot"] = "RESTORE RAMDISK VERIFIED; FULL RESTORE PENDING"
    guest_report = root / "logs" / "ios-metal-vulkan-proof.json"
    if guest_report.is_file():
        proof = json.loads(guest_report.read_text())
        metal_engine()
        from build import source_fingerprint
        if proof.get("engine_source_fingerprint") == source_fingerprint() and proof.get("guest_completion_acknowledged"):
            result["ios_guest_metal"] = "BEER SOURCE API FRONTEND -> VULKAN VERIFIED IN IOS 14"
            result["qemu_graphics_bridge"] = "UART COMMANDS AND GPU COMPLETION ACKS VERIFIED"
            result["apple_metal_framework"] = "NOT USED BY TEST"
            result["ios_ui"] = "NOT VERIFIED"
            result["ios_guest_verification"] = {"frames": len(proof["frames"]), "gpu": proof["gpu"],
                "darwin": proof.get("darwin_marker"), "evidence": str(guest_report)}
        else:
            result["ios_guest_metal"] = "SOURCE CHANGED; RUN beer guest-triangle"
    full_lab = root / "ui-lab" / "full-boot-low-memory"
    if (full_lab / "status.json").is_file():
        restored = json.loads((full_lab / "status.json").read_text())
        if restored.get("restore") == "completed":
            result["ios_boot"] = "FULL RESTORE COMPLETED; SYSTEM UI NOT VERIFIED"
            result["experimental_system_rootfs"] = str(full_lab / "state")
            result["full_restore_evidence"] = str(full_lab / "idevicerestore.log")
    attempts = root / "ui-lab" / "system-metal-hook" / "attempts"
    if attempts.is_dir():
        for attempt in sorted(attempts.iterdir(), reverse=True):
            if not (attempt / "status.json").is_file():
                continue
            status = json.loads((attempt / "status.json").read_text())
            if status.get("provider_loaded"):
                result["experimental_system_metal"] = "APPLE METAL FACTORY -> BEER DEVICE; PROBE ONLY"
                result["system_metal_evidence"] = str(attempt / "status.json")
                bridge_report = attempt / "bridge-report.json"
                console = attempt / "boot-console.log"
                if bridge_report.is_file() and console.is_file():
                    graphics = json.loads(bridge_report.read_text())
                    if "BEER_SYSTEM_RENDER_PROBE PASS; NOT_SYSTEM_UI" in console.read_text(errors="replace") and graphics.get("frames"):
                        result["experimental_system_metal"] = "APPLE METAL ENTRY -> BEER -> HARDWARE VULKAN PROBE VERIFIED"
                        result["system_render_gpu"] = graphics.get("gpu")
                        result["system_render_probe_frames"] = len(graphics["frames"])
                result["ios_ui"] = "NOT VERIFIED"
                break
    if platform.system() == "Linux":
        for node in Path("/sys/class/drm").glob("renderD*/device"):
            try:
                if (node / "vendor").read_text().strip() == "0x1002":
                    result["amd_runtime_status"] = (node / "power/runtime_status").read_text().strip()
            except OSError:
                pass
    firmware = firmware_directory(root)
    if (firmware / "firmware.json").exists():
        manifest = configuration(root)
        result["matching_firmware"] = all((firmware / record["path"]).is_file()
                                          for record in manifest["files"].values())
        result["firmware_build"] = manifest["build"]
        result["firmware_location"] = "installed" if firmware.name == "firmware" else "staged"
    if emulator.is_file() and platform.system() == "Linux":
        machines = subprocess.check_output([str(emulator), "-machine", "help"], text=True)
        result["t8030_machine"] = "t8030" in machines
    print(json.dumps(result, indent=2))
    return result

def main():
    metadata = beer_metadata()
    parser = argparse.ArgumentParser(prog="beer", description=__doc__)
    parser.add_argument("--version", action="version", version=f"{metadata['name']} {metadata['version']} ({metadata['channel']})")
    parser.add_argument("mode", nargs="?", default="doctor", choices=["doctor", "triangle", "guest-triangle", "system-metal-test", "build-metal", "test-metal", "build-air", "test-air", "restore-mode", "boot", "command"])
    parser.add_argument("--persistent", action="store_true", help="Allow writes to the lab's VM disk images")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--live", action="store_true", help="Animate even when --headless is selected")
    parser.add_argument("--frames", type=int, help="Exit after this many triangle frames")
    parser.add_argument("--gpu", default=os.environ.get("BEER_GPU") or metadata.get("rendering", {}).get("gpu", "AMD Radeon 530"), help="Vulkan hardware device name substring")
    parser.add_argument("--output", help="Triangle capture directory")
    parser.add_argument("--duration", type=int, default=360, help="Experimental system test duration in seconds")
    parser.add_argument("--memory", default="3G", choices=["2G", "3G", "4G"], help="Experimental system test RAM")
    parser.add_argument("--cpus", default="4", choices=["2", "4"], help="Experimental system test CPU cores")
    parser.add_argument("--file-backed-ram", action="store_true", help="Use a reclaimable RAM backing file for the system experiment")
    args = parser.parse_args()
    if args.mode == "doctor":
        doctor()
        return
    if args.mode == "triangle":
        return triangle(args)
    if args.mode == "guest-triangle":
        engine = metal_engine()
        guest_argv = [sys.executable, str(engine / "guest/run_guest.py"), "--gpu", args.gpu]
        if args.headless:
            guest_argv.append("--headless")
        if args.output:
            guest_argv += ["--output", args.output]
        return subprocess.run(guest_argv).returncode
    if args.mode == "system-metal-test":
        if platform.system() != "Linux":
            raise RuntimeError("Run the system Metal experiment from native Linux")
        engine = metal_engine()
        print("Experimental system Metal factory hook. Boot screen and lockscreen are not verified.", flush=True)
        test_argv = [sys.executable, str(engine / "guest/system/run_test.py"),
                     "--duration", str(args.duration), "--memory", args.memory, "--cpus", args.cpus, "--gpu", args.gpu]
        if args.headless:
            test_argv.append("--headless")
        if args.file_backed_ram:
            test_argv.append("--file-backed-ram")
        return subprocess.run(test_argv).returncode
    if args.mode == "build-metal":
        metal_engine()
        from build import build
        build()
        return
    if args.mode == "test-metal":
        engine = metal_engine()
        return subprocess.run([sys.executable, str(engine / "tests" / "verify.py")],
                              env=dict(os.environ, BEER_GPU=args.gpu)).returncode
    if args.mode in {"build-air", "test-air"}:
        engine = metal_engine()
        script = engine / "air" / ("build.py" if args.mode == "build-air" else "verify.py")
        argv = [sys.executable, str(script)]
        if args.mode == "test-air":
            print("Independent Beer AIR compiler test on hardware Vulkan; host-only, no iOS UI claim.", flush=True)
            argv += ["--gpu", args.gpu, "--frames", str(args.frames or 300)]
            if args.output:
                argv += ["--output", args.output]
        return subprocess.run(argv).returncode
    argv, namespaces = command(persistent=args.persistent, headless=args.headless, boot=args.mode == "boot")
    if args.mode == "command":
        import shlex
        print(shlex.join(argv))
        return
    if platform.system() != "Linux":
        raise RuntimeError("Boot this launcher from native Zorin")
    status = doctor()
    if not status["emulator_binary"] or not status["matching_firmware"] or not status.get("t8030_machine"):
        raise RuntimeError("Run setup-zorin.sh successfully first")
    if not (ROOT / "firmware" / "root_ticket.der").is_file():
        raise RuntimeError("Prepared emulator ticket is missing")
    if args.mode == "boot" and not (ROOT / "state" / "nvme.1.qcow2").exists():
        raise RuntimeError("Restore the guest first; an IPSW download is not an installed iOS disk")
    for nsid, nstype, size, fmt in namespaces:
        disk = ROOT / "state" / f"nvme.{nsid}.{fmt}"
        if not disk.exists():
            subprocess.run([str(ROOT / "build" / "inferno" / "qemu-img"), "create", "-f", fmt, str(disk), size], check=True)
    nvram = ROOT / "state" / "nvram.raw"
    if not nvram.exists():
        nvram.write_bytes(bytes(8192))
    print(f"Beer {metadata['version']}: starting the experimental iOS VM. The system UI is not connected to Beer's Vulkan renderer.", flush=True)
    print("Start the upstream USB companion first when attempting an actual restore. Exit QEMU with Ctrl-A then X.", flush=True)
    os.execv(argv[0], argv)

if __name__ == "__main__":
    try:
        sys.exit(main() or 0)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"BEER ERROR: {error}", file=sys.stderr)
        sys.exit(1)
