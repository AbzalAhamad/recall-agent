"""Generate a realistic synthetic incident history for Recall.

8 recurring root-cause families x varied surface details. History (past) and
live (held-out "new alerts") are split so the demo can show learning:
the live alerts look different on the surface but share a root cause with history.
Deterministic (seeded) so the demo is reproducible.
"""
import json, random
from datetime import datetime, timedelta
from pathlib import Path

random.seed(1218)
OUT = Path(__file__).resolve().parent.parent / "data"

SERVICES = ["checkout-api", "payments-svc", "search-gateway", "auth-service",
            "inventory-worker", "notifications", "orders-api", "recommendation-engine"]
ENGINEERS = ["priya.nair", "marcus.chen", "sofia.alvarez", "dev.patel", "lena.fischer", "tomas.novak"]

# Each family: root cause, symptom templates, log templates, fixes that FAILED first, fix that WORKED, runbook
FAMILIES = {
 "redis_eviction": dict(
  title="Redis maxmemory eviction causing cache stampede",
  symptoms=["p99 latency on {svc} jumped from 120ms to {ms}ms", "{svc} DB CPU at 95% after cache hit-rate collapsed to {pct}%"],
  logs=["WARN redis: OOM command not allowed when used memory > 'maxmemory'",
        "ERROR {svc}: cache miss ratio {pct}% - falling through to primary DB",
        "INFO redis: evicted_keys=48211 policy=allkeys-lru"],
  failed=["Restarted {svc} pods (no effect, stampede resumed in 4 min)", "Scaled {svc} replicas 4->12 (DB load worsened)"],
  fix="Raised Redis maxmemory 4GB->8GB, switched policy to volatile-lru, added TTL jitter to hot keys",
  runbook="RB-014 Redis capacity & eviction", mttr=(11, 24), sev="SEV2"),
 "db_pool": dict(
  title="Postgres connection pool exhaustion",
  symptoms=["{svc} returning 503s, error rate {pct}%", "Requests to {svc} queueing, timeouts after 30s"],
  logs=["FATAL: remaining connection slots are reserved for non-replication superuser connections",
        "ERROR {svc}: HikariPool-1 - Connection is not available, request timed out after 30000ms",
        "WARN pgbouncer: no more connections allowed (max_client_conn)"],
  failed=["Increased {svc} pool size 20->50 (hit server max_connections)", "Restarted PgBouncer (recovered 2 min, then relapsed)"],
  fix="Killed idle-in-transaction sessions, set idle_in_transaction_session_timeout=30s, fixed leaked connection in retry path",
  runbook="RB-021 Postgres connections", mttr=(18, 41), sev="SEV1"),
 "bad_deploy_config": dict(
  title="Bad deploy: misconfigured environment variable",
  symptoms=["Error rate on {svc} spiked to {pct}% right after deploy {ver}", "{svc} crash-looping since release {ver}"],
  logs=["ERROR {svc}: KeyError: 'PAYMENT_PROVIDER_URL' not set",
        "Back-off restarting failed container {svc} in pod (CrashLoopBackOff)",
        "ERROR {svc}: config validation failed: feature_flags.timeout_ms must be int, got str"],
  failed=["Rolled back application image only (config map still broken)", "Restarted pods x3 (CrashLoopBackOff persisted)"],
  fix="Rolled back release {ver} INCLUDING the ConfigMap; added config schema validation to CI",
  runbook="RB-007 Deploy rollback", mttr=(6, 15), sev="SEV2"),
 "tls_cert_expiry": dict(
  title="Expired TLS certificate on internal service mesh",
  symptoms=["Intermittent 502s between {svc} and upstreams", "mTLS handshake failures from {svc}, starting at {hh}:00 UTC"],
  logs=["ERROR envoy: TLS error: CERTIFICATE_VERIFY_FAILED: certificate has expired",
        "WARN {svc}: x509: certificate has expired or is not yet valid",
        "ERROR istio-proxy: upstream connect error, TLS_error:|268435581"],
  failed=["Restarted envoy sidecars (still failing)", "Checked DNS and network policies (all healthy)"],
  fix="Force-renewed cert via cert-manager (kubectl cert-manager renew), restarted sidecars, added 14-day expiry alert",
  runbook="RB-033 Certificate rotation", mttr=(22, 55), sev="SEV1"),
 "disk_full_logs": dict(
  title="Node disk full from unrotated log files",
  symptoms=["{svc} pods evicted with DiskPressure", "Writes failing on {svc}: no space left on device"],
  logs=["ERROR {svc}: IOError: [Errno 28] No space left on device",
        "WARN kubelet: eviction manager: attempting to reclaim ephemeral-storage",
        "NodeHasDiskPressure: /var/log at 98% utilisation"],
  failed=["Deleted old pods (new pods scheduled onto same full node)"],
  fix="Truncated oversized /var/log files, cordoned node, enabled logrotate with 7d retention and size cap",
  runbook="RB-019 Node disk pressure", mttr=(9, 20), sev="SEV3"),
 "kafka_lag": dict(
  title="Kafka consumer lag from poison-pill message",
  symptoms=["{svc} consumer lag grew to {n}k messages", "Order events delayed {ms}s end-to-end"],
  logs=["ERROR {svc}: SerializationException: Error deserializing Avro message id=412",
        "WARN consumer-group orders-processor: rebalancing, member timed out",
        "INFO kafka: consumer lag partition=3 lag=184201"],
  failed=["Added consumer instances (rebalance storm made lag worse)", "Restarted consumers (re-read same bad offset)"],
  fix="Skipped poison offset on partition 3, routed to dead-letter topic, added schema-compat check to producer CI",
  runbook="RB-026 Kafka consumer lag", mttr=(14, 37), sev="SEV2"),
 "memory_leak": dict(
  title="Memory leak causing OOMKilled pods",
  symptoms=["{svc} pods OOMKilled every ~{n} hours", "Gradual memory growth on {svc}, GC pauses up to {ms}ms"],
  logs=["Last State: Terminated Reason: OOMKilled Exit Code: 137",
        "WARN {svc}: GC overhead limit exceeded",
        "ERROR {svc}: java.lang.OutOfMemoryError: Java heap space"],
  failed=["Doubled memory limit (OOM delayed, not fixed)", "Tuned JVM GC flags (no real change)"],
  fix="Heap dump showed unbounded in-memory session cache; added LRU bound (max 50k) and TTL, redeployed",
  runbook="RB-031 Memory leak triage", mttr=(30, 75), sev="SEV3"),
 "dns_coredns": dict(
  title="CoreDNS throttling / ndots amplification",
  symptoms=["Sporadic 'name resolution failed' errors in {svc}", "{svc} latency spikes of {ms}ms on external calls"],
  logs=["ERROR {svc}: UnknownHostException: payments.partner.com: Temporary failure in name resolution",
        "WARN coredns: [ERROR] plugin/errors: 2 read udp i/o timeout",
        "INFO coredns: dropped queries: 12403/min"],
  failed=["Restarted {svc} (errors continued)", "Checked partner API status page (partner was healthy)"],
  fix="Scaled CoreDNS 2->6 replicas, enabled NodeLocal DNSCache, set ndots:2 in pod dnsConfig",
  runbook="RB-040 DNS troubleshooting", mttr=(16, 44), sev="SEV2"),
}

def build(fam_key, fam, when, idx, hist_flag):
    svc = random.choice(SERVICES)
    ctx = dict(svc=svc, ms=random.choice([850, 1200, 2400, 4100]), pct=random.choice([34, 52, 61, 78, 91]),
               ver=f"v{random.randint(2,9)}.{random.randint(0,30)}.{random.randint(0,9)}",
               hh=f"{random.randint(0,23):02d}", n=random.choice([6, 12, 48, 180, 420]))
    f = lambda s: s.format(**ctx)
    mttr = random.randint(*fam["mttr"])
    failed = [f(x) for x in random.sample(fam["failed"], k=min(len(fam["failed"]), random.randint(1, 2)))]
    return {
        "incident_id": f"INC-{2000+idx}",
        "family": fam_key,                     # ground truth label, used ONLY for evaluation
        "title": fam["title"],
        "severity": fam["sev"],
        "service": svc,
        "opened_at": when.isoformat() + "Z",
        "resolved_at": (when + timedelta(minutes=mttr)).isoformat() + "Z",
        "time_to_resolve_min": mttr,
        "responder": random.choice(ENGINEERS),
        "symptom": f(random.choice(fam["symptoms"])),
        "log_excerpt": [f(l) for l in random.sample(fam["logs"], k=2)],
        "failed_attempts": failed,
        "root_cause": fam["title"],
        "resolution": f(fam["fix"]),
        "runbook": fam["runbook"],
        "postmortem_note": f"Contributing factor: no alerting on leading indicator. Follow-up ticket OPS-{random.randint(100,999)} filed.",
    }

start = datetime(2026, 1, 6, 9, 30)
history, idx = [], 0
keys = list(FAMILIES)
# 40 past incidents, families recur 3-7 times so patterns are learnable
sched = [k for k in keys for _ in range(5)]
random.shuffle(sched)
for k in sched:
    start += timedelta(days=random.randint(2, 6), hours=random.randint(0, 9))
    history.append(build(k, FAMILIES[k], start, idx, True)); idx += 1

# 10 held-out "live" alerts for the learning-curve demo: same root causes, new services/symptoms
live = []
live_sched = keys + random.sample(keys, 2)
random.shuffle(live_sched)
t = datetime(2026, 12, 1, 14, 0)
for k in live_sched:
    t += timedelta(days=1, hours=random.randint(0, 6))
    inc = build(k, FAMILIES[k], t, idx, False); idx += 1
    inc["incident_id"] = inc["incident_id"].replace("INC", "LIVE")
    live.append(inc)

(OUT / "incidents_history.json").write_text(json.dumps(history, indent=2))
(OUT / "incidents_live.json").write_text(json.dumps(live, indent=2))
(OUT / "runbooks.json").write_text(json.dumps(
    {f["runbook"]: f["title"] for f in FAMILIES.values()}, indent=2))
print(f"history={len(history)} live={len(live)} families={len(FAMILIES)}")
