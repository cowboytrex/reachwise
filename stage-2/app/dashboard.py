"""The ops dashboard page (stage-2 spec, DASHBOARD). Served by the service itself; it loads
nothing from any other host and calls the same JSON API with the token the user types."""

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Exposure dashboard</title>
<style>
  body { font-family: sans-serif; margin: 1.5em; }
  table { border-collapse: collapse; margin-top: 0.5em; }
  td, th { border: 1px solid #999; padding: 0.2em 0.5em; text-align: left; }
  .error { color: #a00; font-weight: bold; }
</style>
</head>
<body>
<h1>Exposure dashboard</h1>
<p>
  <label for="token">Ops token</label>
  <input type="text" id="token" data-testid="dashboard-token" autocomplete="off">
  <button type="button" id="open" data-testid="dashboard-open">Open</button>
  <button type="button" id="refresh" data-testid="dashboard-refresh" hidden>Refresh</button>
</p>
<p id="error" class="error" data-testid="dashboard-error" hidden></p>
<section id="summary">
  <h2>Summary</h2>
  <table>
    <tr><th>Day</th><td data-testid="summary-day" hidden></td></tr>
    <tr><th>Open exposures</th><td data-testid="summary-open-exposures" hidden></td></tr>
    <tr><th>Overdue</th><td data-testid="summary-overdue" hidden></td></tr>
    <tr><th>Exploited open</th><td data-testid="summary-exploited-open" hidden></td></tr>
    <tr><th>Risk</th><td data-testid="summary-risk" hidden></td></tr>
  </table>
</section>
<section id="fleet">
  <h2>Exposures</h2>
  <p>
    <label for="eco">Ecosystem</label>
    <select id="eco" data-testid="exposures-ecosystem" hidden>
      <option value="">All ecosystems</option>
      <option value="plain">plain</option>
      <option value="wren">wren</option>
      <option value="heron">heron</option>
      <option value="crane">crane</option>
    </select>
  </p>
  <table>
    <thead><tr><th>Deployment / advisory</th><th>Ecosystem and package</th><th>Version</th>
      <th>Fix by</th><th>State</th></tr></thead>
    <tbody id="rows" data-testid="exposures" hidden></tbody>
  </table>
</section>
<script>
(function () {
  var $ = function (id) { return document.getElementById(id); };
  var q = function (sel) { return document.querySelector(sel); };
  function show(el, on) { el.hidden = !on; }
  function fail(msg) {
    $("error").textContent = msg;
    show($("error"), true);
    ["refresh", "eco"].forEach(function (id) { show($(id), false); });
    show(q('[data-testid="exposures"]'), false);
    ["summary-day", "summary-open-exposures", "summary-overdue", "summary-exploited-open",
     "summary-risk"].forEach(function (t) { show(q('[data-testid="' + t + '"]'), false); });
  }
  function clearRows() {
    var body = $("rows");
    while (body.firstChild) { body.removeChild(body.firstChild); }
  }
  function cell(text) {
    var td = document.createElement("td");
    td.textContent = text;
    return td;
  }
  function row(e) {
    var tr = document.createElement("tr");
    var key = e.deployment_id + "/" + e.advisory_id;
    tr.setAttribute("data-testid", "exposure-" + key);
    var c0 = cell(key);
    var pkg = cell(e.ecosystem + " " + e.package);
    pkg.setAttribute("data-testid", "exposure-" + key + "-package");
    var ver = cell(e.version);
    ver.setAttribute("data-testid", "exposure-" + key + "-version");
    var due = cell(String(e.fix_by));
    due.setAttribute("data-testid", "exposure-" + key + "-due");
    var state = e.exploited ? "exploited" : (e.overdue ? "overdue" : "open");
    var st = cell(state);
    st.setAttribute("data-testid", "exposure-" + key + "-state");
    [c0, pkg, ver, due, st].forEach(function (c) { tr.appendChild(c); });
    return tr;
  }
  function load() {
    var tok = $("token").value;
    var headers = { "Authorization": "Bearer " + tok };
    var eco = $("eco").value;
    var url = "/exposures?limit=50" + (eco ? "&ecosystem=" + encodeURIComponent(eco) : "");
    Promise.all([fetch("/summary", { headers: headers }), fetch(url, { headers: headers })])
      .then(function (rs) {
        if (rs[0].status !== 200 || rs[1].status !== 200) {
          fail("This token is not the ops token.");
          return null;
        }
        return Promise.all([rs[0].json(), rs[1].json()]);
      })
      .then(function (body) {
        if (!body) { return; }
        var s = body[0];
        $("error").textContent = "";
        show($("error"), false);
        q('[data-testid="summary-day"]').textContent = String(s.day);
        q('[data-testid="summary-open-exposures"]').textContent = String(s.open_exposures);
        q('[data-testid="summary-overdue"]').textContent = String(s.overdue);
        q('[data-testid="summary-exploited-open"]').textContent = String(s.exploited_open);
        q('[data-testid="summary-risk"]').textContent = String(s.risk);
        ["summary-day", "summary-open-exposures", "summary-overdue", "summary-exploited-open",
         "summary-risk"].forEach(function (t) { show(q('[data-testid="' + t + '"]'), true); });
        clearRows();
        body[1].exposures.forEach(function (e) { $("rows").appendChild(row(e)); });
        show($("rows"), true);
        show($("refresh"), true);
        show($("eco"), true);
      })
      .catch(function () { fail("The dashboard could not reach the service."); });
  }
  $("open").addEventListener("click", load);
  $("refresh").addEventListener("click", load);
  $("eco").addEventListener("change", function () { if (!$("refresh").hidden) { load(); } });
})();
</script>
</body>
</html>
"""
