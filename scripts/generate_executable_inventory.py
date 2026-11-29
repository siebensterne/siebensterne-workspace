#!/usr/bin/env python3
"""Regenerate contracts/executable-inventory-2026-11-29.json deterministically.

R0.1 correction. Read-only over the exact R0 source checkouts; stdlib only;
no new dependency. Cargo targets are discovered with ``cargo metadata``
(the pinned toolchain already required by every gate) and every source path
is normalised against the checkout root, so a stale ``apps/paper-runner``
prefix or a ``..`` segment can never be emitted. Python console scripts are
read from pyproject.toml with tomllib; scripts and research queries are
discovered from the filesystem. --discover-only emits just the discovery
manifest used by scripts/check_contracts.py for live cross-validation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tomllib
from collections import Counter
from pathlib import Path

NAME = "executable-inventory-2026-11-29"
BASE_SHA = "3799ce8edc7d85a66ae1d9ac8d7ad20cdacd679a"
DATE = "2026-11-29"
WS = "siebensterne-workspace"
CLASSES = (
    "PRODUCTION_CANDIDATE",
    "SIMULATION_ONLY",
    "TEST_ONLY",
    "RESEARCH_ONLY",
    "VERIFICATION_ONLY",
    "RETIRED",
    "BLOCKED",
)
FACTS = {
    "fieldbook_provider_connector": "NO_CONCRETE_PROVIDER_CONNECTOR",
    "apps_paper_runner": "SIMULATION_ONLY_STARTUP_INTEGRATION_BOUNDARY",
    "paper_engine_run": "SIMULATION_ONLY_PENDING_ADMISSION_AND_STRATEGY",
    "simulated_broker": "TEST_ONLY_DETERMINISTIC_DOUBLE",
    "upstox_fyers_recorders": "PROTOTYPE_BLOCKED_PENDING_RIGHTS",
    "kite_ops": "VERIFICATION_ONLY_ORDER_PLACEMENT_HARD_DISABLED",
    "workspace_e2e": "VERIFICATION_ONLY_RIGHTS_REFUSAL_GATE",
    "rights_state": "UNKNOWN",
    "provider_collection": "DISABLED",
    "live_execution": "DISABLED",
    "dataset_admitted": False,
    "synthetic_market_shaped_tests": "RETIRED_UNDER_D11",
}
SCOPE = (
    "Every binary, Python CLI, provider recorder, broker-facing program, research command, "
    "CI-invoked script and test-only executable in the three checkouts (Workspace, Fieldbook, "
    "Nirnay) at the recorded heads. Build scripts (build.rs) are excluded as host-only "
    "compilation helpers."
)
NOTE = (
    "Inventory only. Recording an executable grants no right, admits no dataset, authorizes no "
    "collection, permits no market data and enables no live execution. Rights remain UNKNOWN; "
    "provider collection and live execution are DISABLED; G4/G5/G9 stay BLOCKED. Snapshot basis "
    "is base_sha " + BASE_SHA + "; the final Workspace head is omitted because of self-reference."
)
SNAPSHOT_BASIS = {
    "workspace_head_at_snapshot": BASE_SHA,
    "final_workspace_head": "OMITTED_SELF_REFERENCE",
    "note": (
        "The inventory is a point-in-time snapshot at base_sha " + BASE_SHA
        + ". Its own commit cannot be recorded inside itself (self-reference); the exact "
        "byte digest is bound in contracts/contract-index.json instead."
    ),
}
GATE_IMPACT = {
    "gate_statuses_changed": False,
    "overall_status": "BLOCKED",
    "blocked_gates_unchanged": ["G4", "G5", "G9"],
    "freeze_unchanged": True,
    "rights_unchanged": True,
}
KINDS = ("bin", "lib", "example", "test", "bench")
EXECUTABLE_KINDS = ("bin", "example", "test", "bench")
ENTRY_VERB = {"bin": "cargo run --bin ", "example": "cargo run --example ",
              "test": "cargo test --test ", "bench": "cargo bench --bench "}


def git(repo: Path, *args: str) -> str:
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                          timeout=120, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"git {args[0]} failed in {repo}: {proc.stderr.strip()}")
    return proc.stdout.strip()


def require_exact_checkout(root: Path, state: dict) -> dict:
    heads = state["source_heads_at_record_time"]
    out = {"workspace": BASE_SHA}
    for repo in ("fieldbook", "nirnay"):
        path = root / repo
        if not (path / "Cargo.toml").is_file():
            raise RuntimeError(f"missing exact checkout: {path}")
        head = git(path, "rev-parse", "HEAD")
        if head != heads[repo]:
            raise RuntimeError(f"{repo} head {head[:12]} != recorded {str(heads[repo])[:12]}")
        if git(path, "status", "--porcelain"):
            raise RuntimeError(f"{repo} checkout is dirty")
        out[repo] = head
    return out


def cargo_targets(repo_root: Path, extra_manifests: tuple[Path, ...] = ()) -> tuple[list[dict], dict]:
    proc = subprocess.run(
        ["cargo", "metadata", "--format-version", "1", "--no-deps", "--offline"],
        cwd=str(repo_root), capture_output=True, text=True, timeout=300, check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"cargo metadata failed in {repo_root}: {proc.stderr[-500:]}")
    data = json.loads(proc.stdout)
    targets: list[dict] = []
    kinds: Counter = Counter()
    for package in data["packages"]:
        deps = sorted({d["name"] for d in package.get("dependencies", [])})
        for target in package["targets"]:
            kind = next((k for k in KINDS if k in target["kind"]), None)
            if kind is None:
                continue  # build.rs is a host-only compilation helper
            kinds[kind] += 1
            if kind not in EXECUTABLE_KINDS:
                continue
            src = Path(target["src_path"]).resolve()
            try:
                rel = src.relative_to(repo_root.resolve()).as_posix()
            except ValueError as exc:
                raise RuntimeError(f"{src} escapes {repo_root}") from exc
            if rel == ".." or rel.startswith("../") or Path(rel).is_absolute():
                raise RuntimeError(f"unsafe source path: {rel}")
            targets.append({
                "package": package["name"],
                "target": target["name"],
                "kind": kind,
                "source_path": rel,
                "entry_point": ENTRY_VERB[kind] + target["name"],
                "dependencies": deps,
            })
    for extra_manifest in extra_manifests:
        proc2 = subprocess.run(
            ["cargo", "metadata", "--format-version", "1", "--no-deps", "--offline",
             "--manifest-path", str(extra_manifest)],
            cwd=str(repo_root), capture_output=True, text=True, timeout=300, check=False,
        )
        if proc2.returncode != 0:
            raise RuntimeError(f"cargo metadata failed for {extra_manifest}: {proc2.stderr[-500:]}")
        data2 = json.loads(proc2.stdout)
        for package in data2["packages"]:
            deps = sorted({d["name"] for d in package.get("dependencies", [])})
            for target in package["targets"]:
                kind = next((k for k in KINDS if k in target["kind"]), None)
                if kind is None:
                    continue
                kinds[kind] += 1
                if kind not in EXECUTABLE_KINDS:
                    continue
                src = Path(target["src_path"]).resolve()
                try:
                    rel = src.relative_to(repo_root.resolve()).as_posix()
                except ValueError as exc:
                    raise RuntimeError(f"{src} escapes {repo_root}") from exc
                if rel == ".." or rel.startswith("../") or Path(rel).is_absolute():
                    raise RuntimeError(f"unsafe source path: {rel}")
                targets.append({
                    "package": package["name"], "target": target["name"], "kind": kind,
                    "source_path": rel, "entry_point": ENTRY_VERB[kind] + target["name"],
                    "dependencies": deps,
                })
    return targets, dict(kinds)


def python_consoles(repo_root: Path) -> list[dict]:
    found: list[dict] = []
    for manifest in sorted(repo_root.rglob("pyproject.toml")):
        rel_parts = manifest.relative_to(repo_root).parts
        if "target" in rel_parts or ".git" in rel_parts or ".venv" in rel_parts:
            continue
        data = tomllib.loads(manifest.read_text(encoding="utf-8"))
        scripts = dict(data.get("project", {}).get("scripts", {}))
        entry_points = data.get("project", {}).get("entry-points", {})
        scripts.update(dict(entry_points.get("console_scripts", {})))
        prefix = manifest.relative_to(repo_root).as_posix()
        for name in sorted(scripts):
            found.append({
                "source_path": f"{prefix} -> {scripts[name]}",
                "entry_point": name,
                "target": scripts[name],
            })
    return found


def script_files(repo_root: Path) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {"sh": [], "py": [], "q": []}
    for path in sorted(repo_root.rglob("*")):
        if not path.is_file():
            continue
        parts = path.relative_to(repo_root).parts
        if any(p in ("target", ".git", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache") for p in parts):
            continue
        suffix = path.suffix.lstrip(".")
        if suffix in out:
            out[suffix].append(path.relative_to(repo_root).as_posix())
    return out


WORKSPACE_SCRIPTS = {
    "bootstrap.sh": ("VERIFICATION_ONLY", "ON_DEMAND_CLI", "clone or verify pinned source checkouts; writes local directories only"),
    "check_contracts.py": ("VERIFICATION_ONLY", "CI_JOB", "read-only contract/fixture/freeze verification; --out writes evidence JSON only"),
    "ci_report.sh": ("VERIFICATION_ONLY", "ON_DEMAND_CLI", "reads hosted CI conclusions; no provider contact"),
    "consistency.sh": ("VERIFICATION_ONLY", "CI_JOB", "read-only tool/lock/shared-file audit"),
    "e2e_paper_path.sh": ("VERIFICATION_ONLY", "CI_JOB", "builds producer/verifier, exercises rights refusal, writes evidence under a work dir; no paper replay"),
    "gates.sh": ("VERIFICATION_ONLY", "CI_JOB", "delegates to static gate surfaces; no data admission"),
    "ndc_cross_execution.sh": ("VERIFICATION_ONLY", "CI_JOB", "builds producer/verifier and runs typed NDC refusal cases; rights unknown"),
    "ndc_to_paper_dataset.sh": ("VERIFICATION_ONLY", "CI_JOB", "converts rights-refused neutral NDC fixture to opaque sequence-only JSONL; no market fields"),
    "package_review.sh": ("VERIFICATION_ONLY", "ON_DEMAND_CLI", "builds deterministic review ZIPs and manifests under a review directory"),
    "status.sh": ("VERIFICATION_ONLY", "ON_DEMAND_CLI", "reports heads, dirt, remotes and CI runs; read-only"),
    "test_package_review.py": ("TEST_ONLY", "IN_PROCESS_TEST", "pytest assertions over review-package logic; temporary paths only"),
}


def add(records: list[dict], kinds: list[str], **kw: object) -> None:
    required = ("name", "repository", "source_path", "entry_point", "runtime_dependencies",
                "data_origin", "rights_requirement", "storage_target", "side_effects",
                "execution_mode", "production_status", "test_status", "owner", "classification")
    missing = [key for key in required if key not in kw]
    if missing:
        raise RuntimeError(f"missing {missing} in {kw.get('name')}")
    if kw["classification"] not in CLASSES:
        raise RuntimeError(f"bad classification {kw['classification']}")
    kw.setdefault("synthetic_or_test_double", False)
    kw.setdefault("risk_note", "")
    if kw["synthetic_or_test_double"] and not kw["risk_note"]:
        raise RuntimeError(f"missing risk_note for {kw['name']}")
    records.append(dict(kw))
    kinds.append(kw["_target_kind"])  # type: ignore[attr-defined]


def rust_record(repo: str, target: dict) -> dict:
    kind = target["kind"]
    runtime = ["rustc/cargo 1.99.1"] + target["dependencies"][:8]
    base = dict(
        repository=repo,
        source_path=target["source_path"],
        entry_point=target["entry_point"],
        runtime_dependencies=runtime,
        data_origin="local crate inputs only; no provider contact",
        rights_requirement="NONE (no rights-controlled data)",
        storage_target="temporary/local artifact directory",
        side_effects=[f"executes {kind} target in-process; no network provider contact"],
        execution_mode={"bin": "ON_DEMAND_CLI", "example": "ON_DEMAND_CLI",
                        "test": "IN_PROCESS_TEST", "bench": "BENCHMARK"}[kind],
        production_status="NOT_PRODUCTION",
        test_status={"bin": "NONE", "example": "SELF_TEST_AVAILABLE",
                     "test": "TEST_ONLY", "bench": "SELF_TEST_AVAILABLE"}[kind],
        owner=f"{repo}:{target['package']}",
        synthetic_or_test_double=kind in ("test", "bench", "example"),
        risk_note=("Test/benchmark/example harness only; synthetic inputs and test doubles are not "
                   "rights-approved data or alpha evidence." if kind in ("test", "bench", "example") else ""),
        classification={"bin": "VERIFICATION_ONLY", "example": "RESEARCH_ONLY",
                        "test": "TEST_ONLY", "bench": "RESEARCH_ONLY"}[kind],
        name=target["target"],
        _target_kind=f"cargo:{kind}:{target['target']}",
    )
    if kind == "test":
        base["side_effects"] = ["compiles and runs an isolated integration test binary"]
    return base


FIELD_OVERRIDES = {
    "fieldbook": dict(
        classification="PRODUCTION_CANDIDATE",
        data_origin="configured source feed transport; no concrete provider connector present",
        rights_requirement="RIGHTS_EVIDENCE_REQUIRED; provider_rights 21 UNKNOWN; provider_collection DISABLED",
        storage_target="operator-configured journal directory (not provisioned here)",
        side_effects=["collector loop entry point; requires operator authorization; not deployed"],
        execution_mode="LONG_RUNNING",
        production_status="PRODUCTION_CANDIDATE_NOT_DEPLOYED_NO_CONNECTOR",
        test_status="CI_STATIC_GATES",
        synthetic_or_test_double=False,
        risk_note="",
    ),
    "ndc-conformance-producer": dict(
        classification="VERIFICATION_ONLY",
        data_origin="abstract non-market JSON spec; published test-only Ed25519 seed",
        rights_requirement="NONE (test-only key seed, no provider rights)",
        storage_target="isolated release/ledger directory",
        side_effects=["writes manifest.json, signature.json and artifacts/ for conformance only"],
        production_status="CONFORMANCE_FIXTURE_ONLY",
        test_status="CONFORMANCE_TEST_TARGET",
        synthetic_or_test_double=True,
        risk_note="Test-only signing seed and abstract spec; not a production release or rights evidence.",
    ),
    "xtask": dict(classification="VERIFICATION_ONLY", production_status="DEVELOPMENT_TOOL",
                  side_effects=["runs repository developer tasks"]),
}
NIR_OVERRIDES = {
    "dataset-execution-probe": dict(
        classification="SIMULATION_ONLY",
        data_origin="immutable point-in-time canonical events; no admitted dataset",
        rights_requirement="RIGHTS_APPROVED_DATASET_REQUIRED; admission and strategy absent",
        storage_target="local paper journal / report path",
        side_effects=["drives in-process PaperEngine with one operator-configured strategy intent; no broker SDK"],
        execution_mode="ON_DEMAND_CLI",
        production_status="SIMULATION_ONLY_PENDING_ADMISSION_AND_STRATEGY",
        test_status="NONE",
        synthetic_or_test_double=True,
        risk_note="Not an execution path: no admitted dataset, no approved strategy and no live routing; paper results are not alpha evidence.",
    ),
    "paper-runner-simulation": dict(
        name="paper-runner-simulation",
        classification="SIMULATION_ONLY",
        data_origin="explicitly labelled EphemeralSimulation JSON input",
        rights_requirement="NONE (no rights-controlled data; --persistent fails closed)",
        storage_target="operator-supplied output and OMS journal directory",
        side_effects=["writes bounded paper report; persistent startup fails closed without owner recovery root"],
        execution_mode="ON_DEMAND_CLI",
        production_status="STARTUP_INTEGRATION_BOUNDARY_NOT_LIVE",
        test_status="NONE",
        synthetic_or_test_double=True,
        risk_note="simulation/paper-runner is a synthetic startup-integration harness; no provider, holdout, experiment or live adapter.",
    ),
    "upstox-recorder": dict(
        classification="BLOCKED",
        data_origin="Upstox Market Data Feed V3 WebSocket (no entitlement provisioned)",
        rights_requirement="RIGHTS_EVIDENCE_REQUIRED; entitlement UNKNOWN; provider_collection DISABLED",
        storage_target="raw-frame journal under an operator output root (not provisioned)",
        side_effects=["opens provider socket when configured; prototype only, not authorized to run"],
        execution_mode="LONG_RUNNING",
        production_status="PROTOTYPE_BLOCKED_PENDING_RIGHTS",
        test_status="NONE",
        synthetic_or_test_double=False,
        risk_note="Prototype recorder; no rights grant, no admitted dataset; must not be run against a provider.",
    ),
    "nirnay-fyers-import": dict(
        classification="BLOCKED",
        data_origin="FYERS Data Socket export (no entitlement provisioned)",
        rights_requirement="RIGHTS_EVIDENCE_REQUIRED; entitlement UNKNOWN; provider_collection DISABLED",
        storage_target="local import output directory",
        side_effects=["projects FYERS frames when configured; prototype only, not authorized to run"],
        execution_mode="ON_DEMAND_CLI",
        production_status="PROTOTYPE_BLOCKED_PENDING_RIGHTS",
        test_status="NONE",
        synthetic_or_test_double=False,
        risk_note="Prototype FYERS import path; pending rights evidence and dataset admission.",
    ),
    "ndc-conformance-verifier": dict(
        classification="VERIFICATION_ONLY",
        data_origin="abstract non-market NDC v2 release fixture",
        rights_requirement="NONE (typed REJECT_RIGHTS_EVIDENCE refusal asserted)",
        storage_target="temporary verification directory",
        side_effects=["verifies canonical wire shape; refuses rights evidence"],
        production_status="CONFORMANCE_FIXTURE_ONLY",
        test_status="CONFORMANCE_TEST_TARGET",
        synthetic_or_test_double=True,
        risk_note="Abstract conformance vectors only; no rights approval or data admission.",
    ),
    "numeric_driver": dict(classification="TEST_ONLY", production_status="TEST_DRIVER",
                           data_origin="synthetic numeric vectors", synthetic_or_test_double=True,
                           risk_note="Synthetic differential vectors; not market data or alpha evidence."),
    "cost-cli": dict(classification="RESEARCH_ONLY", production_status="RESEARCH_COMMAND",
                     side_effects=["prints cost model estimates to stdout"]),
    "nirnay-fundamental": dict(classification="RESEARCH_ONLY", production_status="RESEARCH_COMMAND",
                               data_origin="provider-independent fundamental reference inputs",
                               side_effects=["writes fundamental reports to a local path"]),
    "nirnay-kdb": dict(classification="RESEARCH_ONLY", production_status="RESEARCH_COMMAND",
                       side_effects=["runs local kdb+ lab experiments over reference data"]),
    "neutral_decisions": dict(classification="VERIFICATION_ONLY", production_status="BENCHMARK_ONLY",
                              synthetic_or_test_double=True,
                              risk_note="Neutral decision benchmark uses synthetic inputs; not a trading result."),
    "production_components": dict(classification="VERIFICATION_ONLY", production_status="BENCHMARK_ONLY",
                                  synthetic_or_test_double=True,
                                  risk_note="Performance benchmark only; synthetic inputs are not admitted market data."),
    "simulation_gate": dict(classification="VERIFICATION_ONLY", production_status="SIMULATION_GATE_TEST",
                            synthetic_or_test_double=True,
                            risk_note="Deterministic simulation-gate test; scripted events are not rights evidence or alpha results."),
}
PYTHON_OVERRIDES = {
    "quantlab": dict(classification="RESEARCH_ONLY", data_origin="local/replay research datasets; no admitted dataset",
                     rights_requirement="RIGHTS_APPROVED_DATASET_REQUIRED before any market claim",
                     storage_target="research output directory",
                     side_effects=["runs research/backtest commands and writes local reports"],
                     execution_mode="ON_DEMAND_CLI", production_status="RESEARCH_COMMAND_NOT_PRODUCTION",
                     test_status="SELF_TEST_AVAILABLE"),
    "nirnay-risk-service": dict(classification="RESEARCH_ONLY", data_origin="canonical projections; no admitted dataset",
                                rights_requirement="RIGHTS_APPROVED_DATASET_REQUIRED",
                                storage_target="risk evidence directory",
                                side_effects=["evaluates risk policy over local projections"],
                                execution_mode="LONG_RUNNING", production_status="RESEARCH_SERVICE_NOT_PRODUCTION",
                                test_status="SELF_TEST_AVAILABLE"),
    "nirnay-kite": dict(classification="VERIFICATION_ONLY",
                        data_origin="read-only Kite login/orders/positions/instruments and private local policy",
                        rights_requirement="PRIVATE_POLICY_REQUIRED; order placement hard-disabled",
                        storage_target="private data directory with hash journal",
                        side_effects=["local auth via Keychain; read-only verification/reconciliation; LIVE_ROUTING_HARD_DISABLED"],
                        execution_mode="ON_DEMAND_CLI",
                        production_status="VERIFICATION_ONLY_ORDER_PLACEMENT_HARD_DISABLED",
                        test_status="SELF_TEST_AVAILABLE", order_placement="HARD_DISABLED",
                        rights_gate="LIVE_ROUTING_HARD_DISABLED"),
    "nirnay-fyers-recorder": dict(classification="BLOCKED",
                                  data_origin="FYERS Data Socket SDK callbacks (no entitlement provisioned)",
                                  rights_requirement="EXPLICIT REGISTRY AND ENTITLEMENT_REQUIRED; provider_collection DISABLED",
                                  storage_target="data/market-sessions/fyers (not provisioned)",
                                  side_effects=["subscribes to FYERS callbacks when configured; prototype only"],
                                  execution_mode="LONG_RUNNING",
                                  production_status="PROTOTYPE_BLOCKED_PENDING_RIGHTS",
                                  test_status="SELF_TEST_AVAILABLE", synthetic_or_test_double=False,
                                  risk_note="Prototype recorder; fixture registry-permitted test is a test double, not rights evidence."),
}


def discover(root: Path) -> tuple[list[dict], list[str], dict, dict]:
    state = json.loads((root / "CURRENT-STATE.json").read_text(encoding="utf-8"))
    heads = require_exact_checkout(root, state)
    records: list[dict] = []
    kinds: list[str] = []
    summary: dict = {"cargo": {}, "python_console": 0, "shell": {}, "research_query": {}}

    for fname, (cls, mode, effects) in WORKSPACE_SCRIPTS.items():
        synthetic = fname in {"e2e_paper_path.sh", "ndc_to_paper_dataset.sh", "test_package_review.py"}
        add(records, kinds,
            name=fname.removesuffix(".sh").removesuffix(".py") if fname != "e2e_paper_path.sh" else "e2e-paper-path-gate",
            repository=WS, source_path=f"scripts/{fname}",
            entry_point=("python3 scripts/" + fname if fname.endswith(".py") else "bash scripts/" + fname),
            runtime_dependencies=(["python 3.12 (stdlib)"] if fname.endswith(".py") else ["bash", "git", "jq", "cargo 1.99.1"]),
            data_origin=("abstract non-market NDC spec and fixed rights-refused fixture" if synthetic
                         else "local workspace contracts and git state"),
            rights_requirement=("REJECT_RIGHTS_EVIDENCE gate; rights UNKNOWN" if fname == "e2e_paper_path.sh"
                                else "NONE (no rights-controlled data)"),
            storage_target=("workspace temporary work directory / evidence JSON only" if synthetic else "none (read-only)"),
            side_effects=[effects], execution_mode=mode,
            production_status="VERIFICATION_GATE_NOT_AN_EXECUTION_PATH",
            test_status=("CI_CONFORMANCE_REQUIRED" if fname in ("check_contracts.py", "e2e_paper_path.sh")
                         else "SELF_TEST_AVAILABLE" if fname.endswith(".py") else "NONE"),
            owner=WS, classification=cls,
            order_placement="HARD_DISABLED" if fname == "e2e_paper_path.sh" else "NOT_APPLICABLE",
            rights_gate="REJECT_RIGHTS_EVIDENCE" if fname == "e2e_paper_path.sh" else "NOT_APPLICABLE",
            synthetic_or_test_double=synthetic,
            risk_note=("Test module uses synthetic fixtures; no rights, admission or market-data claim."
                       if fname == "test_package_review.py" else
                       "Rights-refused abstract fixture only; synthetic market-shaped replay retired under D11; no dataset admission or order routing."
                       if synthetic else ""),
            _target_kind=f"script:scripts/{fname}")

    for repo in ("fieldbook", "nirnay"):
        nested = {
            "fieldbook": (root / repo / "tools" / "sbe-gen" / "Cargo.toml",),
            "nirnay": (root / repo / "simulation" / "paper-runner" / "Cargo.toml",),
        }[repo]
        extras = tuple(path for path in nested if path.is_file())
        targets, cargo_summary = cargo_targets(root / repo, extras)
        summary["cargo"][repo] = cargo_summary
        seen_names: Counter = Counter()
        for target in targets:
            rec = rust_record(repo, target)
            overrides = FIELD_OVERRIDES if repo == "fieldbook" else NIR_OVERRIDES
            if target["target"] in overrides:
                rec.update(overrides[target["target"]])
            seen_names[rec["name"]] += 1
            if seen_names[rec["name"]] > 1:
                rec["name"] = f"{target['target']} ({target['source_path']})"
            add(records, kinds, **rec)

    add(records, kinds,
        name="SimulatedBroker", repository="nirnay",
        source_path="crates/broker-adapter/src/simulator.rs",
        entry_point="broker_adapter::simulator::SimulatedBroker (in-process test double)",
        runtime_dependencies=["rustc/cargo 1.99.1", "broker-adapter contract types"],
        data_origin="scripted deterministic acknowledgement/rejection/fill modes; no network, SDK or endpoint",
        rights_requirement="NONE (no broker credentials, no order routing)",
        storage_target="none (in-memory)",
        side_effects=["reproduces acknowledgement, rejection, timeout, partial fill and out-of-order events for contract tests"],
        execution_mode="IN_PROCESS_TEST_DOUBLE",
        production_status="TEST_DOUBLE_NOT_A_BROKER_CONNECTOR",
        test_status="TEST_ONLY", owner="nirnay:broker-adapter",
        classification="TEST_ONLY", synthetic_or_test_double=True,
        risk_note="Deterministic test double; scripted fills are not real executions, rights evidence or alpha results.",
        _target_kind="test-double:broker_adapter::simulator::SimulatedBroker")

    consoles = python_consoles(root / "nirnay")
    summary["python_console"] = len(consoles)
    for console in consoles:
        cli = console["entry_point"]
        ov = PYTHON_OVERRIDES.get(cli, {})
        add(records, kinds,
            name=cli, repository="nirnay", source_path=console["source_path"], entry_point=cli,
            runtime_dependencies=["python 3.12", "click/argparse-equivalent stdlib CLI", *ov.get("runtime_dependencies", [])],
            data_origin=ov.get("data_origin", "local operator inputs only"),
            rights_requirement=ov.get("rights_requirement", "NONE (no rights-controlled data)"),
            storage_target=ov.get("storage_target", "none"),
            side_effects=ov.get("side_effects", ["CLI writes local output only"]),
            execution_mode=ov.get("execution_mode", "ON_DEMAND_CLI"),
            production_status=ov.get("production_status", "NOT_PRODUCTION"),
            test_status=ov.get("test_status", "NONE"),
            owner="nirnay:" + console["source_path"].split("/pyproject.toml", 1)[0].split("/")[-1],
            classification=ov.get("classification", "RESEARCH_ONLY"),
            order_placement=ov.get("order_placement", "NOT_APPLICABLE"),
            rights_gate=ov.get("rights_gate", "NOT_APPLICABLE"),
            synthetic_or_test_double=ov.get("synthetic_or_test_double", False),
            risk_note=ov.get("risk_note", ""),
            _target_kind=f"python-console:{cli}")

    for repo in ("fieldbook", "nirnay"):
        files = script_files(root / repo)
        for rel in files["py"]:
            is_test = Path(rel).name.startswith("test_") or Path(rel).name.endswith("_test.py")
            is_script = rel.startswith("scripts/") or rel.startswith("ops/") or rel.startswith("analytics/")
            if not (is_test or is_script):
                continue
            cls = "TEST_ONLY" if is_test else "RESEARCH_ONLY" if rel.startswith("analytics/") else "VERIFICATION_ONLY"
            add(records, kinds,
                name=Path(rel).stem + (" (test)" if is_test else ""), repository=repo,
                source_path=rel, entry_point=f"python3 {rel}" + (" (pytest)" if is_test else ""),
                runtime_dependencies=["python 3.12", "stdlib", *(["pytest>=8.0"] if is_test else [])],
                data_origin="local repository files and synthetic unit fixtures; no provider contact",
                rights_requirement="NONE (no rights-controlled data)",
                storage_target="temporary directory / stdout only",
                side_effects=["reads repository files and writes assertions or local reports" if is_test
                              else "reads repository files; no provider or live execution side effects"],
                execution_mode="IN_PROCESS_TEST" if is_test else "ON_DEMAND_CLI",
                production_status="NOT_PRODUCTION_TEST_MODULE" if is_test else "CI_GATE_OR_LOCAL_TOOL",
                test_status="TEST_ONLY" if is_test else "SELF_TEST_AVAILABLE",
                owner=f"{repo}:scripts", classification=cls, synthetic_or_test_double=is_test,
                risk_note="Test module uses synthetic fixtures; no rights, admission or market-data claim." if is_test else "",
                _target_kind=f"python-script:{rel}")
        summary["shell"][repo] = len(files["sh"])
        for rel in files["sh"]:
            add(records, kinds,
                name=Path(rel).stem, repository=repo, source_path=rel, entry_point=f"bash {rel}",
                runtime_dependencies=["bash", "git", "jq", "cargo 1.99.1 (where applicable)"],
                data_origin="local repository files only; no provider contact",
                rights_requirement="NONE (no rights-controlled data)",
                storage_target="temporary directory / stdout only",
                side_effects=["runs local assurance, gate or packaging helper"],
                execution_mode="CI_JOB", production_status="CI_GATE_OR_LOCAL_TOOL",
                test_status="NONE", owner=f"{repo}:scripts", classification="VERIFICATION_ONLY",
                _target_kind=f"shell:{rel}")
        summary["research_query"][repo] = len(files["q"])
        for rel in files["q"]:
            add(records, kinds,
                name=Path(rel).stem, repository=repo, source_path=rel, entry_point=f"q {rel}",
                runtime_dependencies=["q/kdb+ (optional local analytics runtime)"],
                data_origin="local exported HDB/parquet artifacts; no provider contact",
                rights_requirement="NONE (no rights-controlled data)",
                storage_target="local HDB directory", side_effects=["queries local analytics artifacts"],
                execution_mode="ON_DEMAND_CLI", production_status="RESEARCH_QUERY_NOT_PRODUCTION",
                test_status="NONE", owner=f"{repo}:analytics", classification="RESEARCH_ONLY",
                _target_kind=f"research-query:{rel}")

    identities = [(r["repository"], r["source_path"], r["entry_point"]) for r in records]
    if len(identities) != len(set(identities)):
        dupes = [item for item, count in Counter(identities).items() if count > 1]
        raise RuntimeError(f"duplicate executable identities: {dupes[:5]}")
    order = {r["name"]: i for i, r in enumerate(records)}
    records_sorted = sorted(records, key=lambda r: (r["repository"], r["source_path"], r["entry_point"]))
    kinds_sorted = [k for _, k in sorted(zip(records, kinds), key=lambda pair: (
        pair[0]["repository"], pair[0]["source_path"], pair[0]["entry_point"]))]
    del order
    entries = [
        {"repository": r["repository"], "source_path": r["source_path"],
         "entry_point": r["entry_point"], "target_kind": kind}
        for r, kind in zip(records_sorted, kinds_sorted)
    ]
    discovery = {
        "basis": "EXACT_R0_SOURCE_TREES",
        "method": "cargo metadata --no-deps + pyproject console scripts + executable scripts + CI/release entry points",
        "source_heads": heads,
        "summary": summary,
        "entries": entries,
    }
    discovery["sha256"] = hashlib.sha256(json.dumps(entries, sort_keys=True, separators=(",", ":"),
                                                    ensure_ascii=False).encode("utf-8")).hexdigest()
    return records_sorted, kinds_sorted, discovery, heads


def canonical_bytes(obj: object) -> bytes:
    return (json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None, help="workspace root (default: parent of scripts/)")
    parser.add_argument("--out", default=None, help="inventory output path")
    parser.add_argument("--discover-only", action="store_true", help="emit the discovery manifest only")
    args = parser.parse_args()
    root = (Path(args.root).resolve() if args.root else Path(__file__).resolve().parent.parent)
    records, _kinds, discovery, heads = discover(root)
    if args.discover_only:
        sys.stdout.write(json.dumps(discovery, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n")
        return 0
    counts = Counter(r["classification"] for r in records)
    inventory = {
        "name": NAME,
        "schema_version": 1,
        "recorded_utc_date": DATE,
        "base_sha": BASE_SHA,
        "source_heads": heads,
        "snapshot_basis": SNAPSHOT_BASIS,
        "classification_values": list(CLASSES),
        "scope": SCOPE,
        "facts": dict(FACTS),
        "executables": [{k: v for k, v in r.items() if not k.startswith("_")} for r in records],
        "discovery": discovery,
        "totals": {
            "executables": len(records),
            "by_classification": {c: counts.get(c, 0) for c in CLASSES},
            "by_repository": dict(Counter(r["repository"] for r in records)),
            "with_risk_note": sum(1 for r in records if r["risk_note"]),
        },
        "gate_impact": dict(GATE_IMPACT),
        "note": NOTE,
    }
    payload = canonical_bytes(inventory)
    out = Path(args.out).resolve() if args.out else root / "contracts" / f"{NAME}.json"
    out.write_bytes(payload)
    sys.stdout.write(json.dumps({"path": str(out), "records": len(records),
                                 "by_classification": inventory["totals"]["by_classification"],
                                 "by_repository": inventory["totals"]["by_repository"],
                                 "discovery_sha256": discovery["sha256"]}, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
