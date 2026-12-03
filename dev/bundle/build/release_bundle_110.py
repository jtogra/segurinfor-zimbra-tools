#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Construir/verificar bundle desde composición explícita, sin instalar ni sobrescribir.

Uso: python release_bundle.py build|verify --definition dev/bundle/releases/1.0.0-rc4.json
Entrada: fuentes y overlays allowlist; salida exclusiva en deploy. Solo biblioteca
estándar. Los hashes distinguen origen de bytes y normalización LF. No ejecuta motores.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import sys
import zipfile

PROJECT = Path(__file__).resolve().parents[3]
DEV = PROJECT / "dev"
REQUIRED = {"README.md", "CHANGES.md", "INSTALACION.md", "GUIA-DE-USO.md", "CONFIGURACION.md",
            "DISENO.md", "VALIDACION.md", "change.log"}


def digest(data):
    """SHA-256 de bytes inmutables de fuente o entrega."""
    return hashlib.sha256(data).hexdigest()


def json_bytes(value):
    """Serializar metadatos reproducibles UTF-8/LF."""
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def read_sources(definition):
    """Recolectar código original y overlays; conservar docs originales bajo docs/origen."""
    payload, origins = {}, {}

    def add_tree(source, prefix, overlay=False):
        """Añadir árbol de fuente validado, sin binarios/enlaces/caches ni secretos."""
        source = DEV / source
        if not source.is_dir() or source.is_symlink() or not source.resolve().is_relative_to(DEV.resolve()):
            raise ValueError("Fuente ausente o fuera de dev: " + str(source))
        for path in sorted(source.rglob("*")):
            if "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            if path.is_symlink():
                raise ValueError("Enlace en fuentes")
            if not path.is_file():
                continue
            original = path.read_bytes()
            original.decode("utf-8-sig")
            data = original.removeprefix(b"\xef\xbb\xbf").replace(b"\r\n", b"\n")
            if b"\r" in data:
                raise ValueError("CR aislado en " + str(path))
            name = prefix + path.relative_to(source).as_posix()
            if name in payload:
                if not overlay:
                    raise ValueError("Colisión no autorizada: " + name)
                if not name.endswith(".md"):
                    raise ValueError("Overlay no puede sustituir código: " + name)
                old_name = str(PurePosixPath(name).parent / "docs/origen" / PurePosixPath(name).name)
                if old_name in payload:
                    raise ValueError("Colisión en documentación original")
                payload[old_name], origins[old_name] = payload[name], origins[name]
            payload[name] = data
            origins[name] = {"source": path.relative_to(PROJECT).as_posix(), "source_sha256": digest(original),
                             "delivered_sha256": digest(data), "normalization": "utf8-lf-no-bom"}
    add_tree(definition["integration"], "")
    for name, item in definition["components"].items():
        prefix = "libexec/{}/{}/".format(name, item["version"])
        add_tree(item["source"], prefix)
        add_tree(definition["overlays"] + "/" + ("restore-mensajes-vigente" if name == "restore-buzones" else name), prefix, overlay=True)
        if not {prefix + path for path in REQUIRED} <= payload.keys():
            raise ValueError("Documentación incompleta de " + name)
        if not any(path.startswith(prefix + "examples/fases/") and path.endswith(".sh") for path in payload):
            raise ValueError("Sin ejemplos de fases: " + name)
    if definition.get("central_guides"):
        centralize_guides(payload, origins, definition)
    payload["COMPOSITION.json"] = json_bytes(definition)
    payload["PROVENANCE.json"] = json_bytes(origins)
    for name, data in payload.items():
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or "\\" in name:
            raise ValueError("Nombre inseguro")
        if path.suffix.lower() in (".eml", ".tgz", ".gpg", ".pyc", ".exe", ".dll", ".zip"):
            raise ValueError("Binario/datos no permitido: " + name)
        if any(marker in data.lower() for marker in (b"-----begin private key", b"-----begin openssh private key")):
            raise ValueError("Datos operativos en payload: " + name)
    return payload



def centralize_guides(payload, origins, definition):
    """Copiar documentación del payload final y reubicar enlaces; registrar procedencia."""
    import posixpath
    import re
    copied = {}
    index = ["# Guías del bundle " + definition["bundle"], "",
             "Copias generadas de las versiones fijadas; no editarlas por separado.", "",
             "| Programa | Versión | Guía |", "| --- | --- | --- |"]
    for program, item in definition["components"].items():
        prefix = "libexec/{}/{}/".format(program, item["version"])
        target = "docs/guias/" + program + "/"
        required = prefix + "GUIA-DE-USO.md"
        if required not in payload or not payload[required].strip():
            raise ValueError("Falta guía completa de " + program)
        for name in list(payload):
            if name.startswith(prefix) and name.endswith(".md") and "/docs/origen/" not in name:
                copied[name] = target + name[len(prefix):]
        index.append("| {} | {} | [Guía completa]({}/GUIA-DE-USO.md) |".format(program, item["version"], program))
    for name in list(payload):
        if name.startswith("docs/") and name.endswith(".md") and not name.startswith("docs/guias/"):
            copied[name] = "docs/guias/bundle/" + name[len("docs/"):]
    if "docs/INSTALACION.md" in copied:
        index.extend(["", "[Instalación del bundle](bundle/INSTALACION.md)"])
    if "docs/PERMISOS.md" in copied:
        index.append("[Permisos y preparación](bundle/PERMISOS.md)")
    payload["docs/guias/README.md"] = ("\n".join(index) + "\n").encode("utf-8")
    for source, destination in copied.items():
        def relocate(match):
            label, link = match.group(1), match.group(2)
            if ":" in link or link.startswith(("#", "/")) or " " in link:
                return match.group(0)
            value, sep, fragment = link.partition("#")
            original = posixpath.normpath(posixpath.join(posixpath.dirname(source), value))
            resolved = copied.get(original, original)
            if original not in payload:
                if "/docs/base-" in source:
                    return label + " (referencia histórica no incluida: `" + link + "`)"
                raise ValueError("Enlace de guía no resuelto: " + source + " -> " + link)
            moved = posixpath.relpath(resolved, posixpath.dirname(destination))
            return "[{}]({}{})".format(label, moved, sep + fragment if sep else "")
        data = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", relocate, payload[source].decode("utf-8")).encode("utf-8")
        payload[destination] = data
        origins[destination] = {"generated_from": source, "source_sha256": digest(payload[source]),
                                "delivered_sha256": digest(data), "transformation": "relative-links"}
    payload["docs/guias/PROVENANCE.json"] = json_bytes({target: origins[target] for target in copied.values()})


def paths(definition):
    """Resolver salidas dentro de deploy y validar identificador conservador."""
    import re
    version = definition["bundle"]
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+-rc[0-9]+", version):
        raise ValueError("Versión de bundle no admisible")
    candidate = PROJECT / "deploy/candidatos" / version
    release = candidate / "rootfs/opt/backup_tools/versiones" / version
    package = PROJECT / "deploy/paquetes" / ("segurinfor-zimbra-tools-" + version + ".zip")
    return candidate, release, package


def expected_payload(definition, definition_bytes):
    """Añadir manifiesto y catálogo exhaustivo a las fuentes resueltas."""
    if definition_bytes.startswith(b"\xef\xbb\xbf") or b"\r" in definition_bytes:
        raise ValueError("Definición requiere UTF-8 sin BOM y LF")
    payload = read_sources(definition)
    if definition.get("verify_component_catalogs"):
        verify_component_catalogs(payload, definition)
    payload["DEFINITION.json"] = definition_bytes
    manifest = {"bundle": definition["bundle"], "state": definition["state"],
                "components": definition["components"], "administration": definition["administration"],
                "operational_validation": "pending", "includes_zimbra_binaries": False,
                "definition_sha256": digest(definition_bytes), "validation_report": "docs/VALIDACION.md"}
    payload["RELEASE.json"] = json_bytes(manifest)
    payload["SHA256SUMS"] = "".join(digest(data) + "  " + name + "\n" for name, data in sorted(payload.items())).encode("utf-8")
    return payload


def verify_component_catalogs(payload, definition):
    """Verificar cada catálogo independiente contra el componente entregado."""
    for program, component in definition["components"].items():
        prefix = "libexec/{}/{}/".format(program, component["version"])
        catalog = payload.get(prefix + "SHA256SUMS")
        if catalog is None:
            continue
        seen = set()
        for line in catalog.decode("utf-8").splitlines():
            checksum, name = line.split("  ", 1)
            path = PurePosixPath(name)
            if (name in seen or not name or path.is_absolute() or ".." in path.parts or
                    "\\" in name or path.as_posix() != name or name == "SHA256SUMS" or
                    prefix + name not in payload or digest(payload[prefix + name]) != checksum):
                raise ValueError("Catálogo del componente no coincide: " + prefix + name)
            seen.add(name)
        if not seen:
            raise ValueError("Catálogo del componente vacío: " + prefix)


def verify(definition, raw):
    """Comparar fuente/deploy/ZIP, catálogo, bytes, modos y checksum externo."""
    candidate, release, package = paths(definition)
    expected = expected_payload(definition, raw)
    actual = {p.relative_to(release).as_posix(): p for p in release.rglob("*") if p.is_file()}
    if any(p.is_symlink() for p in release.rglob("*")) or set(actual) != set(expected):
        raise ValueError("Inventario del rootfs no coincide")
    for name, data in expected.items():
        if actual[name].read_bytes() != data:
            raise ValueError("Fuente/deploy difieren: " + name)
    prefix = "opt/backup_tools/versiones/" + definition["bundle"] + "/"
    with zipfile.ZipFile(package) as archive:
        if archive.testzip() is not None or len(archive.namelist()) != len(set(archive.namelist())):
            raise ValueError("CRC/duplicados del ZIP")
        if set(archive.namelist()) != {prefix + name for name in expected}:
            raise ValueError("Inventario ZIP incorrecto")
        for item in archive.infolist():
            name = item.filename[len(prefix):]
            mode = 0o100750 if name.startswith("bin/") else 0o100640
            if item.external_attr >> 16 != mode or archive.read(item) != expected[name]:
                raise ValueError("Contenido ZIP incorrecto")
    checksum = digest(package.read_bytes())
    if package.with_suffix(".zip.sha256").read_text(encoding="utf-8") != checksum + "  " + package.name + "\n":
        raise ValueError("Checksum externo incorrecto")
    info = json.loads((candidate / "BUILDINFO.json").read_text(encoding="utf-8"))
    if info["package_sha256"] != checksum or info["definition_sha256"] != digest(raw):
        raise ValueError("BUILDINFO incoherente")
    return {"bundle": definition["bundle"], "files": len(expected), "sha256_zip": checksum,
            "source_deploy_zip": "verified"}


def main():
    """Construir candidato nuevo o verificar existente; fallos no borran evidencia."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("build", "verify"))
    parser.add_argument("--definition", required=True)
    args = parser.parse_args()
    path = Path(args.definition).resolve()
    if not path.is_relative_to((DEV / "bundle/releases").resolve()):
        raise ValueError("Definición fuera de raíz")
    raw = path.read_bytes()
    definition = json.loads(raw)
    if args.mode == "build":
        candidate, release, package = paths(definition)
        if candidate.exists() or package.exists() or package.with_suffix(".zip.sha256").exists():
            raise FileExistsError("Entrega existente: no se sobrescribe")
        payload = expected_payload(definition, raw)
        release.mkdir(parents=True)
        package.parent.mkdir(parents=True, exist_ok=True)
        for name, data in payload.items():
            target = release / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as handle:
                handle.write(data)
        prefix = "opt/backup_tools/versiones/" + definition["bundle"] + "/"
        with zipfile.ZipFile(package, "x", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, data in sorted(payload.items()):
                item = zipfile.ZipInfo(prefix + name, date_time=(2026, 10, 31, 0, 0, 0))
                item.create_system = 3
                item.compress_type = zipfile.ZIP_DEFLATED
                item.external_attr = (0o100750 if name.startswith("bin/") else 0o100640) << 16
                archive.writestr(item, data)
        checksum = digest(package.read_bytes())
        with package.with_suffix(".zip.sha256").open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(checksum + "  " + package.name + "\n")
        info = {"bundle": definition["bundle"], "definition_sha256": digest(raw),
                "builder_sha256": digest(Path(__file__).read_bytes()), "python": sys.version,
                "package_sha256": checksum, "operational_validation": "pending"}
        (candidate / "BUILDINFO.json").write_bytes(json_bytes(info))
    print(json.dumps(verify(definition, raw), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
