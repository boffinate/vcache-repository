#!/usr/bin/env python3
"""Offline checks for producer selection and archive handoff validation."""
from contextlib import ExitStack, redirect_stdout
from hashlib import sha256
from io import StringIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch

import release

ROUTES = Path(__file__).parents[1] / "routes.tsv"
CANONICAL = "vinyl-9.1.0-r4-debian-13-amd64"
LEGACY = "vinyl-9.1.0-debian-13-amd64"


class LegacyPinCoverageTests(TestCase):
    def test_pins_cover_each_legacy_wave_and_route(self):
        expected = {
            f"{wave}-{target}"
            for wave in ("vinyl-9.1.0-r4", "varnish-9.1.0-r3", "vinyl-9.0.1-r7", "varnish-9.0.4-r3")
            for target in release.routes(ROUTES)
        }
        entries = [line.split("\t") for line in release.LEGACY_MANIFESTS.read_text().splitlines()
                   if line and not line.startswith("#")]
        self.assertEqual(len(entries), len(expected))
        self.assertEqual({tag for tag, _ in entries}, expected)
        for tag, digest in entries:
            with self.subTest(tag=tag):
                self.assertRegex(digest, r"^[0-9a-f]{64}$")


class LegacyReleaseTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.stage = Path(temporary.name) / "stage"
        self.payloads = {
            "vinyl-cache.deb": b"runtime",
            "vinyl-cache-dev.deb": b"development",
            "vinyl-vmod-example.deb": b"vmod",
        }
        self.payloads["SHA256SUMS"] = "".join(
            f"{sha256(data).hexdigest()}  {name}\n" for name, data in self.payloads.items()
        ).encode()
        manifest_digest = sha256(self.payloads["SHA256SUMS"]).hexdigest()
        self.pins = Path(temporary.name) / "pins.tsv"
        self.pins.write_text(f"{CANONICAL}\t{manifest_digest}\n")
        self.producer = {
            "tag_name": LEGACY,
            "immutable": False,
            "draft": False,
            "prerelease": False,
            "assets": [{"name": name, "state": "uploaded", "url": name} for name in self.payloads],
        }
        self.revision = 4

        patches = ExitStack()
        self.addCleanup(patches.close)
        patches.enter_context(patch.object(release, "LEGACY_MANIFESTS", self.pins))
        self.api = patches.enter_context(patch.object(release, "api_json", return_value=self.producer))
        self.download = patches.enter_context(patch.object(
            release, "fetch_asset", side_effect=lambda url, path: path.write_bytes(self.payloads[url])))
        self.metadata = patches.enter_context(patch.object(release, "package_metadata", side_effect=self.package_metadata))

    def package_metadata(self, path, _):
        version = f"9.1.0-{self.revision}"
        if path.stem.startswith("vinyl-vmod-"):
            version = f"1.2.3-1~vinyl9.1.0.{self.revision}"
        return {"name": path.stem, "version": version, "arch": "amd64", "release": ""}

    def test_archive_keeps_canonical_stage_and_describe(self):
        release.fetch(CANONICAL, self.stage, ROUTES, "archive")
        self.api.assert_called_once_with(f"/repos/{release.PRODUCER_REPO}/releases/tags/{LEGACY}")
        self.assertEqual((self.stage / ".source-tag").read_text(), CANONICAL + "\n")
        with patch.dict(os.environ, {"PUBLISH_MODE": "archive"}):
            self.assertEqual(release.main(["verify", "--stage", str(self.stage), "--routes", str(ROUTES)]), 0)
        output = StringIO()
        with redirect_stdout(output):
            release.describe(self.stage, ROUTES)
        self.assertEqual(output.getvalue(), "vinyl\tdebian-13-amd64\tdeb\tamd64\tdebian:13\tlinux/amd64\n")
        with self.assertRaisesRegex(release.ValidationError, "require archive mode"):
            release.verify_command(self.stage, ROUTES)

    def test_archive_requires_immutable_release_for_an_unpinned_tag(self):
        unpinned = "vinyl-9.1.0-r5-debian-13-amd64"
        self.producer["tag_name"] = unpinned
        with self.assertRaisesRegex(release.ValidationError, "immutable"):
            release.fetch(unpinned, self.stage, ROUTES, "archive")
        self.api.assert_called_once_with(f"/repos/{release.PRODUCER_REPO}/releases/tags/{unpinned}")
        self.download.assert_not_called()
        self.producer["immutable"] = True
        self.revision = 5
        release.fetch(unpinned, self.stage, ROUTES, "archive")
        release.verify_command(self.stage, ROUTES, "archive")

    def test_rejects_legacy_in_current_mode_and_unrevisioned_input(self):
        with self.assertRaisesRegex(release.ValidationError, "require archive mode"):
            release.fetch(CANONICAL, self.stage, ROUTES)
        with self.assertRaisesRegex(release.ValidationError, "positive revision"):
            release.fetch(LEGACY, self.stage, ROUTES, "archive")
        self.api.assert_not_called()

    def test_legacy_release_must_be_live_and_match_the_requested_producer_tag(self):
        for field, value in (("draft", True), ("prerelease", True), ("tag_name", CANONICAL)):
            with self.subTest(field=field), patch.dict(self.producer, {field: value}):
                with self.assertRaises(release.ValidationError):
                    release.fetch(CANONICAL, self.stage, ROUTES, "archive")
        self.download.assert_not_called()

    def test_fetch_rejects_a_different_manifest_before_downloading_packages(self):
        self.payloads["SHA256SUMS"] += b"\n"
        with self.assertRaisesRegex(release.ValidationError, "does not match the pinned digest"):
            release.fetch(CANONICAL, self.stage, ROUTES, "archive")
        self.download.assert_called_once_with("SHA256SUMS", self.stage / "SHA256SUMS")
        self.metadata.assert_not_called()
        self.assertFalse((self.stage / ".source-tag").exists())
        self.assertFalse((self.stage / ".validated").exists())

    def test_verify_rejects_replaced_packages_and_manifest(self):
        release.fetch(CANONICAL, self.stage, ROUTES, "archive")
        self.metadata.reset_mock()
        path = self.stage / "vinyl-cache.deb"
        path.write_bytes(b"replaced runtime")
        manifest = self.stage / "SHA256SUMS"
        manifest.write_text(manifest.read_text().replace(sha256(b"runtime").hexdigest(), release.sha256(path)))
        release.checksum_map(self.stage)
        with self.assertRaisesRegex(release.ValidationError, "does not match the pinned digest"):
            release.verify_command(self.stage, ROUTES, "archive")
        self.metadata.assert_not_called()

    def test_pinned_manifest_still_requires_the_native_revision(self):
        self.revision = 5
        with self.assertRaisesRegex(release.ValidationError, "package revisions do not match source tag"):
            release.fetch(CANONICAL, self.stage, ROUTES, "archive")


if __name__ == "__main__":
    main()
