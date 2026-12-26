// Read reviewed prompts only. Never send the user's message to browser speech synthesis.
export default function ({parentElement, data}) {
  const button = parentElement.querySelector("button");
  const status = parentElement.querySelector("span");
  const synth = window.speechSynthesis;
  let current;
  const reset = () => {
    current = null;
    button.textContent = "▶  " + data.listen;
  };
  status.textContent = "";
  reset();
  button.onclick = () => {
    if (!synth || !window.SpeechSynthesisUtterance) {
      status.textContent = data.unavailable;
      return;
    }
    if (current) {
      reset();
      synth.cancel();
      return;
    }
    status.textContent = "";
    const speech = new SpeechSynthesisUtterance(data.text);
    const voices = synth.getVoices();
    const prefix = data.lang.split("-")[0];
    const voice = voices.find(v => v.lang === data.lang)
      || voices.find(v => v.lang.startsWith(prefix));
    if (voices.length && !voice) {
      status.textContent = data.unavailable;
      return;
    }
    if (voice) speech.voice = voice;
    speech.lang = data.lang;
    speech.rate = 0.87;
    // Some engines report the previous cancellation after playback has restarted.
    speech.onend = () => { if (current === speech) reset(); };
    speech.onerror = (e) => {
      if (current !== speech) return;
      if (!["canceled", "interrupted"].includes(e.error)) status.textContent = data.unavailable;
      reset();
    };
    synth.cancel();
    current = speech;
    button.textContent = "■  " + data.stop;
    synth.speak(speech);
  };
  return () => {
    button.onclick = null;
    if (current) {
      current = null;
      synth.cancel();
    }
  };
}
