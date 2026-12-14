import json
import math
import os
import signal
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request


GATEWAY_URL = os.environ.get("GATEWAY_URL", "http://localhost:3000").rstrip("/")
POLL_MS = float(os.environ.get("POLL_MS", "1000"))
NAME = os.environ.get("WORKER_NAME", socket.gethostname())
METRICS_PORT = int(os.environ.get("METRICS_PORT", "9100"))
STEP_DELAY_MS = float(os.environ.get("STEP_DELAY_MS", "40"))
INTERACTIONS = os.environ.get("INTERACTIONS", "0").lower() in ("1", "true", "oui")
LANG = "python"
BUCKETS = [0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30]
metrics_state = {"steps": 0, "busy": 0, "sum": 0.0, "count": 0, "buckets": [0] * len(BUCKETS)}
stopping = threading.Event()


def sleep_ms(ms):
	stopping.wait(max(0, ms) / 1000)


def r5(value):
	# Match JavaScript Math.round, including its direction at negative half values.
	return math.floor(value * 1e5 + 0.5) / 1e5


def observe(seconds):
	metrics_state["sum"] += seconds
	metrics_state["count"] += 1
	for i, bucket in enumerate(BUCKETS):
		if seconds <= bucket:
			metrics_state["buckets"][i] += 1


def metrics_text():
	label = f'lang="{LANG}"'
	lines = [
		"# HELP nbody_worker_steps_total Pas calculés",
		"# TYPE nbody_worker_steps_total counter",
		f"nbody_worker_steps_total{{{label}}} {metrics_state['steps']}",
		"# HELP nbody_worker_busy 1 si le worker simule une galaxie, 0 s'il attend",
		"# TYPE nbody_worker_busy gauge",
		f"nbody_worker_busy{{{label}}} {metrics_state['busy']}",
		"# HELP nbody_worker_step_seconds Durée de calcul d'un pas",
		"# TYPE nbody_worker_step_seconds histogram",
	]
	lines.extend(
		f'nbody_worker_step_seconds_bucket{{{label},le="{bucket}"}} {metrics_state["buckets"][i]}'
		for i, bucket in enumerate(BUCKETS)
	)
	lines.extend([
		f'nbody_worker_step_seconds_bucket{{{label},le="+Inf"}} {metrics_state["count"]}',
		f'nbody_worker_step_seconds_sum{{{label}}} {metrics_state["sum"]}',
		f'nbody_worker_step_seconds_count{{{label}}} {metrics_state["count"]}',
	])
	return "\n".join(lines) + "\n"


def start_metrics_server():
	from http.server import BaseHTTPRequestHandler, HTTPServer

	class Handler(BaseHTTPRequestHandler):
		def do_GET(self):
			if self.path != "/metrics":
				self.send_error(404)
				return
			data = metrics_text().encode("utf-8")
			self.send_response(200)
			self.send_header("Content-Type", "text/plain; version=0.0.4")
			self.send_header("Content-Length", str(len(data)))
			self.end_headers()
			self.wfile.write(data)

		def log_message(self, fmt, *args):
			pass

	try:
		HTTPServer(("", METRICS_PORT), Handler).serve_forever()
	except OSError as exc:
		code = getattr(exc, "errno", "ERR")
		print(f"métriques : port {METRICS_PORT} indisponible ({code}) ; lancez ce worker avec METRICS_PORT=<autre port>", file=sys.stderr)


def step(galaxy, state, others):
	dt, eps = galaxy["dt"], galaxy["eps"]
	pos, vel, mass = state["pos"], state["vel"], state["mass"]
	n = len(mass)
	e2 = eps * eps
	new_pos = [0.0] * (n * 3)
	new_vel = [0.0] * (n * 3)
	for i in range(n):
		xi, yi, zi = pos[3 * i:3 * i + 3]
		ax = ay = az = 0.0
		for j in range(n):
			if j == i:
				continue
			dx, dy, dz = pos[3 * j] - xi, pos[3 * j + 1] - yi, pos[3 * j + 2] - zi
			d2 = dx * dx + dy * dy + dz * dz + e2
			factor = mass[j] / (d2 * math.sqrt(d2))
			ax += factor * dx
			ay += factor * dy
			az += factor * dz
		for other in others:
			dx = other["com"][0] - xi
			dy = other["com"][1] - yi
			dz = other["com"][2] - zi
			d2 = dx * dx + dy * dy + dz * dz + 1
			factor = other["mass"] / (d2 * math.sqrt(d2))
			ax += factor * dx
			ay += factor * dy
			az += factor * dz
		vx, vy, vz = vel[3 * i] + ax * dt, vel[3 * i + 1] + ay * dt, vel[3 * i + 2] + az * dt
		new_vel[3 * i:3 * i + 3] = [r5(vx), r5(vy), r5(vz)]
		new_pos[3 * i:3 * i + 3] = [r5(xi + vx * dt), r5(yi + vy * dt), r5(zi + vz * dt)]
	return {"step": state["step"] + 1, "t": r5(state["t"] + dt), "pos": new_pos, "vel": new_vel, "mass": mass}


def call(method, path, body=None):
	data = json.dumps(body).encode("utf-8") if body is not None else None
	headers = {"Content-Type": "application/json"} if body is not None else {}
	request = urllib.request.Request(GATEWAY_URL + path, data=data, headers=headers, method=method)
	try:
		with urllib.request.urlopen(request) as response:
			status = response.status
			raw = response.read() if status == 200 else b""
	except urllib.error.HTTPError as error:
		status = error.code
		raw = error.read() if status == 200 else b""
	return {"status": status, "body": json.loads(raw) if raw else None}


def put_state(galaxy_id, state, elapsed_ms, with_mass):
	body = {
		"worker": NAME, "lang": LANG, "ms": elapsed_ms,
		"step": state["step"], "t": state["t"], "pos": state["pos"], "vel": state["vel"],
	}
	if with_mass:
		body["mass"] = state["mass"]
	return call("PUT", f"/api/galaxies/{galaxy_id}/state", body)


def apply_interactions(galaxy, state):
	galaxy_id = urllib.parse.quote(str(galaxy["id"]), safe="")
	worker = urllib.parse.quote(NAME, safe="")
	result = call("GET", f"/api/galaxies/{galaxy_id}/interactions?worker={worker}")
	if result["status"] in (404, 409):
		return None
	if result["status"] != 200:
		raise RuntimeError(f"interactions → {result['status']}")
	added = 0
	for interaction in result["body"]:
		state["pos"].extend(interaction["pos"])
		state["vel"].extend(interaction["vel"])
		state["mass"].extend(interaction["mass"])
		added += len(interaction["mass"])
		print(f"galaxie {galaxy['id']} : interaction {interaction['type']} (+{len(interaction['mass'])} corps, {len(state['mass'])} en tout)")
	return added


def simulate(galaxy, state):
	print(f"galaxie {galaxy['id']} adoptée au pas {state['step']} / {galaxy['steps']} ({len(state['mass'])} corps)")
	mass_changed = False
	while not stopping.is_set() and state["step"] < galaxy["steps"]:
		added = apply_interactions(galaxy, state)
		if added is None:
			print(f"galaxie {galaxy['id']} perdue (en pause, supprimée ou reprise par un autre worker)")
			return
		if added > 0:
			mass_changed = True
		others = []
		if INTERACTIONS:
			field = call("GET", "/api/galaxies/field")
			others = [g for g in (field["body"] or []) if g["id"] != galaxy["id"]]
		started = time.perf_counter()
		state = step(galaxy, state, others)
		elapsed_ms = math.floor((time.perf_counter() - started) * 10000 + 0.5) / 10
		metrics_state["steps"] += 1
		observe(elapsed_ms / 1000)
		sleep_ms(STEP_DELAY_MS)
		result = put_state(galaxy["id"], state, elapsed_ms, mass_changed)
		if result["status"] in (404, 409):
			reason = "supprimée" if result["status"] == 404 else "en pause, ou reprise par un autre worker"
			print(f"galaxie {galaxy['id']} perdue ({reason})")
			return
		if result["status"] != 204:
			raise RuntimeError(f"state → {result['status']}")
		mass_changed = False
		if state["step"] % 100 == 0:
			print(f"galaxie {galaxy['id']} : pas {state['step']} ({elapsed_ms} ms)")
	if stopping.is_set():
		call("POST", f"/api/galaxies/{galaxy['id']}/release", {"worker": NAME})
		print(f"galaxie {galaxy['id']} rendue au pas {state['step']}")
	else:
		print(f"galaxie {galaxy['id']} terminée")


def handle_sigterm(_signum, _frame):
	print("arrêt demandé : fin du pas en cours")
	stopping.set()


def main():
	signal.signal(signal.SIGTERM, handle_sigterm)
	threading.Thread(target=start_metrics_server, daemon=True).start()
	print(f"worker {NAME} (python) prêt, gateway = {GATEWAY_URL}, métriques sur :{METRICS_PORT}{', interactions entre galaxies' if INTERACTIONS else ''}")
	while not stopping.is_set():
		try:
			claim = call("POST", "/api/galaxies/claim", {"worker": NAME, "lang": LANG})
			if claim["status"] == 204:
				sleep_ms(POLL_MS)
				continue
			if claim["status"] != 200:
				raise RuntimeError(f"claim → {claim['status']}")
			metrics_state["busy"] = 1
			simulate(claim["body"]["galaxy"], claim["body"]["state"])
		except Exception as error:
			print(f"gateway injoignable ({error}), nouvel essai dans {POLL_MS} ms", file=sys.stderr)
			sleep_ms(POLL_MS)
		finally:
			metrics_state["busy"] = 0


if __name__ == "__main__":
	main()
