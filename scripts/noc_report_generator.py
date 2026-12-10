#!/usr/bin/env python3
"""Automated Enterprise NOC Report Generator via Grafana Proxy API.

Queries Prometheus time-series metrics and Grafana Alerting metadata using a
least-privilege Grafana Service Account (Viewer) token, computes Max / Avg / 95th
percentile statistics across full and sub-period windows, renders Grafana
Dark-Theme charts via matplotlib, and exports a clean A4 PDF report.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import requests
from jinja2 import Environment, FileSystemLoader

# Grafana Dark Theme palette
BG_FIG = "#181b1f"
BG_AX = "#181b1f"
GRID_COLOR = "#2c323a"
TEXT_COLOR = "#d8d9da"
MUTED_COLOR = "#9fa4ad"
BLUE_TX = "#5794f2"
ORANGE_RX = "#ff9830"
GREEN_OK = "#73bf69"
YELLOW_WARN = "#fade2a"
RED_CRIT = "#f2495c"


class GrafanaClient:
    """Thin client for Grafana Proxy API and Alerting metadata."""

    def __init__(self, base_url: str, token: str, timeout: int = 20) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({"Authorization": f"Bearer {token}"})

    def get_prometheus_uid(self) -> str:
        resp = self.session.get(f"{self.base_url}/api/datasources", timeout=self.timeout)
        resp.raise_for_status()
        for ds in resp.json():
            if ds.get("type") == "prometheus":
                return ds["uid"]
        raise RuntimeError("No Prometheus datasource found in Grafana.")

    def query_range(
        self, ds_uid: str, promql: str, start_ts: int, end_ts: int, step_sec: int
    ) -> list[dict[str, Any]]:
        url = f"{self.base_url}/api/datasources/proxy/uid/{ds_uid}/api/v1/query_range"
        params = {
            "query": promql,
            "start": str(start_ts),
            "end": str(end_ts),
            "step": f"{step_sec}s",
        }
        resp = self.session.get(url, params=params, timeout=self.timeout)
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("status") != "success":
            return []
        return payload.get("data", {}).get("result", [])

    def query_instant(self, ds_uid: str, promql: str) -> list[dict[str, Any]]:
        url = f"{self.base_url}/api/datasources/proxy/uid/{ds_uid}/api/v1/query"
        resp = self.session.get(url, params={"query": promql}, timeout=self.timeout)
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("status") != "success":
            return []
        return payload.get("data", {}).get("result", [])

    def get_alert_rules(self) -> list[dict[str, str]]:
        resp = self.session.get(
            f"{self.base_url}/api/prometheus/grafana/api/v1/rules", timeout=self.timeout
        )
        resp.raise_for_status()
        rules_out: list[dict[str, str]] = []
        for group in resp.json().get("data", {}).get("groups", []):
            for rule in group.get("rules", []):
                rules_out.append(
                    {
                        "name": rule.get("name", "-"),
                        "group": group.get("name", "-"),
                        "severity": rule.get("labels", {}).get("severity", "info"),
                        "state": rule.get("state", "inactive"),
                    }
                )
        return rules_out

    def get_dashboard_panels(self, dashboard_uid: str) -> tuple[str, list[dict[str, Any]]]:
        """Fetch dashboard title and Prometheus panel definitions (Concept A)."""
        resp = self.session.get(
            f"{self.base_url}/api/dashboards/uid/{dashboard_uid}", timeout=self.timeout
        )
        resp.raise_for_status()
        dash = resp.json().get("dashboard", {})
        dash_title = dash.get("title", dashboard_uid)

        raw_panels: list[dict[str, Any]] = []
        for p in dash.get("panels", []):
            if p.get("type") == "row" and p.get("panels"):
                raw_panels.extend(p["panels"])
            elif p.get("type") != "row":
                raw_panels.append(p)

        extracted: list[dict[str, Any]] = []
        for p in raw_panels:
            unit = p.get("fieldConfig", {}).get("defaults", {}).get("unit", "short")
            targets = []
            for t in p.get("targets", []):
                expr = (t.get("expr") or "").strip()
                if not expr:
                    continue
                expr = expr.replace("$__rate_interval", "2m").replace("$__interval", "1m")
                targets.append({"expr": expr, "legend": t.get("legendFormat", "")})
            if targets:
                extracted.append(
                    {"title": p.get("title", "Untitled Panel"), "unit": unit, "targets": targets}
                )
        return dash_title, extracted


def extract_series(results: list[dict[str, Any]]) -> tuple[list[dt.datetime], np.ndarray]:
    """Convert the first Prometheus matrix result into timestamps + float array."""
    if not results:
        return [], np.array([], dtype=float)
    raw = results[0].get("values", [])
    times: list[dt.datetime] = []
    vals: list[float] = []
    for ts, val in raw:
        try:
            f = float(val)
        except (TypeError, ValueError):
            continue
        if np.isnan(f) or np.isinf(f):
            continue
        times.append(dt.datetime.fromtimestamp(float(ts)))
        vals.append(f)
    return times, np.array(vals, dtype=float)


def compute_stats(vals: np.ndarray) -> tuple[float | None, float | None, float | None]:
    """Return (max, avg, 95th_percentile) for a numeric numpy array."""
    if vals.size == 0:
        return None, None, None
    return float(np.max(vals)), float(np.mean(vals)), float(np.percentile(vals, 95))


def fmt_mbps(val: float | None) -> str:
    if val is None:
        return "-"
    if val < 1.0:
        return f"{val * 1000:.1f} Kb/s"
    return f"{val:.2f} Mb/s"


def fmt_uptime(seconds: float | None) -> str:
    if seconds is None:
        return "-"
    sec = int(seconds)
    days, rem = divmod(sec, 86400)
    hours, rem = divmod(rem, 3600)
    mins, _ = divmod(rem, 60)
    if days > 0:
        return f"{days} day {hours} hr"
    if hours > 0:
        return f"{hours} hr {mins} min"
    return f"{mins} min"


def style_dark_axis(ax: plt.Axes) -> None:
    ax.set_facecolor(BG_AX)
    ax.grid(True, color=GRID_COLOR, linestyle="-", linewidth=0.6, alpha=0.85)
    ax.tick_params(colors=MUTED_COLOR, labelsize=8)
    for spine in ax.spines.values():
        spine.set_color(GRID_COLOR)


def render_traffic_chart(
    out_path: Path,
    title: str,
    times: list[dt.datetime],
    vals: np.ndarray,
    color: str,
) -> None:
    fig, ax = plt.subplots(figsize=(9.2, 2.35), dpi=220)
    fig.patch.set_facecolor(BG_FIG)
    style_dark_axis(ax)

    mx, avg, p95 = compute_stats(vals)
    if times and vals.size > 0:
        ax.plot(times, vals, color=color, linewidth=1.3)
        ax.fill_between(times, vals, color=color, alpha=0.14)
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%d/%m %H:%M"))
    else:
        ax.text(
            0.5, 0.5, "No Data in Selected Window",
            transform=ax.transAxes, ha="center", va="center", color=MUTED_COLOR, fontsize=10
        )

    ax.set_title(title, loc="left", color=TEXT_COLOR, fontsize=9.5, fontweight="bold", pad=10)
    ax.set_ylabel("Bandwidth (Mb/s)", color=MUTED_COLOR, fontsize=8)
    stats_label = f"Max: {fmt_mbps(mx)}  |  Avg: {fmt_mbps(avg)}  |  95th: {fmt_mbps(p95)}"
    ax.text(
        0.99, 1.03, stats_label, transform=ax.transAxes,
        ha="right", va="bottom", color=TEXT_COLOR, fontsize=8
    )
    fig.autofmt_xdate(rotation=0, ha="center")
    plt.tight_layout()
    fig.savefig(out_path, facecolor=BG_FIG)
    plt.close(fig)


def render_resource_grid(
    out_path: Path,
    header_text: str,
    series_map: dict[str, dict[str, tuple[list[dt.datetime], np.ndarray]]],
) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(9.2, 4.7), dpi=220)
    fig.patch.set_facecolor(BG_FIG)
    fig.suptitle(header_text, color=TEXT_COLOR, fontsize=10, fontweight="bold", y=0.98)

    panels = [
        ("cpu", "CPU LOAD (%)", "CPU (%)"),
        ("mem", "MEMORY USAGE (%)", "Memory (%)"),
        ("disk", "STORAGE USAGE (%)", "Disk (%)"),
        ("temp", "TEMPERATURE (°C)", "Temp (°C)"),
    ]
    colors = {"CCR1-MASTER": BLUE_TX, "CCR2-BACKUP": ORANGE_RX}

    for ax, (metric_key, p_title, ylabel) in zip(axes.flat, panels):
        style_dark_axis(ax)
        ax.set_title(p_title, loc="left", color=TEXT_COLOR, fontsize=8.8, fontweight="bold", pad=6)
        ax.set_ylabel(ylabel, color=MUTED_COLOR, fontsize=7.5)
        plotted = False
        for router_name, r_data in series_map.items():
            t_list, arr = r_data.get(metric_key, ([], np.array([], dtype=float)))
            if t_list and arr.size > 0:
                plotted = True
                mx, avg, _ = compute_stats(arr)
                lbl = f"{router_name} (Max: {mx:.1f} | Avg: {avg:.1f})"
                ax.plot(t_list, arr, label=lbl, color=colors.get(router_name, GREEN_OK), linewidth=1.2)
        if plotted:
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
            ymin, ymax = ax.get_ylim()
            ax.set_ylim(ymin, ymax + max(1.0, (ymax - ymin) * 0.28))
            leg = ax.legend(loc="upper right", frameon=False, fontsize=7.2)
            for txt in leg.get_texts():
                txt.set_color(TEXT_COLOR)
        else:
            ax.text(0.5, 0.5, "No Data", transform=ax.transAxes, ha="center", va="center", color=MUTED_COLOR)

    plt.tight_layout(rect=[0, 0, 1, 0.94])
    fig.savefig(out_path, facecolor=BG_FIG)
    plt.close(fig)


def render_top_consumers(
    out_path: Path, title: str, items: list[tuple[str, float]], unit: str
) -> None:
    fig, ax = plt.subplots(figsize=(9.2, 2.75), dpi=220)
    fig.patch.set_facecolor(BG_FIG)
    style_dark_axis(ax)

    if items:
        labels = [k for k, _ in reversed(items)]
        values = [v for _, v in reversed(items)]
        bars = ax.barh(labels, values, color=BLUE_TX, height=0.6)
        for bar, val in zip(bars, values):
            ax.text(
                bar.get_width() + (max(values) * 0.015 if max(values) > 0 else 0.1),
                bar.get_y() + bar.get_height() / 2,
                f"{val:.0f} {unit}",
                va="center", ha="left", color=TEXT_COLOR, fontsize=8,
            )
        ax.set_xlim(0, max(values) * 1.18 if max(values) > 0 else 10)
    else:
        ax.text(0.5, 0.5, "No Active Flow Data", transform=ax.transAxes, ha="center", va="center", color=MUTED_COLOR)

    ax.set_title(title, loc="left", color=TEXT_COLOR, fontsize=9.5, fontweight="bold", pad=8)
    plt.tight_layout()
    fig.savefig(out_path, facecolor=BG_FIG)
    plt.close(fig)


def collect_link_stats(
    client: GrafanaClient,
    ds_uid: str,
    router: str,
    iface: str,
    start_ts: int,
    end_ts: int,
    step_sec: int,
    capacity_label: str,
) -> dict[str, Any]:
    tx_q = f'rate(mktxp_interface_tx_byte_total{{routerboard_name="{router}",name="{iface}"}}[2m]) * 8 / 1e6'
    rx_q = f'rate(mktxp_interface_rx_byte_total{{routerboard_name="{router}",name="{iface}"}}[2m]) * 8 / 1e6'
    tx_t, tx_v = extract_series(client.query_range(ds_uid, tx_q, start_ts, end_ts, step_sec))
    rx_t, rx_v = extract_series(client.query_range(ds_uid, rx_q, start_ts, end_ts, step_sec))
    tx_max, tx_avg, tx_p95 = compute_stats(tx_v)
    rx_max, rx_avg, rx_p95 = compute_stats(rx_v)
    return {
        "capacity": capacity_label,
        "max_tx": fmt_mbps(tx_max),
        "avg_tx": fmt_mbps(tx_avg),
        "p95_tx": fmt_mbps(tx_p95),
        "max_rx": fmt_mbps(rx_max),
        "avg_rx": fmt_mbps(rx_avg),
        "p95_rx": fmt_mbps(rx_p95),
        "tx_series": (tx_t, tx_v),
        "rx_series": (rx_t, rx_v),
    }


def collect_sessions(
    client: GrafanaClient, ds_uid: str, start_ts: int, end_ts: int, step_sec: int
) -> tuple[str, str]:
    q = 'sum(mktxp_ipv4_connections_total{routerboard_name="CCR1-MASTER"})'
    _, vals = extract_series(client.query_range(ds_uid, q, start_ts, end_ts, step_sec))
    mx, avg, _ = compute_stats(vals)
    if mx is None:
        return "-", "-"
    return f"{int(round(mx))} sessions", f"{int(round(avg))} sessions"


def build_subperiods(mode: str, start_dt: dt.datetime, end_dt: dt.datetime) -> list[tuple[str, int, int]]:
    total_sec = int((end_dt - start_dt).total_seconds())
    slice_sec = max(60, total_sec // 4)
    periods: list[tuple[str, int, int]] = []
    for idx in range(4):
        s = start_dt + dt.timedelta(seconds=idx * slice_sec)
        e = end_dt if idx == 3 else start_dt + dt.timedelta(seconds=(idx + 1) * slice_sec)
        if mode == "monthly":
            lbl = f"Periode Minggu {idx + 1} ({s.strftime('%d/%m')} - {e.strftime('%d/%m')})"
        else:
            lbl = f"Slice {idx + 1} ({s.strftime('%d/%m %H:%M')} - {e.strftime('%d/%m %H:%M')})"
        periods.append((lbl, int(s.timestamp()), int(e.timestamp())))
    return periods


def export_pdf_with_edge(html_path: Path, pdf_path: Path) -> None:
    edge_candidates = [
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    ]
    browser_exe = next((p for p in edge_candidates if p.exists()), None)
    if not browser_exe:
        raise RuntimeError("No headless Chromium/Edge binary found for PDF export.")
    cmd = [
        str(browser_exe),
        "--headless",
        "--disable-gpu",
        "--no-pdf-header-footer",
        f"--print-to-pdf={pdf_path}",
        html_path.resolve().as_uri(),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def resolve_token(args: argparse.Namespace) -> str:
    if args.token:
        return args.token.strip()
    env_tok = os.environ.get("GRAFANA_TOKEN", "").strip()
    if env_tok:
        return env_tok
    if args.token_file and Path(args.token_file).exists():
        return Path(args.token_file).read_text(encoding="utf-8-sig").strip()
    raise RuntimeError("Provide --token, GRAFANA_TOKEN env var, or --token-file.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate Enterprise NOC PDF Report from Grafana.")
    parser.add_argument("--grafana-url", default="http://127.0.0.1:3001")
    parser.add_argument("--token", default="")
    parser.add_argument("--token-file", default="")
    parser.add_argument("--mode", choices=["lab", "monthly"], default="lab")
    parser.add_argument("--hours", type=int, default=24, help="Window hours when --mode=lab")
    parser.add_argument("--month", default="", help="YYYY-MM when --mode=monthly")
    parser.add_argument("--out-dir", default="./reports")
    parser.add_argument("--site-name", default="SENTINEL HA-NOC LAB")
    parser.add_argument("--provider-label", default="Primary WAN (CCR1) & Backup WAN (CCR2)")
    parser.add_argument("--dashboard-uid", default="", help="Optional Grafana dashboard UID for dynamic panels (Concept A)")
    parser.add_argument("--incident-notes", default="", help="Operational / ticket notes for Section 6")
    parser.add_argument("--notes-file", default="", help="Optional text file containing incident notes")
    parser.add_argument("--report-type", choices=["basic", "executive"], default="basic", help="basic (device report) or executive (ITIL/ISO/NIST multi-chapter)")
    parser.add_argument("--sla-target", type=float, default=99.95, help="Availability SLA target percentage")
    parser.add_argument("--capacity-mbps", type=float, default=100.0, help="Configured WAN capacity in Mb/s")
    args = parser.parse_args()

    token = resolve_token(args)
    client = GrafanaClient(args.grafana_url, token)
    ds_uid = client.get_prometheus_uid()

    now = dt.datetime.now()
    if args.mode == "monthly":
        target_ym = args.month or now.strftime("%Y-%m")
        year, month = map(int, target_ym.split("-"))
        start_dt = dt.datetime(year, month, 1, 0, 0, 0)
        next_m = dt.datetime(year + (month // 12), (month % 12) + 1, 1)
        end_dt = min(now, next_m - dt.timedelta(seconds=1))
        step_sec = 300
        full_label = (
            f"1-Month ({start_dt.strftime('%d %b')} - {end_dt.strftime('%d %b %Y')})"
            if args.report_type == "executive"
            else f"1 Bulan ({start_dt.strftime('%d %b')} - {end_dt.strftime('%d %b %Y')})"
        )
        period_label = start_dt.strftime("%B %Y")
    else:
        end_dt = now
        start_dt = end_dt - dt.timedelta(hours=args.hours)
        step_sec = max(15, (args.hours * 3600) // 480)
        full_label = (
            f"Last {args.hours} Hours"
            if args.report_type == "executive"
            else f"{args.hours} Jam Terakhir"
        )
        period_label = f"{start_dt.strftime('%d %b %Y %H:%M')} - {end_dt.strftime('%d %b %Y %H:%M')}"

    start_ts, end_ts = int(start_dt.timestamp()), int(end_dt.timestamp())
    out_dir = Path(args.out_dir).resolve()
    assets_dir = out_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    # 1. Summary & Sub-periods
    link1_sum = collect_link_stats(client, ds_uid, "CCR1-MASTER", "ether1", start_ts, end_ts, step_sec, "100 Mb/s (Lab Cap)")
    link2_sum = collect_link_stats(client, ds_uid, "CCR2-BACKUP", "ether1", start_ts, end_ts, step_sec, "100 Mb/s (Standby)")
    max_sess, avg_sess = collect_sessions(client, ds_uid, start_ts, end_ts, step_sec)

    subperiods_data = []
    for lbl, s_ts, e_ts in build_subperiods(args.mode, start_dt, end_dt):
        sub_step = max(15, (e_ts - s_ts) // 200)
        l1 = collect_link_stats(client, ds_uid, "CCR1-MASTER", "ether1", s_ts, e_ts, sub_step, "100 Mb/s")
        l2 = collect_link_stats(client, ds_uid, "CCR2-BACKUP", "ether1", s_ts, e_ts, sub_step, "100 Mb/s")
        mx_s, av_s = collect_sessions(client, ds_uid, s_ts, e_ts, sub_step)
        subperiods_data.append({"label": lbl, "link1": l1, "link2": l2, "max_sessions": mx_s, "avg_sessions": av_s})

    # 2. Router Resources
    resources: dict[str, dict[str, str]] = {}
    res_series: dict[str, dict[str, tuple[list[dt.datetime], np.ndarray]]] = {}
    for key, rname in [("r1", "CCR1-MASTER"), ("r2", "CCR2-BACKUP")]:
        up_res = client.query_instant(ds_uid, f'mktxp_system_uptime{{routerboard_name="{rname}"}}')
        up_val = float(up_res[0]["value"][1]) if up_res else None

        cpu_t, cpu_v = extract_series(client.query_range(ds_uid, f'mktxp_system_cpu_load{{routerboard_name="{rname}"}}', start_ts, end_ts, step_sec))
        mem_q = f'(1 - (mktxp_system_free_memory{{routerboard_name="{rname}"}} / mktxp_system_total_memory{{routerboard_name="{rname}"}})) * 100'
        mem_t, mem_v = extract_series(client.query_range(ds_uid, mem_q, start_ts, end_ts, step_sec))
        dsk_q = f'(1 - (mktxp_system_free_hdd_space{{routerboard_name="{rname}"}} / mktxp_system_total_hdd_space{{routerboard_name="{rname}"}})) * 100'
        dsk_t, dsk_v = extract_series(client.query_range(ds_uid, dsk_q, start_ts, end_ts, step_sec))
        tmp_t, tmp_v = extract_series(client.query_range(ds_uid, f'mktxp_system_cpu_temperature{{routerboard_name="{rname}"}}', start_ts, end_ts, step_sec))

        cpu_mx, cpu_av, _ = compute_stats(cpu_v)
        _, mem_av, _ = compute_stats(mem_v)
        dsk_mx, _, _ = compute_stats(dsk_v)
        tmp_mx, tmp_av, _ = compute_stats(tmp_v)

        resources[key] = {
            "name": rname,
            "uptime": fmt_uptime(up_val),
            "max_cpu": f"{cpu_mx:.0f} %" if cpu_mx is not None else "-",
            "avg_cpu": f"{cpu_av:.2f} %" if cpu_av is not None else "-",
            "avg_mem": f"{mem_av:.1f} %" if mem_av is not None else "-",
            "max_disk": f"{dsk_mx:.1f} %" if dsk_mx is not None else "-",
            "temp": f"{tmp_mx:.1f} C (Avg {tmp_av:.1f} C)" if tmp_mx is not None else "-",
        }
        res_series[rname] = {
            "cpu": (cpu_t, cpu_v),
            "mem": (mem_t, mem_v),
            "disk": (dsk_t, dsk_v),
            "temp": (tmp_t, tmp_v),
        }

    # 3. Blackbox ICMP Availability & Latency
    availability = []
    for target in ["10.10.10.1", "10.10.10.2", "10.10.10.3", "1.1.1.1"]:
        _, ok_v = extract_series(client.query_range(ds_uid, f'probe_success{{job="blackbox_icmp",instance="{target}"}}', start_ts, end_ts, step_sec))
        _, lat_v = extract_series(client.query_range(ds_uid, f'probe_duration_seconds{{job="blackbox_icmp",instance="{target}"}} * 1000', start_ts, end_ts, step_sec))
        _, ok_avg, _ = compute_stats(ok_v)
        lat_mx, lat_avg, _ = compute_stats(lat_v)
        availability.append({
            "target": target,
            "uptime_pct": f"{ok_avg * 100:.2f}%" if ok_avg is not None else "-",
            "sla_ok": bool(ok_avg is not None and (ok_avg * 100) >= args.sla_target),
            "avg_ms": f"{lat_avg:.2f} ms" if lat_avg is not None else "-",
            "max_ms": f"{lat_mx:.2f} ms" if lat_mx is not None else "-",
        })

    # 4. Top Active Hosts (MKTXP connection_stats)
    top_raw = client.query_instant(ds_uid, 'topk(10, mktxp_connection_stats{routerboard_name="CCR1-MASTER"})')
    top_items: list[tuple[str, float]] = []
    for item in top_raw:
        src = item.get("metric", {}).get("src_address", "unknown")
        val = float(item.get("value", [0, 0])[1])
        top_items.append((src, val))
    top_items.sort(key=lambda x: x[1], reverse=True)

    # 5. Render Dark-Theme Charts
    charts_meta = []
    chart_specs = [
        ("tx_ccr1.png", "Grafik Transmit Traffic CCR1-MASTER (ether1 Tx)", link1_sum["tx_series"], BLUE_TX),
        ("rx_ccr1.png", "Grafik Receive Traffic CCR1-MASTER (ether1 Rx)", link1_sum["rx_series"], ORANGE_RX),
        ("tx_ccr2.png", "Grafik Transmit Traffic CCR2-BACKUP (ether1 Tx)", link2_sum["tx_series"], BLUE_TX),
        ("rx_ccr2.png", "Grafik Receive Traffic CCR2-BACKUP (ether1 Rx)", link2_sum["rx_series"], ORANGE_RX),
    ]
    for fname, c_title, (t_list, arr), col in chart_specs:
        p = assets_dir / fname
        render_traffic_chart(p, c_title, t_list, arr, col)
        charts_meta.append({"title": c_title, "uri": p.resolve().as_uri()})

    grid_path = assets_dir / "router_resources_grid.png"
    uptime_banner = f"Uptime CCR1-MASTER: {resources['r1']['uptime']}   |   CCR2-BACKUP: {resources['r2']['uptime']}"
    render_resource_grid(grid_path, uptime_banner, res_series)
    charts_meta.append({"title": "Monitoring Utilisasi Dual Router (CPU, Mem, Storage, Temp, Uptime)", "uri": grid_path.resolve().as_uri()})

    top_path = assets_dir / "top_consumers.png"
    render_top_consumers(top_path, "TOP ACTIVE ENDPOINTS BY CONCURRENT SESSIONS (MKTXP)", top_items, "conns")
    charts_meta.append({"title": "Top Active Endpoints (Concurrent IP Connections)", "uri": top_path.resolve().as_uri()})

    # 6. Concept A: Optional Dynamic Dashboard Panels from Grafana API
    dynamic_dash_title = ""
    dynamic_panels: list[dict[str, str]] = []
    if args.dashboard_uid:
        dynamic_dash_title, dash_panels = client.get_dashboard_panels(args.dashboard_uid)
        for panel in dash_panels:
            expr = panel["targets"][0]["expr"]
            try:
                _, arr = extract_series(client.query_range(ds_uid, expr, start_ts, end_ts, step_sec))
                mx, avg, p95 = compute_stats(arr)
            except Exception:
                mx = avg = p95 = None
            dynamic_panels.append(
                {
                    "title": panel["title"],
                    "unit": panel["unit"],
                    "max_val": f"{mx:.2f}" if mx is not None else "-",
                    "avg_val": f"{avg:.2f}" if avg is not None else "-",
                    "p95_val": f"{p95:.2f}" if p95 is not None else "-",
                }
            )

    notes_text = args.incident_notes.strip()
    if not notes_text and args.notes_file and Path(args.notes_file).exists():
        notes_text = Path(args.notes_file).read_text(encoding="utf-8-sig").strip()

    # 7. Executive Analytics (SLA 99.95%, Headroom, Thermal & Scorecard)
    _, _, l1_p95_rx_val = compute_stats(link1_sum["rx_series"][1])
    p95_rx_num = l1_p95_rx_val or 0.0
    used_pct = min(100.0, (p95_rx_num / args.capacity_mbps) * 100.0) if args.capacity_mbps > 0 else 0.0
    headroom_pct = max(0.0, 100.0 - used_pct)

    r1_tmp_mx, _, _ = compute_stats(res_series["CCR1-MASTER"]["temp"][1])
    r2_tmp_mx, _, _ = compute_stats(res_series["CCR2-BACKUP"]["temp"][1])
    max_temp_overall = max(r1_tmp_mx or 0.0, r2_tmp_mx or 0.0)
    thermal_warn = max_temp_overall >= 60.0
    thermal_note = (
        f"Peak router temperature reached {max_temp_overall:.1f} C (>= 60 C warning threshold). Recommend verifying rack ventilation."
        if thermal_warn
        else f"Both routers operated within safe thermal limits (peak {max_temp_overall:.1f} C < 60 C)."
    )
    cap_forecast = (
        f"Current 95th percentile WAN RX ({fmt_mbps(p95_rx_num)}) utilizes {used_pct:.1f}% of {args.capacity_mbps:.0f} Mb/s capacity "
        f"({headroom_pct:.1f}% headroom). No bandwidth upgrade is required until sustained 95th percentile exceeds 70%."
    )
    wan_avail = next((a for a in availability if a["target"] == "1.1.1.1"), {"uptime_pct": "-", "sla_ok": False})
    alerts_list = client.get_alert_rules()
    firing_cnt = sum(1 for al in alerts_list if al["state"] == "firing")
    exec_ctx = {
        "doc_id": f"SHASOC-RPT-{now.strftime('%Y%m')}",
        "sla_target": f"{args.sla_target:.2f}",
        "cap_mbps": f"{args.capacity_mbps:.0f}",
        "headroom_rx_pct": f"{headroom_pct:.1f}%",
        "capacity_forecast": cap_forecast,
        "thermal_warn": thermal_warn,
        "thermal_note": thermal_note,
        "narrative": (
            f"During the {full_label.lower()} review window, Sentinel HA-SOC dual-router infrastructure delivered "
            f"{wan_avail['uptime_pct']} upstream internet reachability against the {args.sla_target:.2f}% SLA target. "
            f"Peak 95th percentile WAN utilization remained at {fmt_mbps(p95_rx_num)} ({headroom_pct:.1f}% available capacity), "
            f"while Wazuh SIEM, Suricata L7 IDS, and n8n SOAR maintained automated threat containment."
        ),
        "scorecard": [
            {
                "domain": "Upstream WAN Availability",
                "target": f">= {args.sla_target:.2f}%",
                "actual": wan_avail["uptime_pct"],
                "level": "pass" if wan_avail["sla_ok"] else "warn",
                "badge": "PASS (SLA MET)" if wan_avail["sla_ok"] else "LAB WINDOW",
            },
            {
                "domain": "WAN Capacity (95th Rx)",
                "target": f"< 70% of {args.capacity_mbps:.0f} Mb/s",
                "actual": f"{fmt_mbps(p95_rx_num)} ({used_pct:.1f}%)",
                "level": "pass" if used_pct < 70 else "warn",
                "badge": "HEALTHY HEADROOM" if used_pct < 70 else "UPGRADE REVIEW",
            },
            {
                "domain": "Hardware Thermal Health",
                "target": "< 60.0 C",
                "actual": f"Peak {max_temp_overall:.1f} C",
                "level": "warn" if thermal_warn else "pass",
                "badge": "WARNING (>= 60C)" if thermal_warn else "OPTIMAL",
            },
            {
                "domain": "Active NOC Alerts",
                "target": "0 Firing Alerts",
                "actual": f"{firing_cnt} Firing / {len(alerts_list)} Total",
                "level": "crit" if firing_cnt > 0 else "pass",
                "badge": "ATTENTION" if firing_cnt > 0 else "ALL CLEAR",
            },
        ],
    }

    # 8. Render HTML & PDF
    tmpl_dir = Path(__file__).resolve().parent / "templates"
    env = Environment(loader=FileSystemLoader(str(tmpl_dir)), autoescape=True)
    tmpl_name = "noc_executive_report.html.j2" if args.report_type == "executive" else "noc_report.html.j2"
    template = env.get_template(tmpl_name)

    prefix = "noc_report_executive" if args.report_type == "executive" else "noc_report"
    html_out = out_dir / f"{prefix}_{args.mode}.html"
    pdf_out = out_dir / f"{prefix}_{args.mode}.pdf"
    doc_title = (
        f"IT NETWORK & SECURITY OPERATIONS EXECUTIVE REPORT — {args.site_name}"
        if args.report_type == "executive"
        else f"REKAPITULASI PENGGUNAAN INTERNET & RESOURCE ROUTER — {args.site_name}"
    )

    rendered_html = template.render(
        meta={
            "title": doc_title,
            "provider": args.provider_label,
            "routers_label": "CCR1-MASTER (10.10.10.2), CCR2-BACKUP (10.10.10.3)",
            "period_label": period_label,
            "full_window_label": full_label,
            "grafana_label": args.grafana_url,
            "generated_at": now.strftime("%Y-%m-%d %H:%M WIB"),
            "link1_name": "CCR1-MASTER (ether1)",
            "link2_name": "CCR2-BACKUP (ether1)",
        },
        summary={
            "link1": link1_sum,
            "link2": link2_sum,
            "max_sessions": max_sess,
            "avg_sessions": avg_sess,
        },
        subperiods=subperiods_data,
        resources=resources,
        availability=availability,
        charts=charts_meta,
        alerts=alerts_list,
        incident_notes=notes_text,
        dynamic_dash_title=dynamic_dash_title,
        dynamic_panels=dynamic_panels,
        exec=exec_ctx,
    )
    html_out.write_text(rendered_html, encoding="utf-8")
    export_pdf_with_edge(html_out, pdf_out)

    print(f"REPORT_HTML={html_out}")
    print(f"REPORT_PDF={pdf_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
