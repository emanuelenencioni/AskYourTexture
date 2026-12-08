from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Optional, Tuple
import io
import json
import zipfile
from PIL import Image

REQUIRED_MAPS: Tuple[str, ...] = ("albedo.png", "normal.png", "roughness.png")
OPTIONAL_MAPS: Tuple[str, ...] = ("metallic.png", "height.png")
METADATA_FILENAME = "metadata.json"
ALLOWED_FILES = frozenset(REQUIRED_MAPS + OPTIONAL_MAPS + (METADATA_FILENAME,))


@dataclass
class MaterialBundle:
    """Container holding PBR maps (PIL Images) and generation metadata."""
    albedo: Image.Image
    normal: Image.Image
    roughness: Image.Image
    metallic: Optional[Image.Image] = None
    height: Optional[Image.Image] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


def _encode_png_bytes(image: Image.Image) -> bytes:
    """Encode a PIL image as in-memory PNG bytes."""
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def _serialize_bundle(bundle: MaterialBundle) -> Dict[str, bytes]:
    """Serialize all present PBR maps and metadata into filename -> bytes pairs."""
    candidates = (
        ("albedo.png", bundle.albedo),
        ("normal.png", bundle.normal),
        ("roughness.png", bundle.roughness),
        ("metallic.png", bundle.metallic),
        ("height.png", bundle.height),
    )
    files: Dict[str, bytes] = {
        filename: _encode_png_bytes(img)
        for filename, img in candidates
        if img is not None
    }
    files[METADATA_FILENAME] = json.dumps(bundle.metadata, indent=2).encode("utf-8")
    return files


def save_bundle_to_folder(bundle: MaterialBundle, out_dir: Path) -> Path:
    """Save all PBR maps and metadata.json into `out_dir`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    # Clear stale optional maps so reloading the same folder never mixes old/new assets
    for opt in OPTIONAL_MAPS:
        stale = out_dir / opt
        if stale.exists():
            stale.unlink()

    for filename, payload in _serialize_bundle(bundle).items():
        (out_dir / filename).write_bytes(payload)
    return out_dir


def pack_bundle_to_zip_bytes(bundle: MaterialBundle) -> bytes:
    """Serialize a MaterialBundle into an in-memory ZIP archive."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for filename, payload in _serialize_bundle(bundle).items():
            zf.writestr(filename, payload)
    return buf.getvalue()


def _validate_archive_members(names: list) -> None:
    """Validate archive member names against traversal and missing required maps."""
    for name in names:
        posix = PurePosixPath(name)
        if not name or name.startswith("/") or name.startswith("\\") or ".." in posix.parts:
            raise ValueError(f"Unsafe archive entry path: {name!r}")

    present = set(names)
    missing = [m for m in REQUIRED_MAPS if m not in present]
    if missing:
        raise ValueError(f"Missing required PBR map(s) in archive: {missing}")


def unpack_zip_bytes_to_folder(zip_bytes: bytes, out_dir: Path) -> Path:
    """Validate and extract a PBR material ZIP archive into `out_dir`."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        names = [info.filename for info in zf.infolist() if not info.is_dir()]
        _validate_archive_members(names)

        out_dir.mkdir(parents=True, exist_ok=True)
        for opt in OPTIONAL_MAPS:
            stale = out_dir / opt
            if stale.exists():
                stale.unlink()

        for name in names:
            if name in ALLOWED_FILES:
                (out_dir / name).write_bytes(zf.read(name))

    return out_dir
