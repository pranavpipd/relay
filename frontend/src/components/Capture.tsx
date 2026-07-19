import { useEffect, useRef, useState } from "react";
import { ocrPhotoToTranscript } from "../api/client";

interface Props {
  onTranscript: (transcript: string) => void;
  onBack: () => void;
  error: string | null;
}

// Modes:
//   idle       — empty drop-zone, file picker, "Use camera" button
//   live       — getUserMedia video preview with Capture button
//   uploading  — image grabbed, sending bytes to backend
//   reading    — backend has the bytes, running OCR
type Mode = "idle" | "live" | "uploading" | "reading";

export default function Capture({ onTranscript, onBack, error }: Props) {
  const fileRef = useRef<HTMLInputElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [mode, setMode] = useState<Mode>("idle");
  const [preview, setPreview] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  // Camera-picker state. Empty until we have one successful getUserMedia
  // call — labels are masked until then.
  const [cameras, setCameras] = useState<MediaDeviceInfo[]>([]);
  const [activeCameraId, setActiveCameraId] = useState<string | null>(null);

  // Stop any open MediaStream when leaving the screen.
  useEffect(() => {
    return () => {
      streamRef.current?.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    };
  }, []);

  const stopStream = () => {
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    if (videoRef.current) videoRef.current.srcObject = null;
  };

  const openCamera = async (deviceId?: string) => {
    setErrMsg(null);
    setMode("live");
    try {
      stopStream();
      // Prefer the iPhone (Continuity Camera) or any back-facing camera. If
      // deviceId is explicitly passed, honor it; otherwise hint at the rear
      // lens via facingMode.
      const constraints: MediaStreamConstraints = {
        audio: false,
        video: deviceId
          ? { deviceId: { exact: deviceId } }
          : {
              facingMode: { ideal: "environment" },
              width: { ideal: 1920 },
              height: { ideal: 1440 },
            },
      };
      const stream = await navigator.mediaDevices.getUserMedia(constraints);
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play().catch(() => undefined);
      }
      // Capture the *actual* device id of the selected track so the picker
      // dropdown can mark it as active (and we can switch later).
      const settings = stream.getVideoTracks()[0]?.getSettings();
      setActiveCameraId(settings?.deviceId ?? null);
      // Once permission has been granted, enumerateDevices gives us real
      // labels — only then is it useful to render a camera picker.
      try {
        const devices = await navigator.mediaDevices.enumerateDevices();
        setCameras(devices.filter((d) => d.kind === "videoinput"));
      } catch {
        /* swallow */
      }
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e);
      // Common reasons: user denied permission, no camera available, browser
      // doesn't support getUserMedia (very rare on a modern Mac).
      setErrMsg(
        `Couldn't open the camera (${msg}). Use "Choose a file" below or check System Settings → Privacy → Camera.`,
      );
      setMode("idle");
    }
  };

  const switchCamera = async (deviceId: string) => {
    if (deviceId === activeCameraId) return;
    await openCamera(deviceId);
  };

  const captureFrame = async () => {
    const video = videoRef.current;
    if (!video || !video.videoWidth) return;
    // Snap a single frame to a hidden canvas, then ship it.
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      setErrMsg("Couldn't grab the frame (no canvas context).");
      return;
    }
    ctx.drawImage(video, 0, 0);
    const blob: Blob | null = await new Promise((resolve) =>
      canvas.toBlob(
        (b) => resolve(b),
        "image/jpeg",
        0.92, // JPEG quality — small enough to upload fast, high enough for OCR
      ),
    );
    stopStream();
    if (!blob) {
      setErrMsg("The browser returned an empty frame. Try again.");
      setMode("idle");
      return;
    }
    const file = new File([blob], "capture.jpg", { type: "image/jpeg" });
    await sendImage(file);
  };

  const cancelLive = () => {
    stopStream();
    setMode("idle");
  };

  // Shared upload path — used by both file picker and live capture.
  const sendImage = async (file: File) => {
    if (!file.type.startsWith("image/")) {
      setErrMsg("That's not an image. JPG, PNG, HEIC, or WebP works.");
      return;
    }
    setErrMsg(null);
    setMode("uploading");
    setPreview(URL.createObjectURL(file));
    try {
      setMode("reading");
      const transcript = await ocrPhotoToTranscript(file);
      if (!transcript || transcript.trim().length < 30) {
        setErrMsg(
          "Couldn't read enough text from that photo. Try a clearer shot or better lighting.",
        );
        setMode("idle");
        setPreview(null);
        return;
      }
      onTranscript(transcript);
    } catch (e) {
      setErrMsg(e instanceof Error ? e.message : String(e));
      setMode("idle");
      setPreview(null);
    }
  };

  // Pretty camera label — strip "(USB Video Class)" etc. and prefer iPhone
  // labels first so the demo selector reads naturally.
  const cameraLabel = (d: MediaDeviceInfo, idx: number): string => {
    const raw = (d.label || `Camera ${idx + 1}`).trim();
    return raw.replace(/\s*\([^)]*\)\s*$/, "");
  };

  const sortedCameras = [...cameras].sort((a, b) => {
    const ai = /iphone/i.test(a.label) ? 0 : 1;
    const bi = /iphone/i.test(b.label) ? 0 : 1;
    return ai - bi;
  });

  return (
    <div className="max-w-3xl">
      <button
        onClick={onBack}
        className="bx-eyebrow hover:text-bx-ink mb-8 inline-flex items-center gap-2 transition-colors"
      >
        ← Back
      </button>

      <div className="mb-10">
        <h2 className="font-serif text-[44px] leading-[1.05] tracking-tightest text-bx-ink">
          Photograph your notes.
        </h2>
        <p className="text-[16px] text-bx-ink2 mt-3 max-w-2xl">
          Aim your iPhone at the page and capture. We read the handwriting
          and turn it into a usable transcript.
        </p>
      </div>

      {/* LIVE CAMERA MODE */}
      {mode === "live" && (
        <div className="bx-card overflow-hidden">
          <div className="relative bg-black aspect-[4/3] w-full">
            <video
              ref={videoRef}
              playsInline
              muted
              className="absolute inset-0 w-full h-full object-cover"
            />
            {/* Subtle viewfinder bracket marks */}
            <div className="pointer-events-none absolute inset-6 border border-white/30" />
            <span className="absolute top-4 left-4 inline-flex items-center gap-2 px-2.5 py-1 bg-black/60 text-white">
              <span className="w-1.5 h-1.5 rounded-full bg-bx-accent animate-pulse" />
              <span className="text-[10.5px] uppercase tracking-widestest font-medium">
                Live
              </span>
            </span>
          </div>
          <div className="p-5 flex items-center justify-between gap-3 flex-wrap">
            <div className="flex items-center gap-3">
              <button onClick={cancelLive} className="bx-btn-ghost">
                Cancel
              </button>
              {sortedCameras.length > 1 && (
                <label className="flex items-center gap-2">
                  <span className="bx-eyebrow">Camera</span>
                  <select
                    value={activeCameraId ?? ""}
                    onChange={(e) => switchCamera(e.target.value)}
                    className="border border-bx-line bg-bx-surface px-3 py-2 text-[13px] focus:outline-none focus:border-bx-accent"
                  >
                    {sortedCameras.map((d, idx) => (
                      <option key={d.deviceId} value={d.deviceId}>
                        {cameraLabel(d, idx)}
                      </option>
                    ))}
                  </select>
                </label>
              )}
            </div>
            <button onClick={captureFrame} className="bx-btn-primary">
              Capture →
            </button>
          </div>
        </div>
      )}

      {/* IDLE DROP ZONE */}
      {mode === "idle" && !preview && (
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={async (e) => {
            e.preventDefault();
            setDragOver(false);
            const file = e.dataTransfer.files?.[0];
            if (file) await sendImage(file);
          }}
          className={[
            "border-2 border-dashed p-12 text-center transition-all duration-200",
            dragOver
              ? "border-bx-accent bg-bx-accentSoft"
              : "border-bx-line bg-bx-surface",
          ].join(" ")}
        >
          <div className="font-serif text-[26px] tracking-tightest text-bx-ink mb-2">
            Drop a photo here
          </div>
          <div className="text-[14px] text-bx-ink2 mb-6">
            or use the buttons below
          </div>
          <div className="flex justify-center gap-3 flex-wrap">
            <button
              type="button"
              onClick={() => fileRef.current?.click()}
              className="bx-btn-ghost"
            >
              Choose a file
            </button>
            <button
              type="button"
              onClick={() => openCamera()}
              className="bx-btn-primary"
            >
              Use my camera →
            </button>
          </div>
          <div className="bx-stamp mt-5">
            iPhone shows up automatically when Continuity Camera is on
          </div>
          <input
            ref={fileRef}
            type="file"
            accept="image/*"
            className="hidden"
            onChange={async (e) => {
              const file = e.target.files?.[0];
              if (file) await sendImage(file);
            }}
          />
        </div>
      )}

      {/* UPLOADING / READING — thumbnail + status */}
      {(mode === "uploading" || mode === "reading") && preview && (
        <div className="bx-card">
          <div className="grid grid-cols-1 md:grid-cols-[220px_1fr] gap-0">
            <div className="border-r border-bx-lineSoft bg-bx-mist p-4 flex items-center justify-center">
              <img
                src={preview}
                alt="Captured note"
                className="max-h-56 max-w-full object-contain"
              />
            </div>
            <div className="p-6">
              <div className="bx-eyebrow mb-3">
                {mode === "reading" ? "Reading the handwriting" : "Uploading"}
              </div>
              <h3 className="font-serif text-[22px] tracking-tightest text-bx-ink leading-tight mb-3">
                {mode === "reading"
                  ? "Transcribing your notes…"
                  : "Sending image…"}
              </h3>
              <div className="flex items-center gap-2 text-[13px] text-bx-ink2">
                <span className="w-1.5 h-1.5 rounded-full bg-bx-accent animate-pulse" />
                {mode === "reading"
                  ? "About 20 seconds for a typical page."
                  : "Just a moment…"}
              </div>
            </div>
          </div>
        </div>
      )}

      {errMsg && (
        <div className="mt-4 text-[13px] text-bx-alarm border border-bx-alarm/40 bg-bx-alarmSoft px-4 py-3">
          {errMsg}
        </div>
      )}
      {error && !errMsg && (
        <div className="mt-4 text-[13px] text-bx-alarm border border-bx-alarm/40 bg-bx-alarmSoft px-4 py-3">
          {error}
        </div>
      )}
    </div>
  );
}
