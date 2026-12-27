'use client';

import { useLayoutEffect, useRef, useState } from 'react';

const MAX_BYTES = 5 * 1024 * 1024;
const formats = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/mp4'];
const unavailable = 'دسترسی به میکروفون یا ضبط صدا امکان‌پذیر نیست.';

type Capture = {
  stream?: MediaStream;
  recorder?: MediaRecorder;
  context?: AudioContext;
  stoppedAt?: number;
};

type VoiceState =
  | { phase: 'idle'; error?: string }
  | { phase: 'starting' }
  | { phase: 'recording'; startedAt: number; analyser?: AnalyserNode }
  | { phase: 'stopping' }
  | { phase: 'ready'; file: File; key: string; seconds: number };

function release(capture: Capture) {
  const { recorder, stream, context } = capture;
  if (recorder) {
    recorder.ondataavailable = recorder.onstop = recorder.onerror = null;
    if (recorder.state !== 'inactive') recorder.stop();
  }
  stream?.getTracks().forEach(track => {
    track.onended = null;
    track.stop();
  });
  if (context) void context.close();
}

function createAudioContext() {
  try {
    return new AudioContext();
  } catch {
    // Recording can still proceed when Web Audio is unavailable.
    return undefined;
  }
}

function monitor(capture: Capture, stream: MediaStream) {
  try {
    if (!capture.context) return;
    const analyser = capture.context.createAnalyser();
    analyser.fftSize = 1024;
    capture.context.createMediaStreamSource(stream).connect(analyser);
    return analyser;
  } catch {
    return undefined;
  }
}

export function useVoiceRecorder(scope: string | null) {
  const active = useRef<Capture | null>(null);
  const [state, setState] = useState<VoiceState>({ phase: 'idle' });
  const [previousScope, setPreviousScope] = useState(scope);
  if (previousScope !== scope) {
    setPreviousScope(scope);
    setState({ phase: 'idle' });
  }

  function reset(error?: string) {
    if (active.current) release(active.current);
    active.current = null;
    setState({ phase: 'idle', error });
  }

  useLayoutEffect(() => {
    return () => {
      if (active.current) release(active.current);
      active.current = null;
    };
  }, [scope]);

  async function start() {
    if (!scope || active.current || state.phase !== 'idle') return;
    const capture: Capture = {};
    active.current = capture;
    setState({ phase: 'starting' });

    function fail(error: string) {
      if (active.current !== capture) return;
      reset(error);
    }

    try {
      const mimeType = formats.find(format => typeof MediaRecorder !== 'undefined' && MediaRecorder.isTypeSupported(format));
      if (!mimeType || !navigator.mediaDevices?.getUserMedia) throw new Error('unsupported');
      // Create the meter during the user gesture. Recording also works without Web Audio.
      capture.context = createAudioContext();
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (active.current !== capture) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      capture.stream = stream;
      for (const track of stream.getAudioTracks()) {
        track.onended = () => fail('اتصال میکروفون قطع شد. دوباره تلاش کنید.');
      }
      const recorder = new MediaRecorder(stream, { mimeType });
      capture.recorder = recorder;
      const chunks: Blob[] = [];
      let bytes = 0;
      const startedAt = performance.now();
      recorder.ondataavailable = ({ data }) => {
        if (active.current !== capture) return;
        bytes += data.size;
        if (bytes > MAX_BYTES) return fail('حجم پیام صوتی از ۵ مگابایت بیشتر شد.');
        if (data.size) chunks.push(data);
      };
      recorder.onerror = () => fail('ضبط صدا متوقف شد. دوباره تلاش کنید.');
      recorder.onstop = () => {
        if (active.current !== capture) return;
        if (!bytes) return fail('صدایی ضبط نشد. دوباره تلاش کنید.');
        release(capture);
        active.current = null;
        const type = mimeType.split(';')[0];
        const file = new File(chunks, `voice.${type === 'audio/mp4' ? 'm4a' : type.split('/')[1]}`, { type });
        const seconds = Math.floor(((capture.stoppedAt ?? performance.now()) - startedAt) / 1000);
        setState({ phase: 'ready', file, key: crypto.randomUUID(), seconds });
      };
      recorder.start(1000);
      setState({ phase: 'recording', startedAt, analyser: monitor(capture, stream) });
    } catch (error) {
      fail(error instanceof DOMException && error.name === 'NotAllowedError'
        ? 'برای ضبط صدا، دسترسی به میکروفون را در مرورگر فعال کنید.'
        : unavailable);
    }
  }

  function stop() {
    const capture = active.current;
    if (capture?.recorder?.state !== 'recording') return;
    capture.stoppedAt = performance.now();
    setState({ phase: 'stopping' });
    capture.recorder.stop();
    capture.stream?.getTracks().forEach(track => track.stop());
    capture.stream = undefined;
  }

  return { enabled: !!scope, state, start, stop, cancel: () => reset() };
}
