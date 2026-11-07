// Dashboard: goi REST API theo docs/API.md va ve bieu do (FR-09).
// TODO:
//   - API_BASE_URL lay tu .env / terraform output (bien toan cuc hoac config.js)
//   - GET /devices              -> danh sach thiet bi + trang thai
//   - GET /devices/{id}/readings?from&to -> Chart.js line chart 8 kenh
//   - diem label=anomaly: ve marker do + hien score
//   - GET /devices/{id}/anomalies -> bang bat thuong gan day
//   - tu lam moi theo chu ky (polling)

const API_BASE_URL = "http://localhost:8000"; // TODO: thay bang endpoint thuc

async function fetchDevices() {
  const res = await fetch(`${API_BASE_URL}/devices`);
  return res.json();
}

console.log("TODO: ket noi API va ve bieu do", fetchDevices);
