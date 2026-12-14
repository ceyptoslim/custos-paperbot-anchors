"""Get an independent timestamp for each anchor, from a public time stamp authority.

Why this exists: the anchor log is held by the same account as the store, so an
operator who rewrites the store can re-anchor it and produce a pair that agrees
with itself. Measured, not assumed: that rewrite passes all six propositions.
The only thing that catches it is evidence that predates the change.

A timestamp from a third-party authority is that evidence, and it needs no
relationship. The authority signs a token binding a digest to a time, using a
certificate chained to a root in every operating system's trust store. The
operator cannot backdate one, and cannot produce one for a digest they invented
after the fact.

Usage:
    python3 timestamp.py request anchors/paperbot/epoch-7.json
    python3 timestamp.py verify  anchors/paperbot/epoch-7.json
    python3 timestamp.py all                     # request for every epoch lacking one
"""

import glob
import os
import subprocess
import sys
import tempfile
import urllib.request

# Sectigo runs a public RFC 3161 service with a publicly trusted root. The second
# entry is a fallback; if both are down, anchoring still succeeds and only the
# timestamp is missing, which `all` will fill in on a later run.
TSAS = [
    "http://timestamp.sectigo.com",
    "https://rfc3161.ai.moda",
]
TIMEOUT = 30


def _run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, **kw)


def request(path):
    """Ask the first reachable TSA for a timestamp token over `path`."""
    out = path + ".tsr"
    if os.path.exists(out):
        print(f"  {os.path.basename(out)} already present")
        return True
    with tempfile.TemporaryDirectory() as tmp:
        req = os.path.join(tmp, "req.tsq")
        r = _run(["openssl", "ts", "-query", "-data", path, "-sha256", "-cert", "-out", req])
        if r.returncode != 0:
            print(f"  could not build a timestamp request for {path}: {r.stderr.decode()[:120]}")
            return False
        blob = open(req, "rb").read()
        for tsa in TSAS:
            try:
                http_req = urllib.request.Request(
                    tsa, data=blob, headers={"Content-Type": "application/timestamp-query"}
                )
                with urllib.request.urlopen(http_req, timeout=TIMEOUT) as resp:
                    token = resp.read()
                if resp.status == 200 and len(token) > 500:
                    open(out, "wb").write(token)
                    print(f"  timestamped {os.path.basename(path)} via {tsa} ({len(token)} bytes)")
                    return True
                print(f"  {tsa} returned {resp.status} ({len(token)} bytes)")
            except Exception as exc:
                print(f"  {tsa} failed: {exc}")
    return False


def verify(path):
    """Check the token binds this exact file, against the system trust store."""
    tok = path + ".tsr"
    if not os.path.exists(tok):
        print(f"  no timestamp for {os.path.basename(path)}")
        return False
    with tempfile.TemporaryDirectory() as tmp:
        der = os.path.join(tmp, "token.der")
        chain = os.path.join(tmp, "chain.pem")
        r = _run(["openssl", "ts", "-reply", "-in", tok, "-token_out", "-out", der])
        if r.returncode != 0:
            print(f"  unreadable token: {r.stderr.decode()[:120]}")
            return False
        _run(["openssl", "pkcs7", "-inform", "DER", "-in", der, "-print_certs", "-out", chain])
        bundle = next((p for p in ("/etc/ssl/certs/ca-certificates.crt",
                                   "/etc/pki/tls/certs/ca-bundle.crt",
                                   "/etc/ssl/cert.pem") if os.path.exists(p)), None)
        if not bundle:
            print("  no system CA bundle found")
            return False
        r = _run(["openssl", "ts", "-verify", "-data", path, "-in", tok,
                  "-CAfile", bundle, "-untrusted", chain])
        ok = r.returncode == 0
        stamp = _run(["openssl", "ts", "-reply", "-in", tok, "-text"]).stdout.decode()
        when = next((l.split("Time stamp:", 1)[1].strip()
                     for l in stamp.splitlines() if "Time stamp:" in l), "?")
        print(f"  {os.path.basename(tok)}: {'OK' if ok else 'FAILED'} at {when}")
        return ok


def all_epochs(root="anchors"):
    missing = 0
    for path in sorted(glob.glob(os.path.join(root, "**", "epoch-*.json"), recursive=True)):
        if not request(path):
            missing += 1
    return missing


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    cmd = sys.argv[1]
    if cmd == "all":
        sys.exit(1 if all_epochs() else 0)
    if cmd in ("request", "verify") and len(sys.argv) == 3:
        ok = request(sys.argv[2]) if cmd == "request" else verify(sys.argv[2])
        sys.exit(0 if ok else 1)
    print(__doc__)
    sys.exit(2)
