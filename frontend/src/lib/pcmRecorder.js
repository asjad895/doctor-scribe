/**
 * Microphone capture helper producing 16 kHz mono Int16 PCM (~100 ms ArrayBuffers)
 * for Doctor Scribe's live streaming WebSocket (`/api/sep/sessions/{id}/live`).
 */
export async function startPcmRecorder({ onChunk, workletUrl = "/pcm-worklet.js" } = {}) {
  if (!navigator.mediaDevices?.getUserMedia) {
    throw new Error("Microphone capture is not supported in this browser.");
  }
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: {
      channelCount: 1,
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
    },
  });

  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  const ctx = new AudioCtx();
  await ctx.audioWorklet.addModule(workletUrl);

  const source = ctx.createMediaStreamSource(stream);
  const node = new AudioWorkletNode(ctx, "pcm16-worklet-processor");
  node.port.onmessage = (event) => {
    if (event.data && typeof onChunk === "function") {
      onChunk(event.data);
    }
  };
  source.connect(node);

  let stopped = false;
  return {
    async stop() {
      if (stopped) return;
      stopped = true;
      try { node.disconnect(); } catch {}
      try { source.disconnect(); } catch {}
      try { stream.getTracks().forEach((t) => t.stop()); } catch {}
      try { await ctx.close(); } catch {}
    },
  };
}
