from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
from pathlib import Path
import threading
import zipfile

from PIL import Image
import pytest

from synth.bundle import (
    METADATA_FILENAME,
    REQUIRED_MAPS,
    MaterialBundle,
    pack_bundle_to_zip_bytes,
    save_bundle_to_folder,
    unpack_zip_bytes_to_folder,
)
from synth.client import request_material


def _make_dummy_bundle(size: int = 16, include_optional: bool = True) -> MaterialBundle:
    albedo = Image.new("RGB", (size, size), color=(180, 90, 60))
    normal = Image.new("RGB", (size, size), color=(128, 128, 255))
    roughness = Image.new("L", (size, size), color=200)
    metallic = Image.new("L", (size, size), color=30) if include_optional else None
    height = Image.new("L", (size, size), color=120) if include_optional else None
    metadata = {
        "prompt": "cracked terracotta brick",
        "seed": 42,
        "steps": 4,
        "tileable": True,
        "lcm": True,
        "inference_seconds": 1.42,
    }
    return MaterialBundle(
        albedo=albedo,
        normal=normal,
        roughness=roughness,
        metallic=metallic,
        height=height,
        metadata=metadata,
    )


def test_save_bundle_to_folder_writes_expected_files(tmp_path: Path) -> None:
    bundle = _make_dummy_bundle(size=32, include_optional=True)
    out = save_bundle_to_folder(bundle, tmp_path / "mat_out")

    assert out.exists()
    for name in REQUIRED_MAPS:
        img_path = out / name
        assert img_path.exists()
        with Image.open(img_path) as img:
            assert img.size == (32, 32)

    assert (out / "metallic.png").exists()
    assert (out / "height.png").exists()

    meta_path = out / METADATA_FILENAME
    assert meta_path.exists()
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    assert meta["prompt"] == "cracked terracotta brick"
    assert meta["seed"] == 42


def test_save_bundle_omits_none_optional_maps(tmp_path: Path) -> None:
    bundle = _make_dummy_bundle(size=16, include_optional=False)
    out = save_bundle_to_folder(bundle, tmp_path / "dielectric")

    for name in REQUIRED_MAPS:
        assert (out / name).exists()
    assert not (out / "metallic.png").exists()
    assert not (out / "height.png").exists()


def test_pack_and_unpack_zip_roundtrip(tmp_path: Path) -> None:
    bundle = _make_dummy_bundle(size=24, include_optional=True)
    zip_bytes = pack_bundle_to_zip_bytes(bundle)

    dest = tmp_path / "unpacked"
    unpack_zip_bytes_to_folder(zip_bytes, dest)

    for name in REQUIRED_MAPS + ("metallic.png", "height.png"):
        assert (dest / name).exists()
        with Image.open(dest / name) as img:
            assert img.size == (24, 24)

    meta = json.loads((dest / METADATA_FILENAME).read_text(encoding="utf-8"))
    assert meta["inference_seconds"] == pytest.approx(1.42)


def test_unpack_rejects_missing_required_map(tmp_path: Path) -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("albedo.png", b"not-enough-maps")

    with pytest.raises(ValueError):
        unpack_zip_bytes_to_folder(buf.getvalue(), tmp_path / "bad_bundle")


def test_unpack_rejects_path_traversal(tmp_path: Path) -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name in REQUIRED_MAPS:
            img_buf = io.BytesIO()
            Image.new("RGB", (8, 8)).save(img_buf, format="PNG")
            zf.writestr(name, img_buf.getvalue())
        zf.writestr("../evil.txt", b"escape")

    with pytest.raises(ValueError):
        unpack_zip_bytes_to_folder(buf.getvalue(), tmp_path / "safe_dir")
    assert not (tmp_path / "evil.txt").exists()


def test_request_material_posts_json_and_unpacks_zip(tmp_path: Path) -> None:
    bundle = _make_dummy_bundle(size=16, include_optional=True)
    # Build reference zip bytes cleanly using stdlib directly so this test isolates client HTTP logic
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w") as zf:
        for name, img in [
            ("albedo.png", bundle.albedo),
            ("normal.png", bundle.normal),
            ("roughness.png", bundle.roughness),
            ("metallic.png", bundle.metallic),
        ]:
            ib = io.BytesIO()
            img.save(ib, format="PNG")
            zf.writestr(name, ib.getvalue())
        zf.writestr(METADATA_FILENAME, json.dumps(bundle.metadata))
    expected_zip = zip_buf.getvalue()

    captured = {}

    class MockHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length)
            captured["path"] = self.path
            captured["payload"] = json.loads(body.decode("utf-8"))
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Length", str(len(expected_zip)))
            self.end_headers()
            self.wfile.write(expected_zip)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), MockHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        out_dir = request_material(
            server_url=f"http://127.0.0.1:{port}",
            prompt="oxidized copper plates",
            out_dir=tmp_path / "from_server",
            seed=99,
            steps=4,
            tileable=True,
            lcm=True,
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)

    assert captured["path"] == "/generate"
    assert captured["payload"]["prompt"] == "oxidized copper plates"
    assert captured["payload"]["seed"] == 99
    assert (out_dir / "albedo.png").exists()
    assert (out_dir / "normal.png").exists()
    assert (out_dir / "roughness.png").exists()
    assert (out_dir / "metallic.png").exists()
