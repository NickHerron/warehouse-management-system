import { FormEvent, useEffect, useRef, useState } from "react";
import { Html5Qrcode } from "html5-qrcode";
import { api } from "./api";
import type { ScanLookup } from "./types";

type Props = {
  onResult: (result: ScanLookup) => void;
};

export default function ScanBar({ onResult }: Props) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [cameraOn, setCameraOn] = useState(false);
  const [cameraNote, setCameraNote] = useState("Camera scan is optional. Keyboard wedge and typed SKU always work.");
  const scannerRef = useRef<Html5Qrcode | null>(null);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  async function submit(raw: string) {
    const value = raw.trim();
    if (!value) return;
    setError("");
    try {
      const result = await api.lookup(value);
      onResult(result);
      setCode("");
      inputRef.current?.focus();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Lookup failed");
    }
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    await submit(code);
  }

  async function startCamera() {
    setError("");
    try {
      setCameraOn(true);
      await new Promise((resolve) => window.setTimeout(resolve, 50));
      const scanner = new Html5Qrcode("dockline-camera");
      scannerRef.current = scanner;
      await scanner.start(
        { facingMode: "environment" },
        { fps: 8, qrbox: 220 },
        async (decoded) => {
          await scanner.stop();
          setCameraOn(false);
          await submit(decoded);
        },
        () => undefined,
      );
      setCameraOn(true);
      setCameraNote("Point the camera at a QR or barcode. If the camera is blocked, type the code.");
    } catch {
      setCameraOn(false);
      setCameraNote("This browser did not allow camera scanning. Type the SKU, barcode, or location code.");
    }
  }

  async function stopCamera() {
    if (scannerRef.current) {
      await scannerRef.current.stop().catch(() => undefined);
      scannerRef.current = null;
    }
    setCameraOn(false);
  }

  async function onFile(file: File | undefined) {
    if (!file) return;
    setError("");
    try {
      onResult(await api.decode(file));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Image scan failed");
    }
  }

  return (
    <div>
      <form className="scanbar" onSubmit={onSubmit}>
        <input
          ref={inputRef}
          value={code}
          onChange={(event) => setCode(event.target.value)}
          placeholder="Scan or type SKU, barcode, or location — wedge scanners type here and send Enter"
          aria-label="Scan or type SKU, barcode, or location"
        />
        <button className="btn" type="submit">Look up</button>
        <button className="btn secondary" type="button" onClick={cameraOn ? stopCamera : startCamera}>
          {cameraOn ? "Stop camera" : "Camera"}
        </button>
        <label className="btn secondary">
          Image
          <input type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={(event) => onFile(event.target.files?.[0])} />
        </label>
      </form>
      <div className="content" style={{ paddingTop: 8, paddingBottom: 0 }}>
        <div className="muted">{cameraNote}</div>
        {error ? <div className="error">{error}</div> : null}
        <div id="dockline-camera" className="camera" hidden={!cameraOn} />
      </div>
    </div>
  );
}
