"""Check real Cockpit views over a private SSH forward on an isolated CI runner."""
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

ORIGIN = "http://127.0.0.1:9090"
ELEMENT = "element-6066-11e4-a52e-4f735466cecf"


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true" or sys.stdin.isatty():
        sys.exit("Run only against the disposable guest in CI")
    password = sys.stdin.readline().strip()
    assert re.fullmatch("[0-9a-f]{48}", password)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    service = subprocess.Popen(["chromedriver", f"--port={port}"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    session = ""

    def api(path, payload=None, method=None):
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}" + session + "/" + path,
            None if payload is None else json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"}, method=method)
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                return json.load(response)["value"]
        except urllib.error.HTTPError as exc:
            raise RuntimeError(json.load(exc)["value"]["error"]) from None

    def script(js, *args):
        return api("execute/sync", {"script": js, "args": list(args)})

    def text():
        return script("return document.body?.innerText || ''").strip()

    def element(selector):
        return api("element", {"using": "css selector", "value": selector})[ELEMENT]

    def show(mark):
        return re.sub(r"\s+", " ", mark).replace(password, "[redacted]")[:460]

    def enable_admin():
        # cockpit-ostree explicitly requires a privileged DBus bridge.
        # Use the normal Cockpit switch as the ephemeral wheel user.
        start = time.monotonic()
        clicked = entered = confirmed = False
        while time.monotonic() - start < 35:
            state = script("""
                const b = document.querySelector('#super-user-indicator button');
                if (b?.classList.contains('ct-unlocked')) return 'ready';
                if (document.querySelector('#switch-to-admin-access-password')?.offsetHeight)
                    return 'prompt';
                if (b?.classList.contains('ct-locked')) return 'limited';
            """)
            if state == "ready":
                print("PASS Cockpit administrative access as core for OSTree", flush=True)
                return True
            if state == "limited" and not clicked:
                api("element/" + element("#super-user-indicator button.ct-locked") + "/click", {})
                clicked = True
            elif state == "prompt" and not entered:
                field = element("#switch-to-admin-access-password")
                api(f"element/{field}/value", {"text": password, "value": list(password)})
                entered = True
            if clicked and not confirmed and (state != "prompt" or entered):
                confirmed = script("""
                    const b = [...document.querySelectorAll('[role=dialog] button')]
                        .find(b => b.innerText.trim() === 'Authenticate' && !b.disabled && b.offsetHeight);
                    if (b) b.click();
                    return Boolean(b);
                """)
                if confirmed and not entered:
                    # Selecting an authentication method may open a prompt.
                    time.sleep(.6)
                    confirmed = False
            time.sleep(.4)
        print("FAIL browser admin", show(text()), flush=True)
        return False

    try:
        for _ in range(50):
            try:
                if api("status")["ready"]:
                    break
            except OSError:
                time.sleep(.2)
        args = ["--headless=new", "--window-size=1540,1080", "--disable-dev-shm-usage",
                "--disable-background-networking", "--no-first-run", "--lang=en-US"]
        created = api("session", {"capabilities": {"alwaysMatch": {
            "browserName": "chrome", "goog:chromeOptions": {"args": args}}}})
        session = "/session/" + created["sessionId"]
        print("Browser", created["capabilities"]["browserVersion"], flush=True)
        api("timeouts", {"implicit": 6000})
        api("url", {"url": ORIGIN + "/"})
        for _ in range(60):
            if script("return !!document.getElementById('login-button')?.offsetHeight"):
                break
            time.sleep(.25)
        for name, value in [("user", "core"), ("password", password)]:
            field = element(f"#login-{name}-input")
            api(f"element/{field}/value", {"text": value, "value": list(value)})
        api("element/" + element("#login-button") + "/click", {})
        for _ in range(45):
            if script("return document.querySelectorAll('iframe').length") > 0:
                break
            time.sleep(1)
        else:
            sys.exit("Login did not reach the console: " + show(text()))
        print("PASS authenticated Cockpit in Chrome as core via private SSH", flush=True)
        checks = {
            "system": r"Fedora CoreOS|Fedora Linux 45",
            "files": r"kvm4-file-proof\.txt",
            "podman": r"codex-box|kvm4-container-proof",
            "network": r"tailscale0|100[.]64[.]0[.]2",
            "selinux": r"Enforcing",
            "updates": r"45[.]20[0-9]{6}|fedora-coreos:stable|vps-lab@sha256:|ghcr[.]io/oso-gato/fedora-host-images/vps",
        }
        if os.environ.get("HOST_PROFILE") == "strix":
            checks["machines"] = r"strix-browser-proof"
        errors = []
        for slug, pattern in checks.items():
            if slug == "updates" and not enable_admin():
                errors.append("admin")
            api("url", {"url": ORIGIN + "/" + slug})
            # The main Cockpit shell can be ready before the plugin's
            # iframe renders anything. Give a blank frame one fresh load.
            start = time.monotonic()
            deadline = start + 65
            reloaded = False
            observed, frames = "", []
            while time.monotonic() < deadline:
                try:
                    api("frame", {"id": None})
                    frames = script("""
                        return [...document.querySelectorAll('iframe')].filter(el =>
                          el.offsetHeight > 0 && getComputedStyle(el).visibility !== 'hidden')
                          .map(el => [el.name, el]);
                    """)
                    for name, frame in frames:
                        if "/" + slug not in name:
                            continue
                        api("frame", {"id": frame})
                        observed = text()
                        api("frame", {"id": None})
                        if re.search(pattern, observed, re.I):
                            break
                    if re.search(pattern, observed, re.I):
                        break
                except RuntimeError as e:
                    if str(e) not in ("stale element reference", "no such frame",
                                      "no such execution context", "javascript error"):
                        raise
                if not observed and not reloaded and time.monotonic() - start > 30:
                    print("Blank browser frame, reloading once", slug, flush=True)
                    api("frame", {"id": None})
                    api("refresh", {})
                    reloaded = True
                time.sleep(1)
            api("frame", {"id": None})
            match = re.search(pattern, observed, re.I)
            if match:
                print("PASS browser", slug, "displayed", match[0], flush=True)
            else:
                print("FAIL browser", slug, [x[0] for x in frames], show(observed or text()), flush=True)
                errors.append(slug)
        if errors:
            sys.exit("Unverified Cockpit views: " + ", ".join(errors))
        print(f"PASS {len(checks)} live Cockpit views over the test tailnet", flush=True)
    finally:
        try:
            if session:
                api("", method="DELETE")
        except (RuntimeError, OSError):
            pass
        service.terminate()
        service.wait(timeout=10)


if __name__ == "__main__":
    main()
