"""Compatibility evidence for the game page: player reports (Recompa) and what each project says about devices (project_devices.json)."""
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

PROJECTS_PATH = Path(__file__).parent / "project_devices.json"
PICKER_MIN_REPORTS = 5
SAME_DEVICE = {"aynthormax": "aynthor", "aynthorpro": "aynthor", "aynthorbase": "aynthor"}  # same chip; the Thor Lite's differs


def device_key(name):
    """web/compat.js has the same function: the app's own device name has to land on the same key."""
    key = re.sub(r"[^a-z0-9]", "", name.lower()).removeprefix("moorechip")
    return SAME_DEVICE.get(key, key)


def device_label(names):
    label = re.sub(r"^Moorechip ", "", names.most_common(1)[0][0])
    return re.sub(r"^Ayn\b", "AYN", label)


def collect_reports(recompa_ports):
    """Returns (device labels by key, devices worth offering in the picker, repo -> report summary)."""
    names = defaultdict(Counter)
    reports = {}
    for port in recompa_ports:
        for fork in port["forks"]:
            repo = fork["repo"].lower()
            if repo in reports or not fork.get("reports"):
                continue
            devices = {}
            for report in fork["reports"]:
                key = device_key(report["device"])
                works = report["great"] + report["playable"]
                names[key][report["device"]] += works + report["broken"]
                entry = devices.setdefault(key, {"works": 0, "broken": 0, "date": "", "tag": ""})
                entry["works"] += works
                entry["broken"] += report["broken"]
                if report["last_at"][:10] >= entry["date"]:
                    entry.update(date=report["last_at"][:10], tag=report.get("last_tag", ""))
            reports[repo] = devices
    labels = {key: device_label(counts) for key, counts in names.items()}
    picker = sorted((key for key, counts in names.items() if counts.total() >= PICKER_MIN_REPORTS), key=lambda key: labels[key].lower())
    return labels, picker, reports


def compact_reports(devices, positions, current_tag):
    """[works, broken] over all devices, then per device position: [works, broken, last date, 1/0 on the current version or not]."""
    rows = {}
    for key, entry in devices.items():
        row = [entry["works"], entry["broken"], entry["date"]]
        if entry["tag"] and current_tag:
            row.append(int(entry["tag"] == current_tag))
        rows[str(positions[key])] = row
    return {"all": [sum(entry["works"] for entry in devices.values()), sum(entry["broken"] for entry in devices.values())], "by": rows}


def load_projects():
    return json.loads(PROJECTS_PATH.read_text(encoding="utf-8"))


def attach_compat(records, game_versions, recompa_ports, releases, aliases):
    """Adds APK facts and reports to repo records. Returns the device table and, per emulator or multi-game port, its APK and device notes."""
    labels, picker, reports = collect_reports(recompa_ports)
    projects = load_projects()
    for project in projects.values():
        project["devices"] = {device_key(name): note for name, note in project.get("devices", {}).items()}
        for name_key in project["devices"]:
            labels.setdefault(name_key, name_key)
    keys = sorted(labels)
    positions = {key: index for index, key in enumerate(keys)}
    for repo, record in records.items():
        names = aliases.get(repo, [repo])
        apk = next((releases[name]["apk"] for name in names if releases.get(name, {}).get("apk")), None)
        if apk:
            record["apk"] = [apk["tag"], apk["date"]]
        devices = next((reports[name] for name in names if name in reports), None)
        if devices:
            record["reports"] = compact_reports(devices, positions, apk["tag"] if apk else "")
    apps = {}
    for repo in {option["repo"].lower() for version in game_versions for option in version.get("options", [])}:
        app = {}
        if releases.get(repo, {}).get("apk"):
            app["apk"] = [releases[repo]["apk"]["tag"], releases[repo]["apk"]["date"]]
        project = projects.get(repo)
        if project:
            if project.get("requires"):
                app["requires"] = project["requires"]
            if project["devices"]:
                app["devices"] = {str(positions[key]): note for key, note in project["devices"].items()}
        if app:
            apps[repo] = app
    print(f"compatibility: {sum('reports' in record for record in records.values())} ports with player reports, {len(keys)} devices, {len(picker)} in the picker, {sum('devices' in app for app in apps.values())} projects with device notes")
    return {"devices": {"keys": keys, "picker": [[positions[key], labels[key]] for key in picker]}, "apps": apps}
