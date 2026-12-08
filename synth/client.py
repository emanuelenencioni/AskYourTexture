import argparse
import json
from pathlib import Path
from typing import Optional
import urllib.request
import urllib.error

from synth.bundle import unpack_zip_bytes_to_folder


def request_material(
    server_url: str,
    prompt: str,
    out_dir: Path,
    seed: Optional[int] = None,
    steps: int = 4,
    tileable: bool = True,
    lcm: bool = True,
    timeout: float = 120.0,
) -> Path:
    """
    Send a generation request to the FastAPI workstation (`POST {server_url}/generate`)
    and unpack the returned PBR ZIP bundle into `out_dir`.
    """
    url = f"{server_url.rstrip('/')}/generate"
    payload = json.dumps({
        "prompt": prompt,
        "seed": seed,
        "steps": steps,
        "tileable": tileable,
        "lcm": lcm,
    }).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                raise RuntimeError(f"Server returned unexpected HTTP status {resp.status}")
            zip_bytes = resp.read()
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Failed to contact material server at {url}: {exc}") from exc

    return unpack_zip_bytes_to_folder(zip_bytes, out_dir)


def run_chat_loop(
    server_url: str,
    out_dir: Path,
    seed: Optional[int],
    steps: int,
    tileable: bool,
    lcm: bool,
) -> None:
    """Interactive terminal prompt loop for requesting materials live."""
    print(f"AskYourTexture Chat Client -> server: {server_url} | output: {out_dir}")
    print("Type a material description and press Enter (or 'quit'/'exit' to stop).")
    while True:
        try:
            prompt = input("\nAskYourTexture > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting chat.")
            break

        if not prompt:
            continue
        if prompt.lower() in {"quit", "exit", "q"}:
            break

        try:
            print("Generating material...")
            out_path = request_material(
                server_url=server_url,
                prompt=prompt,
                out_dir=out_dir,
                seed=seed,
                steps=steps,
                tileable=tileable,
                lcm=lcm,
            )
            print(f"Saved to {out_path} — focus the 3D window and press 'R' to hot-reload.")
        except Exception as exc:
            print(f"[Error] {exc}")


def main() -> None:
    parser = argparse.ArgumentParser(description="AskYourTexture Remote Material Client")
    parser.add_argument("prompt", nargs="?", default=None, help='Material prompt, e.g. "ancient mossy brick wall"')
    parser.add_argument("--chat", action="store_true", help="Run interactive prompt chat loop")
    parser.add_argument("--server", default="http://127.0.0.1:8000", help="FastAPI workstation URL")
    parser.add_argument("--out", default="assets/generated", help="Output material folder")
    parser.add_argument("--seed", type=int, default=None, help="Optional RNG seed")
    parser.add_argument("--steps", type=int, default=4, help="Inference steps (default: 4 for LCM)")
    parser.add_argument("--no-lcm", action="store_true", help="Disable LCM fast mode")
    parser.add_argument("--no-tile", action="store_true", help="Disable seamless tiling")
    args = parser.parse_args()

    out_dir = Path(args.out)
    tileable = not args.no_tile
    lcm = not args.no_lcm

    if args.chat or args.prompt is None:
        run_chat_loop(
            server_url=args.server,
            out_dir=out_dir,
            seed=args.seed,
            steps=args.steps,
            tileable=tileable,
            lcm=lcm,
        )
        return

    out_path = request_material(
        server_url=args.server,
        prompt=args.prompt,
        out_dir=out_dir,
        seed=args.seed,
        steps=args.steps,
        tileable=tileable,
        lcm=lcm,
    )
    print(f"Material saved to {out_path} — press 'R' in AskYourTexture to hot-reload.")


if __name__ == "__main__":
    main()
