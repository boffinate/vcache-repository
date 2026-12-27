#!/usr/bin/env python3
"""Static browsable pages for the published repository roots."""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import string
import sys
import urllib.parse
from pathlib import Path

import release

PREFIX = "vinyl-cache/"
RESERVED = "index.html"
# Documentation lives in Git, not in the bucket, so relative README links have
# to point somewhere a reader of the published page can actually follow.
GITHUB_BLOB = "https://github.com/boffinate/vcache-repository/blob/main/"
FAMILIES = {"varnish": "Varnish", "vinyl": "Vinyl"}
MARKERS = {"deb": ("apt", "dists/stable/InRelease"), "rpm": ("rpm", "repodata/repomd.xml")}
SIGNED_FILES = {
    "deb": ("dists/stable/Release", "dists/stable/Release.gpg", "dists/stable/InRelease"),
    "rpm": ("repodata/repomd.xml", "repodata/repomd.xml.asc"),
}
CLIENT_EXTENSION = {"deb": "sources", "rpm": "repo"}
CURRENT_RELEASE = "current-release"
RPM_INDEX = "rpm-packages.tsv"
RELEASE_ID_RE = re.compile(r"([0-9]+)\.([0-9]+)\.([0-9]+)-r([1-9][0-9]*)")
FINGERPRINT_RE = re.compile(r"\b[0-9A-F]{40}\b")
MD5_RE = re.compile(r"^[0-9a-f]{32}$")

HEADING_RE = re.compile(r"^(#{1,2}) (\S.*)$")
FENCE_RE = re.compile(r"^~~~([A-Za-z0-9]*)$")
EXCLUDE_BEGIN = "<!-- BEGIN_EXCLUDE -->"
EXCLUDE_END = "<!-- END_EXCLUDE -->"
ITEM_RE = re.compile(r"^- (\S.*)$")
INLINE_RE = re.compile(r"`[^`]+`|\*\*[^*]+\*\*|\[[^\[\]]+\]\([^()\s]+\)")
# Anything Markdown would have treated as structure but this renderer does not
# implement: failing loudly keeps the README from silently rendering wrong.
UNSUPPORTED_INLINE = set("`*[]<>|")
UNSUPPORTED_BLOCK_RE = re.compile(r"^(#|-|\*|\+|>|\||=|\d+\.|```|    |\t)")


class SiteError(Exception):
    pass


def quote_path(path: str, directory: bool = False) -> str:
    quoted = "/".join(urllib.parse.quote(part, safe="") for part in path.split("/"))
    return quoted + "/" if directory else quoted


def attribute(value: str) -> str:
    return html.escape(value, quote=True)


def human_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    value = float(size)
    for unit in ("KiB", "MiB", "GiB"):
        value /= 1024
        if value < 1024:
            return f"{value:.1f} {unit}"
    return f"{value:.1f} GiB"


def escape_plain(text: str) -> None | str:
    unsupported = UNSUPPORTED_INLINE.intersection(text)
    if unsupported:
        raise SiteError(f"unsupported Markdown syntax near {''.join(sorted(unsupported))!r}")
    return html.escape(text)


def link_target(url: str) -> str:
    if url.startswith(("https://", "http://", "mailto:", "#")):
        return url
    if url.startswith("/") or ".." in url.split("/"):
        raise SiteError(f"unsupported link target: {url}")
    return GITHUB_BLOB + url


def render_inline(text: str) -> str:
    if "![" in text:
        raise SiteError("images cannot be published: the site has no assets of its own")
    out, position = [], 0
    for match in INLINE_RE.finditer(text):
        out.append(escape_plain(text[position:match.start()]))
        token = match.group(0)
        if token.startswith("`"):
            out.append("<code>" + html.escape(token[1:-1]) + "</code>")
        elif token.startswith("**"):
            out.append("<strong>" + escape_plain(token[2:-2]) + "</strong>")
        else:
            label, _, target = token[1:-1].partition("](")
            out.append(f'<a href="{attribute(link_target(target))}">{escape_plain(label)}</a>')
        position = match.end()
    out.append(escape_plain(text[position:]))
    return "".join(out)


def strip_excluded(text: str) -> str:
    """Drop README regions fenced by the exclusion markers, which hold content for GitHub readers only."""
    kept, excluding = [], False
    for number, line in enumerate(text.splitlines(), 1):
        marker = line.strip()
        if marker == EXCLUDE_BEGIN:
            if excluding:
                raise SiteError(f"line {number}: nested {EXCLUDE_BEGIN}")
            excluding = True
        elif marker == EXCLUDE_END:
            if not excluding:
                raise SiteError(f"line {number}: {EXCLUDE_END} without a matching {EXCLUDE_BEGIN}")
            excluding = False
        elif not excluding:
            kept.append(line)
    if excluding:
        raise SiteError(f"unterminated {EXCLUDE_BEGIN}")
    return "\n".join(kept) + "\n"


def render_markdown(text: str) -> str:
    """Render exactly the Markdown subset the README uses, rejecting the rest."""
    lines = strip_excluded(text).splitlines()
    out, index = [], 0
    while index < len(lines):
        line = lines[index]
        if not line.strip():
            index += 1
            continue
        if FENCE_RE.match(line):
            index += 1
            block = []
            while index < len(lines) and lines[index] != "~~~":
                if FENCE_RE.match(lines[index]):
                    raise SiteError("nested fenced block")
                block.append(lines[index])
                index += 1
            if index == len(lines):
                raise SiteError("unterminated fenced block")
            index += 1
            out.append("<pre><code>" + html.escape("\n".join(block)) + "</code></pre>")
            continue
        heading = HEADING_RE.match(line)
        if heading:
            level = len(heading.group(1))
            out.append(f"<h{level}>{render_inline(heading.group(2))}</h{level}>")
            index += 1
            continue
        if ITEM_RE.match(line):
            items = []
            while index < len(lines):
                item = ITEM_RE.match(lines[index])
                if not item:
                    break
                items.append(f"<li>{render_inline(item.group(1))}</li>")
                index += 1
            out.append("<ul>" + "".join(items) + "</ul>")
            continue
        paragraph = []
        while index < len(lines) and lines[index].strip():
            if paragraph and (FENCE_RE.match(lines[index]) or HEADING_RE.match(lines[index])
                              or ITEM_RE.match(lines[index])):
                break
            if UNSUPPORTED_BLOCK_RE.match(lines[index]):
                raise SiteError(f"unsupported Markdown block: {lines[index]!r}")
            paragraph.append(lines[index].strip())
            index += 1
        out.append("<p>" + render_inline(" ".join(paragraph)) + "</p>")
    return "\n".join(out)


def readme_title(text: str) -> str:
    for line in text.splitlines():
        heading = HEADING_RE.match(line)
        if heading and len(heading.group(1)) == 1:
            return heading.group(2)
    raise SiteError("the README has no top-level heading")


def check_fingerprint(readme: str, fingerprint: str) -> None:
    """The root page advertises the archive key, so it must name the signing key in use."""
    found = set(FINGERPRINT_RE.findall(readme))
    if not found:
        raise SiteError("the README advertises no archive-key fingerprint")
    if found != {fingerprint.upper()}:
        raise SiteError("the README fingerprint disagrees with the configured archive key")


def parse_listing(document: dict) -> tuple[list[dict], dict[str, str]]:
    entries: list[dict] = []
    pages: dict[str, str] = {}
    for item in document.get("Contents") or []:
        key = item["Key"]
        if not key.startswith(PREFIX) or key.endswith("/"):
            continue
        path = key[len(PREFIX):]
        if path == RESERVED or path.endswith("/" + RESERVED):
            pages[path] = (item.get("ETag") or "").strip('"')
            continue
        entries.append({
            "path": path,
            "size": int(item.get("Size") or 0),
            "modified": str(item.get("LastModified") or ""),
        })
    entries.sort(key=lambda entry: entry["path"])
    return entries, pages


def build_tree(entries: list[dict]) -> dict[str, dict]:
    tree: dict[str, dict] = {"": {"dirs": set(), "files": []}}
    for entry in entries:
        parts = entry["path"].split("/")
        directory = ""
        for part in parts[:-1]:
            child = f"{directory}{part}/"
            tree.setdefault(child, {"dirs": set(), "files": []})
            tree[directory]["dirs"].add(child)
            directory = child
        tree[directory]["files"].append(entry)
    return tree


def parse_packages(text: str) -> list[dict[str, str]]:
    stanzas: list[dict[str, str]] = []
    current: dict[str, str] = {}
    field = ""
    for line in text.splitlines():
        if not line.strip():
            if current:
                stanzas.append(current)
                current, field = {}, ""
            continue
        if line[0] in " \t":
            if not field:
                raise SiteError("Packages continuation line without a field")
            current[field] += "\n" + line.strip()
            continue
        name, separator, value = line.partition(":")
        if not separator:
            raise SiteError(f"malformed Packages line: {line!r}")
        field = name.strip()
        current[field] = value.strip()
    if current:
        stanzas.append(current)
    return stanzas


def parse_rpm_filename(name: str) -> dict[str, str]:
    """RPM filenames carry no Epoch, so the result is an NVRA and never a NEVRA."""
    if not name.endswith(".rpm"):
        raise SiteError(f"not an RPM filename: {name!r}")
    stem, _, arch = name[:-len(".rpm")].rpartition(".")
    stem, _, revision = stem.rpartition("-")
    package, _, version = stem.rpartition("-")
    if not (package and version and revision and arch):
        raise SiteError(f"malformed RPM filename: {name!r}")
    return {"name": package, "version": version, "release": revision, "arch": arch}


def target_status(routes_table: dict[str, dict[str, str]], keys: set[str],
                  archives: dict[str, list[str]] | None = None) -> list[dict]:
    rows = []
    for target, route in routes_table.items():
        fmt = route["format"]
        root, marker = MARKERS[fmt]
        paths = {
            family: f"{root}/{family}/{target}/"
            for family in FAMILIES
            if f"{root}/{family}/{target}/{marker}" in keys or f"{root}/{family}/{target}/" in (archives or {})
        }
        rows.append({
            "target": target,
            "format": fmt,
            "arch": route["arch"],
            "paths": paths,
        })
    return rows


def client_filename(fmt: str, family: str) -> str:
    return f"vcache-{family}.{CLIENT_EXTENSION[fmt]}"


def binary_packages(arch: str) -> str:
    return f"dists/stable/main/binary-{arch}/Packages"


def rpm_files(tree: dict[str, dict], path: str) -> dict[str, dict]:
    directory = path + "Packages/"
    return {entry["path"][len(directory):]: entry for entry in tree.get(directory, {}).get("files", [])
            if entry["path"].endswith(".rpm")}


def parse_rpm_index(text: str, key: str, files: dict[str, dict]) -> dict[str, dict[str, str]]:
    index = {}
    for number, line in enumerate(text.splitlines(), 1):
        fields = line.split("\t")
        if len(fields) != 5 or not all(fields) or fields[0] in index:
            raise SiteError(f"invalid RPM index row {number}: {key}")
        filename, name, version, release_number, arch = fields
        index[filename] = {"name": name, "version": version, "release": release_number, "arch": arch}
    if index.keys() != files.keys():
        raise SiteError(f"RPM index does not match package filenames: {key}")
    return index


def release_order(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.split(r"\.|-r", version))


def completed_releases(routes_table: dict[str, dict[str, str]], tree: dict[str, dict],
                       keys: set[str]) -> dict[str, list[str]]:
    archives = {}
    for target, route in routes_table.items():
        fmt = route["format"]
        root, _ = MARKERS[fmt]
        for family in FAMILIES:
            path = f"{root}/{family}/{target}/"
            directory = path + "releases/"
            required = (*SIGNED_FILES[fmt], client_filename(fmt, family))
            if fmt == "deb":
                required += (binary_packages(route["arch"]),)
            else:
                required += (RPM_INDEX,)
            versions = []
            for fixed in sorted(tree.get(directory, {}).get("dirs", [])):
                version = fixed[len(directory):-1]
                # Fixed configuration is uploaded after the signed metadata and package payloads.
                if not RELEASE_ID_RE.fullmatch(version) or not all(fixed + name in keys for name in required):
                    continue
                if fmt == "deb" and fixed + "pool/" not in tree:
                    continue
                if fmt == "rpm" and not rpm_files(tree, fixed):
                    continue
                versions.append(version)
            if versions:
                archives[path] = sorted(versions, key=release_order, reverse=True)
    return archives


def input_keys(entries: list[dict], routes_table: dict[str, dict[str, str]]) -> list[str]:
    keys = {entry["path"] for entry in entries}
    archives = completed_releases(routes_table, build_tree(entries), keys)
    inputs = []
    for row in target_status(routes_table, keys, archives):
        fmt = row["format"]
        for path in row["paths"].values():
            inputs.append(path + CURRENT_RELEASE)
            if fmt == "deb":
                packages = binary_packages(row["arch"])
                inputs.append(path + packages)
            else:
                packages = RPM_INDEX
            inputs.extend(f"{path}releases/{version}/{packages}" for version in archives.get(path, []))
    return [PREFIX + key for key in sorted(inputs) if key in keys]


def table(headers: list[str], rows: list[list[str]]) -> str:
    head = "".join(f"<th>{html.escape(header)}</th>" for header in headers)
    body = "".join("<tr>" + "".join(row) + "</tr>" for row in rows)
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def target_table(rows: list[dict]) -> str:
    lines = []
    for row in rows:
        links = []
        for family, label in FAMILIES.items():
            path = row["paths"].get(family)
            if path:
                link = f'<a href="{attribute(quote_path(path.rstrip("/"), directory=True))}">Browse {label}</a>'
            else:
                link = '<span class="pending">not yet published</span>'
            links.append(f"<td>{link}</td>")
        lines.append([
            f'<td class="name path">{html.escape(row["target"])}</td>',
            f'<td>{html.escape(row["format"])}</td>',
            f'<td>{html.escape(row["arch"])}</td>',
            *links,
        ])
    return '<h2 id="targets">Targets</h2>\n' + table(["Target", "Format", "Architecture", *FAMILIES.values()], lines)


def deb_table(stanzas: list[dict[str, str]], heading: str) -> str:
    rows = []
    for stanza in sorted(stanzas, key=lambda item: (item.get("Package", ""), item.get("Version", ""))):
        filename = stanza.get("Filename", "")
        name = html.escape(stanza.get("Package", ""))
        cell = f'<a href="{attribute(quote_path(filename))}">{name}</a>' if filename else name
        rows.append([
            f'<td class="name path">{cell}</td>',
            f'<td class="path">{html.escape(stanza.get("Version", ""))}</td>',
            f'<td>{html.escape(stanza.get("Architecture", ""))}</td>',
            f'<td class="size">{human_size(int(stanza.get("Size") or 0))}</td>',
        ])
    return f"<h2>{heading}</h2>\n" + table(["Package", "Version", "Architecture", "Size"], rows)


def rpm_table(files: dict[str, dict], index: dict[str, dict[str, str]], heading: str) -> str:
    rows = []
    for name, nvra in sorted(index.items()):
        link = f'<a href="{attribute(quote_path("Packages/" + name))}">{html.escape(nvra["name"])}</a>'
        rows.append([
            f'<td class="name path">{link}</td>',
            f'<td class="path">{html.escape(nvra["version"])}</td>',
            f'<td class="path">{html.escape(nvra["release"])}</td>',
            f'<td>{html.escape(nvra["arch"])}</td>',
            f'<td class="size">{human_size(files[name]["size"])}</td>',
        ])
    return f"<h2>{heading} (NVRA)</h2>\n" + table(
        ["Name", "Version", "Release", "Architecture", "Size"], rows)


def release_selector(versions: list[str], active: str, has_current: bool, selected: str | None) -> str:
    prefix = "../" if selected else "releases/"
    choices = [(version, version, prefix + version + "/") for version in versions]
    if has_current:
        label = f"Current ({active})" if active else "Current"
        choices.insert(0, ("", label, "../../"))
    choices_html = "".join(f'<li><span aria-current="page">{label}</span></li>' if version == selected
                           else f'<li><a href="{href}">{label}</a></li>' for version, label, href in choices)
    description = "Current follows updates. " if has_current else ""
    if versions:
        description += "Numbered releases retain the selected package set."
    return ('<h2 id="releases">Releases</h2>\n'
            f'<nav aria-labelledby="releases"><ul class="releases">{choices_html}</ul></nav>\n'
            f'<p>{description}</p>')


def install_instructions(fmt: str, engine: str, client: str, default: str = "", fixed: bool = False, official: bool = False) -> str:
    home = "../../../../../" if fixed else "../../../"
    if fmt == "deb":
        destination = "/etc/apt/sources.list.d/vcache.sources"
        refresh = "sudo apt-get update"
        install = "sudo apt-get install"
        preparation = "instructions for the signing key and APT prerequisites"
        vmod = f"use the package name and version from the table in <code>{install} package=version</code>."
    else:
        destination = "/etc/yum.repos.d/vcache.repo"
        refresh = "sudo dnf makecache --refresh"
        install = "sudo dnf install"
        preparation = "instructions for the signing key, DNF prerequisites and EPEL"
        vmod = f"use the package name, version, release and architecture in <code>{install} name-version-release.arch</code>."
    vmod_steps = vmod if fixed else f"use <code>{install}</code> with the package name."
    steps = [
        "<h2>Install</h2>",
        f'<p>Follow the <a href="{home}">{preparation}</a> to prepare your system. Save this <a href="{client}">repository configuration</a> '
        f'as <code>{destination}</code>, replacing any existing configuration for this repository. Refresh the package metadata and install the engine.</p>',
        f"<pre><code>{refresh}\n{install} {html.escape(engine)}</code></pre>",
        f"<p>To add a VMOD or stevedore, {vmod_steps}</p>",
    ]
    if official:
        steps.insert(1, '<p>Varnish Software supplies the engine and SDK. This repository supplies additional VMODs and stevedores. Install both repository keys using the setup instructions. Existing third-party engine installations need an explicit migration.</p>')
    if fixed:
        switch = "Choose another release above to change versions."
        if default:
            switch = (f'To resume updates, replace the file with the <a href="{default}">current repository configuration</a> '
                      'and refresh package metadata.')
        steps.append("<p>For a new installation, start with this configuration. If a newer engine is already installed, "
                     "explicitly downgrade it and any installed VMODs together.</p>")
        steps.append(f"<p>This configuration stays on the selected release. {switch}</p>")
    return "\n".join(steps)


def listing_body(directory: str, node: dict, extra: str) -> str:
    rows = []
    for child in sorted(node["dirs"]):
        name = child[len(directory):]
        rows.append([
            f'<td class="name path"><a href="{attribute(quote_path(name))}">{html.escape(name)}</a></td>',
            '<td class="size">-</td>',
            '<td class="time"></td>',
        ])
    for entry in sorted(node["files"], key=lambda item: item["path"]):
        name = entry["path"][len(directory):]
        rows.append([
            f'<td class="name path"><a href="{attribute(quote_path(name))}">{html.escape(name)}</a></td>',
            f'<td class="size">{human_size(entry["size"])}</td>',
            f'<td class="time">{html.escape(entry["modified"])}</td>',
        ])
    parts = [f'<h1>Index of <span class="path">/{html.escape(PREFIX + directory)}</span></h1>',
             '<p class="up"><a href="../">Parent directory</a></p>']
    if extra:
        parts.append(extra)
    parts.append("<h2>Contents</h2>")
    parts.append(table(["Name", "Size", "Last modified"], rows))
    return "\n".join(parts)


def render(template: str, title: str, body: str) -> str:
    return string.Template(template).substitute(title=html.escape(title), body=body)


def repository_sections(row: dict, family: str, path: str, versions: list[str], keys: set[str],
                        tree: dict[str, dict], inputs: dict[str, str]) -> dict[str, str]:
    fmt = row["format"]
    _, marker = MARKERS[fmt]
    engine = "vinyl-cache" if family == "vinyl" else "varnish"
    packages = binary_packages(row["arch"])
    has_current = path + marker in keys
    active = inputs.get(PREFIX + path + CURRENT_RELEASE, "").strip() if has_current else ""
    if not RELEASE_ID_RE.fullmatch(active):
        active = ""
    filename = client_filename(fmt, family)
    current_config = filename if fmt == "deb" else "../" + filename
    current_config_key = path + filename if fmt == "deb" else path.rsplit("/", 2)[0] + "/" + filename
    current_config_exists = has_current and current_config_key in keys
    default = "../../" + current_config if current_config_exists else ""

    extras = {}
    active_rpms = {}
    active_overlay = False
    for version in versions:
        fixed = f"{path}releases/{version}/"
        if fmt == "deb":
            key = PREFIX + fixed + packages
            stanzas = parse_packages(inputs.get(key, ""))
            # An unversioned fallback could select a different build from the system distribution.
            expected = version.replace("-r", "-")
            overlay = family == "varnish" and stanzas and all(release.is_extension_package(stanza.get("Package", ""), family) for stanza in stanzas)
            source_version = version.split("-r")[0]
            if overlay and not all(stanza.get("Version", "").startswith(source_version + "+vmod") for stanza in stanzas):
                raise SiteError(f"overlay source version disagrees with {version}: {key}")
            if not overlay and [stanza.get("Version") for stanza in stanzas if stanza.get("Package") == engine] != [expected]:
                raise SiteError(f"APT index must contain exactly one {engine} at {expected}: {key}")
            if any(fixed + stanza.get("Filename", "") not in keys for stanza in stanzas):
                raise SiteError(f"missing package from APT index: {key}")
            package_table = deb_table(stanzas, "Packages")
            exact_name = f"\"varnish={source_version}-*\"" if overlay else f"{engine}={expected}"
        else:
            files = rpm_files(tree, fixed)
            key = PREFIX + fixed + RPM_INDEX
            index = parse_rpm_index(inputs.get(key, ""), key, files)
            engines = [nvra for nvra in index.values() if nvra["name"] == engine]
            overlay = family == "varnish" and index and all(release.is_extension_package(item["name"], family) for item in index.values())
            if not overlay and len(engines) != 1:
                raise SiteError(f"RPM index must contain exactly one {engine} package: {key}")
            # The producer's asset filename can differ from the native RPM version.
            if overlay:
                source_version = version.split("-r")[0]
                if not all(item["version"] == source_version for item in index.values()):
                    raise SiteError(f"overlay source version disagrees with {version}: {key}")
                exact_name = f"varnish-{source_version}"
            else:
                runtime = engines[0]
                if f"{runtime['version']}-r{runtime['release'].split('.')[0]}" != version:
                    raise SiteError(f"RPM index does not match {version}: {key}")
                exact_name = "{name}-{version}-{release}.{arch}".format_map(runtime)
            package_table = rpm_table(files, index, "Packages")
            if version == active:
                active_rpms = index
        if version == active:
            active_overlay = bool(overlay)
        extras[fixed] = "\n".join((release_selector(versions, active, has_current, version),
                                   install_instructions(fmt, exact_name, filename, default, fixed=True, official=bool(overlay)),
                                   package_table))

    sections = [release_selector(versions, active, has_current, "" if has_current else None)]
    if current_config_exists:
        initial_engine = engine
        if active_overlay:
            source_version = active.split("-r")[0]
            initial_engine = f'"varnish={source_version}-*"' if fmt == "deb" else f"varnish-{source_version}"
        sections.append(install_instructions(fmt, initial_engine, current_config, official=active_overlay))
    if fmt == "deb":
        text = inputs.get(PREFIX + path + packages)
        if has_current and text is not None:
            sections.append(deb_table(parse_packages(text), "Current packages"))
    elif has_current:
        stored = rpm_files(tree, path)
        # The live Packages directory retains older payloads for clients with cached metadata.
        if active_rpms and active_rpms.keys() <= stored.keys():
            sections.append(rpm_table(stored, active_rpms, "Current packages"))
        elif stored:
            sections.append('<p>The table reads versions from stored filenames and may include earlier builds.</p>')
            fallback = {name: parse_rpm_filename(name) for name in stored}
            sections.append(rpm_table(stored, fallback, "Stored packages"))
    extras[path] = "\n".join(sections)
    return extras


def build_pages(listing: dict, routes_table: dict[str, dict[str, str]], readme: str,
                template: str, inputs: dict[str, str], fingerprint: str) -> dict[str, str]:
    check_fingerprint(readme, fingerprint)
    entries, _ = parse_listing(listing)
    keys = {entry["path"] for entry in entries}
    archives = completed_releases(routes_table, build_tree(entries), keys)
    rows = target_status(routes_table, keys, archives)

    visible = []
    for entry in entries:
        root, separator, tail = entry["path"].partition("/releases/")
        if separator and tail.split("/", 1)[0] not in archives.get(root + "/", []):
            continue
        visible.append(entry)
    tree = build_tree(visible)
    extras = {}
    for row in rows:
        for family, path in row["paths"].items():
            extras.update(repository_sections(row, family, path, archives.get(path, []), keys, tree, inputs))

    pages = {PREFIX + RESERVED: render(template, readme_title(readme),
                                       render_markdown(readme) + "\n" + target_table(rows))}
    for directory, node in sorted(tree.items()):
        if not directory:
            continue
        pages[PREFIX + directory + RESERVED] = render(
            template, f"Index of /{PREFIX}{directory}", listing_body(directory, node, extras.get(directory, "")))
    return pages


def plan(listing: dict, site: Path) -> list[str]:
    _, existing = parse_listing(listing)
    lines = []
    for path in sorted(site.rglob("*")):
        if not path.is_file():
            continue
        key = path.relative_to(site).as_posix()
        # R2 reports the MD5 of single-part uploads as the ETag; anything else
        # (a multipart-style ETag, or no entry at all) cannot be compared.
        digest = hashlib.md5(path.read_bytes(), usedforsecurity=False).hexdigest()
        etag = existing.get(key[len(PREFIX):], "")
        action = "skip" if MD5_RE.match(etag) and etag == digest else "upload"
        lines.append(f"{action}\t{key}")
    return lines


def load_listing(path: Path) -> dict:
    return json.loads(path.read_text() or "{}")


def command_build(args: argparse.Namespace) -> None:
    listing = load_listing(args.listing)
    entries, _ = parse_listing(listing)
    routes_table = release.routes(args.routes)
    inputs = {}
    for key in input_keys(entries, routes_table):
        source = args.inputs_dir / key
        if not source.is_file():
            raise SiteError(f"missing downloaded site input: {key}")
        inputs[key] = source.read_text()
    pages = build_pages(listing, routes_table, args.readme.read_text(),
                        args.template.read_text(), inputs, args.fingerprint)
    for key, page in pages.items():
        destination = args.out / key
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(page)


def command_plan(args: argparse.Namespace) -> None:
    for line in plan(load_listing(args.listing), args.site):
        print(line)


def command_inputs(args: argparse.Namespace) -> None:
    entries, _ = parse_listing(load_listing(args.listing))
    for key in input_keys(entries, release.routes(args.routes)):
        print(key)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build")
    build.add_argument("--listing", type=Path, required=True)
    build.add_argument("--routes", type=Path, default=Path(__file__).parents[1] / "routes.tsv")
    build.add_argument("--readme", type=Path, default=Path(__file__).parents[1] / "README.md")
    build.add_argument("--template", type=Path, default=Path(__file__).parents[1] / "site/page.html.tmpl")
    build.add_argument("--inputs-dir", type=Path, required=True)
    build.add_argument("--fingerprint", required=True)
    build.add_argument("--out", type=Path, required=True)
    build.set_defaults(handler=command_build)
    planner = sub.add_parser("plan")
    planner.add_argument("--listing", type=Path, required=True)
    planner.add_argument("--site", type=Path, required=True)
    planner.set_defaults(handler=command_plan)
    lister = sub.add_parser("inputs")
    lister.add_argument("--listing", type=Path, required=True)
    lister.add_argument("--routes", type=Path, default=Path(__file__).parents[1] / "routes.tsv")
    lister.set_defaults(handler=command_inputs)
    args = parser.parse_args(argv)
    try:
        args.handler(args)
    except (SiteError, release.ValidationError) as exc:
        print(f"site generation failed: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
