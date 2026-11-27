// Dashboard: calls the REST API per docs/API.md and renders charts (FR-09, FR-13).
//
// How it works:
//   - polls every 5 seconds: GET /devices, GET /devices/{id}/readings, GET /devices/{id}/anomalies
//   - keeps a 15-minute rolling buffer for the selected device
//   - anomaly points are drawn in red, tooltip shows the anomaly score
//   - FR-13: 60-second forecast via linear regression over the last 60 points (no backend needed)

"use strict";

const API_BASE = (window.API_BASE_URL || "").replace(/\/+$/, "");
const POLL_MS = 5000;
const WINDOW_MINUTES = 15;
const MAX_POINTS = 2000;
const FORECAST_STEPS = 12; // 12 x 5s = 60 seconds
const CHANNELS = [
  "Accelerometer1RMS", "Accelerometer2RMS", "Current", "Pressure",
  "Temperature", "Thermocouple", "Voltage", "RateRMS",
];

const state = {
  devices: [],
  selected: null,
  // ts (string) -> reading item from the API
  readings: new Map(),
  channel: "Current",
  forecast: false,
};

const els = {
  conn: document.getElementById("conn-status"),
  banner: document.getElementById("banner"),
  devices: document.getElementById("devices"),
  channel: document.getElementById("channel"),
  forecast: document.getElementById("forecast"),
  anomaliesBody: document.querySelector("#anomalies tbody"),
};

let chart = null;

// ---------------------------------------------------------------- API

async function api(path) {
  if (!API_BASE) {
    els.banner.classList.remove("hidden");
    throw new Error("API_BASE_URL chua cau hinh");
  }
  const res = await fetch(API_BASE + path);
  if (!res.ok) {
    throw new Error(`HTTP ${res.status} khi goi ${path}`);
  }
  return res.json();
}

function setConnected(ok) {
  els.conn.classList.toggle("on", ok);
  els.conn.classList.toggle("off", !ok);
  els.conn.title = ok ? "Đã kết nối API" : "Mất kết nối API - thử lại sau mỗi " + POLL_MS / 1000 + "s";
}

// ---------------------------------------------------------------- data

async function refreshDevices() {
  const data = await api("/devices");
  state.devices = data.items || [];
  renderDevices();

  if (!state.selected && state.devices.length) {
    selectDevice(state.devices[0].device_id);
  }
}

async function refreshReadings(deviceId) {
  const from = new Date(Date.now() - WINDOW_MINUTES * 60000).toISOString();
  let path = `/devices/${deviceId}/readings?from=${encodeURIComponent(from)}&limit=200`;
  let items = [];
  for (let page = 0; page < 3; page++) {
    const data = await api(path);
    items = items.concat(data.items || []);
    if (!data.next_token) break;
    path = `/devices/${deviceId}/readings?from=${encodeURIComponent(from)}&limit=200` +
      `&next_token=${encodeURIComponent(data.next_token)}`;
  }

  for (const item of items) {
    state.readings.set(item.ts, item);
  }
  // drop points outside the 15-minute window + cap the total count
  const cutoff = Date.now() - WINDOW_MINUTES * 60000;
  for (const ts of state.readings.keys()) {
    if (Date.parse(ts) < cutoff) state.readings.delete(ts);
  }
  if (state.readings.size > MAX_POINTS) {
    const sorted = [...state.readings.keys()].sort();
    for (const ts of sorted.slice(0, state.readings.size - MAX_POINTS)) {
      state.readings.delete(ts);
    }
  }
}

async function refreshAnomalies(deviceId) {
  const from = new Date(Date.now() - WINDOW_MINUTES * 60000).toISOString();
  const data = await api(`/devices/${deviceId}/anomalies?from=${encodeURIComponent(from)}&limit=200`);
  renderAnomalies(data.items || []);
}

// ---------------------------------------------------------------- forecast (FR-13)

function linearForecast(points, steps = FORECAST_STEPS, stepSec = POLL_MS / 1000) {
  const n = points.length;
  if (n < 5) return [];
  const xs = points.map((p) => p.x);
  const ys = points.map((p) => p.y);
  const mx = xs.reduce((a, b) => a + b, 0) / n;
  const my = ys.reduce((a, b) => a + b, 0) / n;
  let num = 0;
  let den = 0;
  for (let i = 0; i < n; i++) {
    num += (xs[i] - mx) * (ys[i] - my);
    den += (xs[i] - mx) ** 2;
  }
  if (den === 0) return [];
  const slope = num / den;
  const intercept = my - slope * mx;
  const last = xs[n - 1];
  const out = [];
  for (let k = 1; k <= steps; k++) {
    const t = last + k * stepSec;
    out.push({ x: t, y: intercept + slope * t });
  }
  return out;
}

// ---------------------------------------------------------------- render

function fmtTime(ts) {
  return new Date(ts).toLocaleTimeString("vi-VN", { hour12: false });
}

function sortedReadings() {
  return [...state.readings.values()].sort((a, b) => Date.parse(a.ts) - Date.parse(b.ts));
}

function renderDevices() {
  els.devices.innerHTML = "";
  if (!state.devices.length) {
    els.devices.innerHTML = '<span class="muted">Chưa có thiết bị nào gửi dữ liệu</span>';
    return;
  }
  for (const d of state.devices) {
    const btn = document.createElement("button");
    btn.className = "device-chip" + (d.device_id === state.selected ? " selected" : "");
    btn.innerHTML = `${d.device_id} <span class="badge ${d.status}">${d.status}</span>`;
    btn.title = d.last_seen ? `Cập nhật cuối: ${d.last_seen}` : "Chưa gửi dữ liệu";
    btn.onclick = () => selectDevice(d.device_id);
    els.devices.appendChild(btn);
  }
}

function renderChart() {
  const readings = sortedReadings();
  const labels = readings.map((r) => fmtTime(r.ts));
  const values = readings.map((r) => r.metrics[state.channel]);
  const anomalyFlags = readings.map((r) => r.label === "anomaly");

  // point colors: red for anomaly, blue for normal (FR-09)
  const pointColors = anomalyFlags.map((a) => (a ? "#ff5252" : "#4fc3f7"));
  const pointRadius = anomalyFlags.map((a) => (a ? 5 : 2));

  // FR-13: linear forecast over the last 60 points of the selected channel
  let forecastLabels = [];
  let forecastValues = [];
  if (state.forecast && readings.length >= 5) {
    const recent = readings.slice(-60).map((r) => ({
      x: Date.parse(r.ts) / 1000,
      y: r.metrics[state.channel],
    }));
    const preds = linearForecast(recent);
    if (preds.length) {
      forecastLabels = preds.map((p) => fmtTime(new Date(p.x * 1000)));
      forecastValues = Array(readings.length - 1)
        .fill(null)
        .concat([recent[recent.length - 1].y])
        .concat(preds.map((p) => p.y));
    }
  }

  const allLabels = labels.concat(forecastLabels);
  const allValues = values.concat(Array(forecastLabels.length).fill(null));
  const historyPointColors = pointColors.concat(Array(forecastLabels.length).fill("#9e9e9e"));

  if (!chart) {
    chart = new Chart(document.getElementById("chart"), {
      type: "line",
      data: {
        labels: allLabels,
        datasets: [
          {
            label: state.channel,
            data: allValues,
            borderColor: "#4fc3f7",
            backgroundColor: "rgba(79, 195, 247, 0.1)",
            pointBackgroundColor: historyPointColors,
            pointRadius: pointRadius.concat(Array(forecastLabels.length).fill(1)),
            borderWidth: 2,
            tension: 0.15,
            spanGaps: true,
          },
        ],
      },
      options: {
        responsive: true,
        animation: false,
        interaction: { mode: "nearest", intersect: false },
        plugins: {
          legend: { labels: { color: "#e0e0e0" } },
          tooltip: {
            callbacks: {
              afterLabel: (ctx) => {
                const r = readings[ctx.dataIndex];
                if (!r) return "";
                return r.label === "anomaly"
                  ? `BẤT THƯỜNG - điểm số ${r.score.toFixed(3)}`
                  : `điểm số ${r.score.toFixed(3)}`;
              },
            },
          },
        },
        scales: {
          x: { ticks: { color: "#9e9e9e", maxTicksLimit: 12 }, grid: { color: "rgba(255,255,255,0.05)" } },
          y: { ticks: { color: "#9e9e9e" }, grid: { color: "rgba(255,255,255,0.05)" } },
        },
      },
    });
  } else {
    chart.data.labels = allLabels;
    chart.data.datasets[0].label = state.channel;
    chart.data.datasets[0].data = allValues;
    chart.data.datasets[0].pointBackgroundColor = historyPointColors;
    chart.data.datasets[0].pointRadius = pointRadius.concat(Array(forecastLabels.length).fill(1));
    chart.update("none");
  }
}

function renderAnomalies(items) {
  const rows = items
    .slice()
    .sort((a, b) => Date.parse(b.ts) - Date.parse(a.ts))
    .slice(0, 10);

  if (!rows.length) {
    els.anomaliesBody.innerHTML =
      '<tr><td colspan="3" class="muted">Chưa có bất thường trong 15 phút qua</td></tr>';
    return;
  }
  els.anomaliesBody.innerHTML = rows
    .map(
      (a) => `<tr>
        <td>${fmtTime(a.ts)} · ${new Date(a.ts).toLocaleDateString("vi-VN")}</td>
        <td>${a.device_id || state.selected}</td>
        <td class="score">${Number(a.score).toFixed(3)}</td>
      </tr>`
    )
    .join("");
}

// ---------------------------------------------------------------- poll loop

function selectDevice(deviceId) {
  state.selected = deviceId;
  state.readings.clear();
  renderDevices();
  renderChart();
  pollOnce();
}

async function pollOnce() {
  try {
    await refreshDevices();
    if (state.selected) {
      await refreshReadings(state.selected);
      await refreshAnomalies(state.selected);
    }
    renderChart();
    setConnected(true);
  } catch (err) {
    console.error("Poll that bai:", err);
    setConnected(false);
  }
}

// ---------------------------------------------------------------- init

function init() {
  // channel list
  els.channel.innerHTML = CHANNELS.map(
    (c) => `<option value="${c}"${c === state.channel ? " selected" : ""}>${c}</option>`
  ).join("");
  els.channel.onchange = () => {
    state.channel = els.channel.value;
    renderChart();
  };
  els.forecast.onchange = () => {
    state.forecast = els.forecast.checked;
    renderChart();
  };

  if (!API_BASE) {
    els.banner.classList.remove("hidden");
  }

  pollOnce();
  setInterval(pollOnce, POLL_MS);
}

init();
