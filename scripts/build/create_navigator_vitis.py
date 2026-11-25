"""Create a Vitis workspace for the Navigator Cortex-A9 Linux target."""

import argparse
import json
from pathlib import Path

import vitis


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--xsa", required=True, type=Path)
    args = parser.parse_args()

    workspace = args.workspace.resolve()
    xsa = args.xsa.resolve(strict=True)
    if workspace.exists():
        parser.error(f"Workspace already exists: {workspace}")
    workspace.mkdir(parents=True)

    platform_name = "navigator_linux"
    client = vitis.create_client()
    try:
        client.set_workspace(path=workspace.as_posix())
        platform = client.create_platform_component(
            name=platform_name,
            hw_design=xsa.as_posix(),
            os="linux",
            cpu="ps7_cortexa9_0",
            domain_name="linux_cortexa9",
            no_boot_bsp=True,
            generate_dtb=False,
        )
        platform.build()
        xpfm = workspace / platform_name / "export" / platform_name / f"{platform_name}.xpfm"
        if not xpfm.is_file():
            raise RuntimeError(f"Vitis did not export the platform: {xpfm}")
        app = client.create_app_component(
            name="uart_hello",
            platform=xpfm.as_posix(),
            domain="linux_cortexa9",
            template="linux_hello_world",
        )
        app.build()
    finally:
        vitis.dispose()

    # The 2025.2 CLI can leave an empty lock in a newly generated workspace.
    lock = workspace / "_ide" / ".wsdata" / ".lock"
    if lock.is_file() and lock.stat().st_size == 0:
        lock.unlink()

    preferences = workspace / ".theia" / "settings.json"
    preferences.parent.mkdir(exist_ok=True)
    preferences.write_text(
        json.dumps({"serial-monitor.defaultBaud": "115200"}, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
