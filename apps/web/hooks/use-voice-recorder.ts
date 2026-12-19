'use client';

import { useEffect, useRef, useState } from 'react';

const MAX_BYTES = 5 * 1024 * 1024;
const formats = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/mp4'];

export function useVoiceRecorder(onRecorded: (file: File) => void) {
  const recorder = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const mounted = useRef(true);
  const [recording, setRecording] = useState(false);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      if (recorder.current?.state === 'recording') recorder.current.stop();
      stream.current?.getTracks().forEach((track) => track.stop());
    };
  }, []);
  async function start() {
    setError(''); setStarting(true);
    try {
      const mimeType = formats.find((format) => typeof MediaRecorder !== 'undefined' && MediaRecorder.isTypeSupported(format));
      if (!mimeType || !navigator.mediaDevices?.getUserMedia) throw new Error('unsupported');
      const audio = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!mounted.current) { audio.getTracks().forEach((track) => track.stop()); return; }
      stream.current = audio;
      const current = new MediaRecorder(audio, { mimeType });
      const chunks: Blob[] = [];
      let bytes = 0;
      current.ondataavailable = (event) => {
        chunks.push(event.data);
        bytes += event.data.size;
        if (bytes > MAX_BYTES && current.state === 'recording') current.stop();
      };
      current.onstop = () => {
        audio.getTracks().forEach((track) => track.stop());
        if (!mounted.current) return;
        setRecording(false);
        if (!bytes || bytes > MAX_BYTES) { setError('حجم فایل صوتی باید کمتر از ۵ مگابایت باشد.'); return; }
        const type = mimeType.split(';')[0];
        onRecorded(new File(chunks, `voice.${type === 'audio/mp4' ? 'm4a' : type.split('/')[1]}`, { type }));
      };
      recorder.current = current;
      current.start(1000);
      setRecording(true);
    } catch {
      stream.current?.getTracks().forEach((track) => track.stop());
      if (mounted.current) setError('دسترسی به میکروفون یا ضبط صوت امکان‌پذیر نیست.');
    } finally { if (mounted.current) setStarting(false); }
  }
  function stop() { if (recorder.current?.state === 'recording') recorder.current.stop(); }
  return { recording, starting, error, start, stop };
}
