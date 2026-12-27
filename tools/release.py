#!/usr/bin/env python3
"""Small, dependency-free release fetch and validation seam."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

PRODUCER_REPO = "boffinate/vcache-packaging"
API_ROOT = "https://api.github.com"
LEGACY_MANIFESTS = Path(__file__).parents[1] / "legacy-manifests.tsv"
TAG_RE = re.compile(r"^(vinyl|varnish)-([0-9]+\.[0-9]+\.[0-9]+)-r([1-9][0-9]*)$")
SHA_RE = re.compile(r"^([0-9a-f]{64})  ([^/\r\n]+)$")
REV_RE = re.compile(r"^[1-9][0-9]*$")
HANDOFF_FILES = {".source-tag", ".validated"}


class ValidationError(Exception):
    pass


def routes(path: Path) -> dict[str, dict[str, str]]:
    out = {}
    for no, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) != 5 or fields[0] in out:
            raise ValidationError(f"invalid routes.tsv line {no}")
        target, fmt, arch, image, platform = fields
        if fmt not in ("deb", "rpm") or platform not in ("linux/amd64", "linux/arm64"):
            raise ValidationError(f"invalid route {target}")
        out[target] = {"format": fmt, "arch": arch, "image": image, "platform": platform}
    if not out:
        raise ValidationError("routes.tsv is empty")
    return out


def route_for_tag(tag: str, table: dict[str, dict[str, str]]) -> tuple[str, str, str, str, dict[str, str]]:
    matches = [(target, tag[: -(len(target) + 1)]) for target in table if tag.endswith("-" + target)]
    if len(matches) != 1 or not matches[0][1]:
        raise ValidationError("source tag does not end in exactly one allowed target")
    target, source = matches[0]
    match = TAG_RE.fullmatch(source)
    if not match:
        raise ValidationError("source tag must be <engine>-r<positive revision>-<target>")
    family, engine_version, revision = match.groups()
    return family, engine_version, revision, target, table[target]


def legacy_manifest(tag: str, publish_mode: str) -> str | None:
    if publish_mode not in ("current", "archive"):
        raise ValidationError(f"invalid publish mode: {publish_mode}")
    for line in LEGACY_MANIFESTS.read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        source_tag, digest = line.split("\t")
        if tag == source_tag:
            if publish_mode != "archive":
                raise ValidationError("pinned legacy releases require archive mode")
            return digest
    return None


def producer_source(tag: str, route_file: Path, publish_mode: str) -> tuple[str, str | None]:
    family, version, _, target, _ = route_for_tag(tag, routes(route_file))
    pin = legacy_manifest(tag, publish_mode)
    if pin is not None:
        return f"{family}-{version}-{target}", pin
    return tag, None


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def validate_legacy_manifest(path: Path, digest: str) -> None:
    if not path.is_file() or sha256(path) != digest:
        raise ValidationError("legacy SHA256SUMS does not match the pinned digest")


def checksum_map(stage: Path) -> dict[str, str]:
    sums = stage / "SHA256SUMS"
    if not sums.is_file():
        raise ValidationError("SHA256SUMS is missing")
    result = {}
    for line in sums.read_text().splitlines():
        match = SHA_RE.fullmatch(line)
        if not match or match.group(2) in result:
            raise ValidationError("invalid SHA256SUMS line")
        result[match.group(2)] = match.group(1)
    packages = sorted(p.name for p in stage.iterdir() if p.suffix in (".deb", ".rpm"))
    if not packages or set(result) != set(packages):
        raise ValidationError("checksum filename set does not equal package assets")
    extras = [
        p.name for p in stage.iterdir()
        if p.is_file() and p.name != "SHA256SUMS" and p.suffix not in (".deb", ".rpm")
        and p.name not in HANDOFF_FILES
    ]
    if extras:
        raise ValidationError(f"unexpected release assets: {', '.join(sorted(extras))}")
    if any(sha256(stage / name) != digest for name, digest in result.items()):
        raise ValidationError("package checksum mismatch")
    return result


def validate_asset_names(names: list[str]) -> None:
    if len(names) != len(set(names)):
        raise ValidationError("release contains duplicate asset names")
    for name in names:
        if "/" in name or name in (".", "..") or name in HANDOFF_FILES:
            raise ValidationError(f"unsafe or reserved release asset name: {name}")
        if name != "SHA256SUMS" and Path(name).suffix not in (".deb", ".rpm"):
            raise ValidationError(f"unexpected release asset: {name}")


def _run(args: list[str]) -> str:
    try:
        return subprocess.check_output(args, text=True, stderr=subprocess.STDOUT).strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        detail = getattr(exc, "output", "")
        raise ValidationError(f"native metadata command failed: {' '.join(args)} {detail}") from exc


def package_metadata(path: Path, fmt: str) -> dict[str, str]:
    if fmt == "deb":
        lines = _run(["dpkg-deb", "-f", str(path), "Package", "Version", "Architecture"])
        try:
            values = dict(line.split(": ", 1) for line in lines.splitlines())
        except ValueError as exc:
            raise ValidationError(f"invalid Debian metadata in {path.name}") from exc
        if set(values) != {"Package", "Version", "Architecture"} or not all(values.values()):
            raise ValidationError(f"invalid Debian metadata in {path.name}")
        return {"name": values["Package"], "version": values["Version"], "arch": values["Architecture"], "release": ""}
    line = _run(["rpm", "-qp", "--qf", "%{NAME}\n%{VERSION}\n%{RELEASE}\n%{ARCH}\n", str(path)])
    values = line.splitlines()
    if len(values) != 4:
        raise ValidationError(f"invalid RPM metadata in {path.name}")
    return {"name": values[0], "version": values[1], "release": values[2], "arch": values[3]}


def is_extension_package(name: str, family: str) -> bool:
    # Fixed releases retain the original VMOD names for storage backends.
    return name.startswith((family + "-vmod-", family + "-stevedore-"))


def is_engine_package(name: str, family: str) -> bool:
    prefix = "vinyl-cache" if family == "vinyl" else "varnish"
    return name == prefix or (name.startswith(prefix + "-") and not is_extension_package(name, family))


def required_engine_packages(family: str, fmt: str) -> set[str]:
    runtime = "vinyl-cache" if family == "vinyl" else "varnish"
    return {runtime, runtime + ("-dev" if fmt == "deb" else "-devel")}


def package_revision(meta: dict[str, str], family: str, engine_version: str, fmt: str) -> str:
    engine_name = is_engine_package(meta["name"], family)
    if fmt == "deb":
        if engine_name:
            prefix = engine_version + "-"
            if not meta["version"].startswith(prefix):
                raise ValidationError("engine package version does not match source tag")
            revision = meta["version"][len(prefix):]
        else:
            marker = f"~{family}{engine_version}."
            if marker not in meta["version"]:
                raise ValidationError("VMOD Debian version does not match source tag")
            revision = meta["version"].rsplit(".", 1)[-1]
    else:
        marker = f"{family}{engine_version}."
        if engine_name:
            if meta["version"] != engine_version:
                raise ValidationError("engine package version does not match source tag")
            revision = meta["release"].split(".", 1)[0]
        elif marker in meta["release"]:
            revision = meta["release"].split(marker, 1)[1].split(".", 1)[0]
        else:
            raise ValidationError("RPM release does not match source tag")
    if not REV_RE.fullmatch(revision):
        raise ValidationError("package revision must be a positive decimal")
    return revision


def overlay_abi(path: Path, meta: dict, engine_version: str, fmt: str) -> str:
    if not is_extension_package(meta["name"], "varnish"):
        raise ValidationError("official-provider release contains an engine or foreign package")
    if fmt == "deb":
        if not re.fullmatch(re.escape(engine_version) + r"\+vmod.+-[1-9][0-9]*", meta["version"]):
            raise ValidationError("overlay version disagrees with the Varnish source version")
        deps = [dep.strip() for dep in _run(["dpkg-deb", "-f", str(path), "Depends"]).split(",")]
        abis = [dep for dep in deps if re.fullmatch(r"varnishd-abi-[a-f0-9]{40}", dep)]
        runtime = "varnish"
    else:
        if meta["version"] != engine_version or not re.fullmatch(r"1\.vmod.+\.[1-9][0-9]*(?:\.el10(?:[._][A-Za-z0-9]+)*)?", meta["release"]):
            raise ValidationError("overlay version disagrees with the Varnish source version")
        isa = {"x86_64": "(x86-64)", "aarch64": "(aarch-64)"}[meta["arch"]]
        runtime = "varnish" + isa
        deps = _run(["rpm", "-qp", "--requires", str(path)]).splitlines()
        abis = [dep for dep in deps if re.fullmatch(r"varnishd\(abi\)" + re.escape(isa) + r" = [a-f0-9]{40}", dep)]
    if runtime not in deps or len(abis) != 1:
        raise ValidationError("overlay must require native runtime presence and one strict ABI")
    if any(dep.startswith(runtime + " ") or dep.startswith(runtime + "(") for dep in deps):
        raise ValidationError("overlay must permit engine packaging revisions")
    return abis[0]


def validate_stage(stage: Path, tag: str, route_file: Path, publish_mode: str = "current") -> None:
    table = routes(route_file)
    family, engine_version, tag_revision, target, route = route_for_tag(tag, table)
    pin = legacy_manifest(tag, publish_mode)
    if pin is not None:
        validate_legacy_manifest(stage / "SHA256SUMS", pin)
    digests = checksum_map(stage)
    package_paths = sorted(stage / name for name in digests)
    if any(p.suffix != ("." + route["format"]) for p in package_paths):
        raise ValidationError("release mixes package formats or disagrees with route")
    revisions = set()
    metadata = []
    names = set()
    identities = set()
    for path in package_paths:
        meta = package_metadata(path, route["format"])
        if meta["arch"] != route["arch"]:
            raise ValidationError(f"{path.name}: architecture {meta['arch']} disagrees with route")
        if not (is_engine_package(meta["name"], family) or is_extension_package(meta["name"], family)):
            raise ValidationError(f"{path.name}: package family mismatch")
        identity = (meta["name"], meta["version"], meta["release"], meta["arch"])
        if identity in identities:
            raise ValidationError("release contains duplicate native package identities")
        identities.add(identity)
        names.add(meta["name"])
        metadata.append((path, meta))
    if family == "varnish" and names and all(is_extension_package(name, family) for name in names):
        abis = {overlay_abi(path, meta, engine_version, route["format"]) for path, meta in metadata}
        if len(abis) != 1:
            raise ValidationError("overlay packages require different engine ABIs")
        return
    revisions = {package_revision(meta, family, engine_version, route["format"]) for _, meta in metadata}
    if not required_engine_packages(family, route["format"]).issubset(names):
        raise ValidationError("release is missing required engine runtime or development package")
    if revisions != {tag_revision}:
        raise ValidationError("package revisions do not match source tag")


@contextmanager
def github_open(url: str, accept: str):
    headers = {"Accept": accept, "User-Agent": "vcache-repository"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers)) as response:
            yield response
    except OSError as exc:
        raise ValidationError(f"GitHub request failed: {url}") from exc


def api_json(path: str) -> dict:
    with github_open(API_ROOT + path, "application/vnd.github+json") as response:
        return json.load(response)


def fetch_asset(url: str, destination: Path) -> None:
    with github_open(url, "application/octet-stream") as response, destination.open("wb") as output:
        while block := response.read(1024 * 1024):
            output.write(block)


def fetch(tag: str, stage: Path, route_file: Path, publish_mode: str = "current") -> None:
    producer_tag, pin = producer_source(tag, route_file, publish_mode)
    if stage.exists() and any(stage.iterdir()):
        raise ValidationError("release stage must be empty")
    release = api_json(f"/repos/{PRODUCER_REPO}/releases/tags/{urllib.parse.quote(producer_tag, safe='')}")
    if release.get("tag_name") != producer_tag:
        raise ValidationError("release tag does not match requested source tag")
    if release.get("draft") is not False or release.get("prerelease") is not False:
        raise ValidationError("release must be non-draft and non-prerelease")
    if pin is None and release.get("immutable") is not True:
        raise ValidationError("release must be immutable, non-draft, and non-prerelease")
    assets = release.get("assets", [])
    if any(asset.get("state") != "uploaded" for asset in assets):
        raise ValidationError("release contains an asset that is not uploaded")
    names = [asset.get("name", "") for asset in assets]
    validate_asset_names(names)
    if "SHA256SUMS" not in names:
        raise ValidationError("SHA256SUMS is missing")
    stage.mkdir(parents=True, exist_ok=True)
    if pin is not None:
        manifest = next(asset for asset in assets if asset["name"] == "SHA256SUMS")
        fetch_asset(manifest["url"], stage / "SHA256SUMS")
        validate_legacy_manifest(stage / "SHA256SUMS", pin)
    for asset in assets:
        name = asset["name"]
        if pin is not None and name == "SHA256SUMS":
            continue
        fetch_asset(asset["url"], stage / name)
    validate_stage(stage, tag, route_file, publish_mode)
    (stage / ".source-tag").write_text(tag + "\n")
    (stage / ".validated").write_text("ok\n")


def verify_command(stage: Path, route_file: Path, publish_mode: str = "current") -> None:
    marker = stage / ".source-tag"
    if not marker.is_file() or not (stage / ".validated").is_file():
        raise ValidationError("stage is missing validated handoff markers")
    validate_stage(stage, marker.read_text().strip(), route_file, publish_mode)


def describe(stage: Path, route_file: Path) -> None:
    tag = (stage / ".source-tag").read_text().strip()
    family, _, _, target, route = route_for_tag(tag, routes(route_file))
    print("\t".join((family, target, route["format"], route["arch"], route["image"], route["platform"])))


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("fetch", "verify", "describe", "producer"))
    parser.add_argument("--tag")
    parser.add_argument("--stage", type=Path)
    parser.add_argument("--routes", type=Path, default=Path(__file__).parents[1] / "routes.tsv")
    args = parser.parse_args(argv)
    if args.command in ("producer", "fetch") and not args.tag:
        parser.error(f"{args.command} requires --tag")
    if args.command != "producer" and args.stage is None:
        parser.error(f"{args.command} requires --stage")
    publish_mode = os.environ.get("PUBLISH_MODE", "current")
    try:
        if args.command == "producer":
            producer_tag, pin = producer_source(args.tag, args.routes, publish_mode)
            print(f"{producer_tag}\t{pin or ''}")
        elif args.command == "fetch":
            fetch(args.tag, args.stage, args.routes, publish_mode)
        elif args.command == "verify":
            verify_command(args.stage, args.routes, publish_mode)
        else:
            describe(args.stage, args.routes)
    except ValidationError as exc:
        print(f"validation failed: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
