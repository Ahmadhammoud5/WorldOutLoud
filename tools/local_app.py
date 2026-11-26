"""Existing installation preflight and single-worker loopback launcher. No downloads."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import threading
import time
import webbrowser

import httpx
import truststore

ROOT = Path(__file__).resolve().parents[1]
LAN_CERT, LAN_KEY, LAN_CA = ROOT/"data/tls/lan-cert.pem", ROOT/"data/tls/lan-key.pem", ROOT/"data/tls/lan-ca.pem"


def private_ipv4(value):
    import ipaddress
    from backend.integration.local import LAN_V4
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    return address.version == 4 and any(address in net for net in LAN_V4)  # RFC 1918 only


def detect_lan_ip():
    """The private IPv4 address of the interface Windows routes through (no packet is sent)."""
    candidates = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # TEST-NET-1: UDP connect only selects a route; nothing is sent
            candidates.append(probe.getsockname()[0])
        except OSError:
            pass
    try:
        candidates += [info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    for address in candidates:
        if private_ipv4(address):
            return address
    raise RuntimeError("No private Wi-Fi/Ethernet IPv4 address was found. Connect the laptop to the same Wi-Fi as the "
                       "phone, or pass -LanIp 192.168.x.x explicitly.")


def certificate_names(path):
    certificate = ssl._ssl._test_decode_cert(str(path))
    valid = (ssl.cert_time_to_seconds(certificate['notBefore']) <= time.time()
             < ssl.cert_time_to_seconds(certificate['notAfter']) - 86400)
    return valid, set(certificate.get('subjectAltName', ()))


def ensure_lan_certificate(ip, hostname=None):
    """Reuse or issue (with the already-installed mkcert CA) a leaf certificate for localhost and this LAN IP.

    Only the leaf certificate/key are written (ignored data/tls/). The CA's PUBLIC certificate is copied to
    data/tls/lan-ca.pem so a phone can download and trust it; the CA private key is never read or copied."""
    import shutil
    wanted = {('DNS', 'localhost'), ('IP Address', '127.0.0.1'), ('IP Address', ip)}
    if hostname: wanted.add(('DNS', hostname))
    ready = False
    if LAN_CERT.is_file() and LAN_KEY.is_file():
        valid, names = certificate_names(LAN_CERT)
        ready = valid and wanted <= names
    mkcert = shutil.which("mkcert")
    if not ready:
        if mkcert is None:
            raise RuntimeError("Phone access needs a certificate for this laptop's Wi-Fi address. Install mkcert "
                               "(winget install FiloSottile.mkcert), run 'mkcert -install' once, then start again.")
        LAN_CERT.parent.mkdir(parents=True, exist_ok=True)
        result = subprocess.run([mkcert, "-cert-file", str(LAN_CERT), "-key-file", str(LAN_KEY),
                                 "localhost", "127.0.0.1", "::1", ip, *([hostname] if hostname else [])],
                                capture_output=True, text=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode != 0 or not LAN_CERT.is_file():
            raise RuntimeError("mkcert could not issue the Wi-Fi certificate. Run 'mkcert -install' once, then start again.")
        print(f"Issued a local development certificate for localhost and {ip} (data/tls/lan-cert.pem).")
    if mkcert is not None:
        located = subprocess.run([mkcert, "-CAROOT"], capture_output=True, text=True, timeout=30,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        root = Path(located.stdout.strip())/"rootCA.pem"
        if located.returncode == 0 and root.is_file():
            text = root.read_text(encoding="ascii")
            if "PRIVATE KEY" not in text and text.count("-----BEGIN CERTIFICATE-----") == 1:
                LAN_CA.write_text(text, encoding="ascii")
    return LAN_CA if LAN_CA.is_file() else None


def preflight(port):
    from backend.mira.database import Database
    for package in ("uvicorn", "faster_whisper", "ollama", "cv2", "psycopg", "av"):
        if importlib.util.find_spec(package) is None:
            raise RuntimeError(f"Missing existing backend package: {package}.")
    from backend.speech.transcriber import whisper_selection
    folder, _ = whisper_selection()  # Base unless WOL_WHISPER_MODEL=small
    for name in ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt"):
        path = folder/name
        if not path.is_file() or not path.stat().st_size:
            raise RuntimeError(f"Whisper is incomplete in models/{folder.name}; restore or provision its model files.")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(ROOT/"data/tls/desktop-cert.pem", ROOT/"data/tls/desktop-key.pem")
    certificate=ssl._ssl._test_decode_cert(str(ROOT/"data/tls/desktop-cert.pem"))
    if (ssl.cert_time_to_seconds(certificate['notAfter'])<=time.time()
            or ssl.cert_time_to_seconds(certificate['notBefore'])>time.time()
            or ('DNS','localhost') not in certificate.get('subjectAltName',())):
        raise RuntimeError('The existing TLS certificate must be valid now and include DNS localhost. Renew it with your trusted mkcert installation.')
    # Database constructor reuses Mira's connection/config/schema, never resets data.
    db = Database()
    try:
        version = db.connection.execute("SHOW server_version").fetchone()["server_version"]
        db.connection.execute("SELECT 1").fetchone()
    finally:
        db.close()
    print(f"PostgreSQL reachable ({version}); existing data preserved.")
    with httpx.Client(trust_env=False, timeout=10) as client:
        tags = client.get("http://127.0.0.1:11434/api/tags").raise_for_status().json()
        if not any(row["name"] == "qwen3-vl:4b-instruct" for row in tags["models"]):
            raise RuntimeError("Installed Ollama lacks qwen3-vl:4b-instruct. Restore the provisioned model.")
    detection = (ROOT/"yolo26n.pt").is_file() and importlib.util.find_spec("ultralytics") is not None
    ocr_models = ROOT/"models/ocr"
    exports=('PP-OCRv5_mobile_det','en_PP-OCRv5_mobile_rec','latin_PP-OCRv5_mobile_rec','arabic_PP-OCRv5_mobile_rec')
    complete=all((ocr_models/(model+'_infer')/name).is_file() and
                 (ocr_models/(model+'_infer')/name).stat().st_size for model in exports
                 for name in ('inference.json','inference.pdiparams','inference.yml'))
    runtime=importlib.util.find_spec('paddleocr') is not None
    if os.environ.get('WOL_OCR_PYTHON'):
        try:
            probe=subprocess.run([os.environ['WOL_OCR_PYTHON'],'-c',
                "import importlib.util,sys;sys.exit(0 if all(importlib.util.find_spec(p) for p in ['paddle','paddleocr','numpy','cv2']) else 1)"],
                capture_output=True,timeout=10,creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            runtime=probe.returncode==0
        except (OSError,subprocess.TimeoutExpired):runtime=False
    ocr=complete and runtime
    os.environ["WOL_DETECTOR"] = "yolo26n" if detection else "none"
    os.environ["WOL_OCR_ENABLED"] = "1" if ocr else "0"
    print(f"Whisper ({folder.name}) files and installed Qwen tag found. Trusted HTTPS key pair parsed.")
    from backend.speech.transcriber import arabic_selection, REQUIRED_FILES
    arabic = arabic_selection()
    if arabic is None:
        print("Arabic speech: primary Whisper model (WOL_ARABIC_WHISPER=base).")
    else:
        ready = all((arabic[0]/name).is_file() and (arabic[0]/name).stat().st_size for name in REQUIRED_FILES)
        print(f"Arabic speech (explicit Arabic selection only): {arabic[1] if ready else 'MISSING ' + arabic[0].name + '; Arabic uses the primary model and reports it'}. Loaded on demand, one Whisper model in RAM.")
    print(f"Object detection: {'YOLO26n CPU' if detection else 'UNAVAILABLE (local YOLO26n weights/runtime missing)'}. OCR: {'enabled; language checked at session start' if ocr else 'UNAVAILABLE (local PaddleOCR models/runtime missing)' }.")
    # Face privacy is mandatory for live frames: the backend refuses to start without it.
    for path in (ROOT/"models/privacy/face_detection_yunet_2023mar.onnx", ROOT/"models/detection/yolo26n-pose.pt"):
        if not path.is_file() or not path.stat().st_size:
            raise RuntimeError(f"Face privacy model missing: {path.relative_to(ROOT)}. Run python -m tools.integration.provision_assistive_models.")
    optional = {"door association": ROOT/"models/detection/yoloe-26n-seg-pf.pt",
                "multilingual memory search": ROOT/"models/embeddings/multilingual-e5-small/model_qint8_avx512_vnni.onnx"}
    print("Face privacy: YuNet + YOLO26n-pose ready (faces masked before any image is kept or shown). "
          + " ".join(f"{name}: {'ready' if path.is_file() else 'not provisioned (feature reports unknown)'}." for name, path in optional.items()))
    print("Model files/configuration checks are not inference or accuracy verification.")
    from backend.integration.speech import available_voices
    print('Offline speech voices: '+(', '.join(available_voices().values()) or 'not provisioned; matching native Windows voices required.'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--lan", action="store_true",
                        help="Opt-in: also accept a paired phone on the same private Wi-Fi (binds all interfaces).")
    parser.add_argument("--lan-ip", help="Private IPv4 to announce/certify (default: detected).")
    parser.add_argument("--lan-hostname", help="Optional explicit .local hostname for native URLSession pairing.")
    args = parser.parse_args()
    if args.lan_hostname: args.lan_hostname = args.lan_hostname.lower()
    preflight(args.port)
    lan_ip = lan_ca = None
    cert, key_file = ROOT/"data/tls/desktop-cert.pem", ROOT/"data/tls/desktop-key.pem"
    if args.lan:
        lan_ip = args.lan_ip or detect_lan_ip()
        if not private_ipv4(lan_ip):
            raise RuntimeError("The LAN address must be a private IPv4 address (192.168.x.x, 10.x.x.x or 172.16-31.x.x).")
        if args.lan_hostname:
            from backend.integration.native import configure_origin
            from backend.integration.local import LocalAccess
            probe = LocalAccess(f"https://localhost:{args.port}", "validation-only", lan_origin=f"https://{lan_ip}:{args.port}")
            try: configure_origin(probe, f"https://{args.lan_hostname}:{args.port}")
            except ValueError: raise RuntimeError("Native LAN hostname must be a valid lowercase .local hostname.") from None
        lan_ca = ensure_lan_certificate(lan_ip, args.lan_hostname)
        cert, key_file = LAN_CERT, LAN_KEY
    if args.check:
        return
    from backend.integration.local import launch_code
    key = os.environ.get("WOL_API_KEY", "")
    if len(key) < 32:
        raise RuntimeError("Private local operator credential was not loaded by the PowerShell launcher.")
    origin = f"https://localhost:{args.port}"
    os.environ.update(WOL_INTEGRATION_ENABLED="1", WOL_LOCAL_ORIGIN=origin)
    os.environ.pop("WOL_LAN_ORIGIN", None)
    os.environ.pop("WOL_LAN_CA", None)
    os.environ.pop("WOL_NATIVE_ORIGIN", None)
    if lan_ip:
        os.environ["WOL_LAN_ORIGIN"] = f"https://{lan_ip}:{args.port}"
        if args.lan_hostname:
            os.environ["WOL_NATIVE_ORIGIN"] = f"https://{args.lan_hostname}:{args.port}"
        if lan_ca:
            os.environ["WOL_LAN_CA"] = str(lan_ca)
    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    # Do not kill an existing backend or start another worker on the same port.
    with socket.socket() as probe:
        running = probe.connect_ex(("127.0.0.1", args.port)) == 0
    if running:
        with httpx.Client(verify=context, trust_env=False, timeout=10) as client:
            response = client.post(origin+"/local/bootstrap", headers={"Origin": origin,
                "X-WOL-Local":"1", "X-WOL-Check":"1", "Authorization":"Bearer "+launch_code(key,origin)})
        if response.status_code != 200:
            raise RuntimeError("Port is already in use by a backend without this local authorization. Stop that backend with Ctrl+C in its terminal, then run this launcher. No process was terminated.")
        print(f"Existing local application: {origin}/dashboard/")
        if not args.no_browser:
            webbrowser.open(origin+"/dashboard/#local="+launch_code(key,origin))
        return
    def open_when_ready():
        with httpx.Client(verify=context, trust_env=False, timeout=2) as client:
            for _ in range(120):
                try:
                    if client.get(origin+"/health").status_code == 200:
                        if not args.no_browser:
                            webbrowser.open(origin+"/dashboard/#local="+launch_code(key,origin))
                        return
                except httpx.HTTPError:
                    pass
                time.sleep(1)
        print("Browser startup check timed out. Check certificate trust and backend startup above.",file=sys.stderr)
    threading.Thread(target=open_when_ready,daemon=True).start()
    print(f"WorldOutLoud: {origin}/dashboard/ — Ctrl+C stops this server.")
    if lan_ip:
        print(f"Phone access ON (same private Wi-Fi only): https://{lan_ip}:{args.port}/dashboard/\n"
              "The pairing code appears below once the backend is ready. Certificate for the phone to trust "
              f"(see docs/PHONE_ACCESS.md): https://{lan_ip}:{args.port}/local/ca.crt")
    if args.lan_hostname:
        print(f"Native iOS hostname: https://{args.lan_hostname}:{args.port}")
    import uvicorn
    # Loopback only, unless phone access was explicitly requested (-Lan). LAN mode binds every IPv4
    # interface; the Windows firewall rule (tools/lan-firewall.ps1) limits it to the Private profile/subnet,
    # and the app accepts only private-address clients on the exact LAN origin.
    uvicorn.run("backend.main:app", host="0.0.0.0" if lan_ip else "127.0.0.1", port=args.port, workers=1,
        proxy_headers=False, access_log=False, ssl_certfile=str(cert), ssl_keyfile=str(key_file))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Driver/vendor exceptions may include private DSNs/paths; don't echo them.
        if isinstance(error, RuntimeError):
            print(str(error), file=sys.stderr)
        else:
            print(f"Preflight/startup failed ({type(error).__name__}). Check private .env connection, installed packages, Ollama and localhost PEM files. No credentials printed.",file=sys.stderr)
        raise SystemExit(1)
