/**
 * useVoice.js — Browser MediaRecorder + SpeechSynthesis integration.
 *
 * Key fixes:
 * - recorder.start() with NO timeslice — collects a single complete webm blob
 *   with valid headers that Groq Whisper accepts.
 * - recorder.start(timeslice) fragments the webm container. Only the first chunk
 *   has the EBML header; subsequent chunks alone are NOT valid audio files.
 * - Minimum 1-second recording enforced before sending.
 */
import { useRef, useState, useCallback, useEffect } from "react";

const API_BASE = import.meta.env.VITE_API_URL || "";
const MIN_RECORDING_MS = 800;   // Require at least 800ms of speech

export function useVoice(sessionId) {
  const [isRecording, setIsRecording]   = useState(false);
  const [isSpeaking, setIsSpeaking]     = useState(false);
  const [volume, setVolume]             = useState(0);
  const [error, setError]               = useState(null);

  const mediaRecorder  = useRef(null);
  const audioChunks    = useRef([]);
  const analyserRef    = useRef(null);
  const animFrameRef   = useRef(null);
  const streamRef      = useRef(null);
  const recordStartRef = useRef(null);   // Track recording start time

  // ── Volume Analyser ──────────────────────────────────────────────────────
  const startVolumeTracker = useCallback((stream) => {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const source = ctx.createMediaStreamSource(stream);
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 256;
    source.connect(analyser);
    analyserRef.current = analyser;

    const data = new Uint8Array(analyser.frequencyBinCount);
    const tick = () => {
      analyser.getByteFrequencyData(data);
      const avg = data.reduce((a, b) => a + b, 0) / data.length;
      setVolume(Math.min(avg / 128, 1));
      animFrameRef.current = requestAnimationFrame(tick);
    };
    tick();
  }, []);

  // ── Start Recording ──────────────────────────────────────────────────────
  const startRecording = useCallback(async () => {
    setError(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;
      startVolumeTracker(stream);

      // Pick best supported MIME type — prefer webm/opus (Chrome), fall back to webm
      const mimeType = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg"].find(
        (m) => MediaRecorder.isTypeSupported(m)
      ) || "";

      const recorder = new MediaRecorder(stream, mimeType ? { mimeType } : {});
      mediaRecorder.current = recorder;
      audioChunks.current = [];
      recordStartRef.current = Date.now();

      recorder.ondataavailable = (e) => {
        if (e.data && e.data.size > 0) audioChunks.current.push(e.data);
      };

      // ✅ NO timeslice argument → single ondataavailable fires on stop()
      // This ensures a complete, self-contained webm file with proper EBML headers.
      recorder.start();
      setIsRecording(true);
    } catch (err) {
      setError("Microphone access denied or unavailable.");
      console.error("[Voice] startRecording error:", err);
    }
  }, [startVolumeTracker]);

  // ── Stop Recording & Upload ──────────────────────────────────────────────
  const stopRecording = useCallback(() => {
    if (!mediaRecorder.current || mediaRecorder.current.state === "inactive") return;

    const elapsed = Date.now() - (recordStartRef.current || 0);

    // Enforce minimum recording length to avoid sending fragments
    if (elapsed < MIN_RECORDING_MS) {
      console.warn(`[Voice] Recording too short (${elapsed}ms), ignoring.`);
      mediaRecorder.current.stop();
      streamRef.current?.getTracks().forEach((t) => t.stop());
      cancelAnimationFrame(animFrameRef.current);
      setVolume(0);
      setIsRecording(false);
      return;
    }

    mediaRecorder.current.onstop = async () => {
      cancelAnimationFrame(animFrameRef.current);
      setVolume(0);
      setIsRecording(false);
      streamRef.current?.getTracks().forEach((t) => t.stop());

      // All chunks merged into one complete blob
      const mimeType = mediaRecorder.current?.mimeType || "audio/webm";
      const blob = new Blob(audioChunks.current, { type: mimeType });

      console.log(`[Voice] Recording complete: ${blob.size} bytes, type: ${blob.type}`);

      if (blob.size < 2000) {
        console.warn("[Voice] Blob too small — likely empty recording.");
        setError("Recording was too short. Please hold the button for at least 1 second.");
        return;
      }

      if (!sessionId) return;

      try {
        const formData = new FormData();
        // Use the actual mime type to derive a proper extension
        const ext = mimeType.includes("ogg") ? "ogg" : "webm";
        formData.append("audio", blob, `speech.${ext}`);
        const res = await fetch(`${API_BASE}/audio/process/${sessionId}`, {
          method: "POST",
          body: formData,
        });
        if (!res.ok) {
          const err = await res.json().catch(() => ({ detail: res.statusText }));
          console.error("[Voice] Upload failed:", err);
          setError(`Upload error: ${err.detail || res.statusText}`);
        }
      } catch (err) {
        setError("Failed to send audio to server.");
        console.error("[Voice] upload error:", err);
      }
    };

    mediaRecorder.current.stop();
  }, [sessionId]);

  // ── SpeechSynthesis Talk-Back ─────────────────────────────────────────────
  const speak = useCallback((text) => {
    if (!text || !window.speechSynthesis) return;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.rate   = 0.95;
    utterance.pitch  = 1.0;
    utterance.volume = 1.0;
    const voices = window.speechSynthesis.getVoices();
    const preferred =
      voices.find((v) => v.lang.startsWith("en") && v.name.toLowerCase().includes("neural")) ||
      voices.find((v) => v.lang.startsWith("en")) ||
      voices[0];
    if (preferred) utterance.voice = preferred;
    utterance.onstart = () => setIsSpeaking(true);
    utterance.onend   = () => setIsSpeaking(false);
    utterance.onerror = () => setIsSpeaking(false);
    window.speechSynthesis.speak(utterance);
  }, []);

  useEffect(() => () => cancelAnimationFrame(animFrameRef.current), []);

  return { isRecording, isSpeaking, volume, error, startRecording, stopRecording, speak };
}
