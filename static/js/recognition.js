(() => {
  const video = document.getElementById("live-video");
  if (!video) return;
  const canvas = document.getElementById("live-canvas");
  const startButton = document.getElementById("start-scan");
  const stopButton = document.getElementById("stop-scan");
  const state = document.getElementById("scanner-state");
  const dot = document.getElementById("scanner-dot");
  const results = document.getElementById("recognition-results");
  let stream;
  let timer;
  let busy = false;
  let stopped = true;

  function setState(text, active) {
    state.textContent = text;
    dot.classList.toggle("active", active);
  }

  function showResult(result) {
    const item = document.createElement("article");
    item.className = `recognition-item ${result.recognized ? "recognized" : "unknown"}`;
    const icon = document.createElement("i");
    icon.className = `bi ${result.recognized ? "bi-person-check-fill" : "bi-person-exclamation"}`;
    const content = document.createElement("div");
    const title = document.createElement("b");
    title.textContent = result.recognized ? result.name : (result.reason || "Unknown face");
    const detail = document.createElement("span");
    detail.textContent = result.recognized
      ? `${result.student_id} · distance ${result.distance.toFixed(3)} · ${result.attendance_marked ? "Attendance recorded" : "Already marked today"}`
      : (result.distance == null ? "No attendance recorded" : `No enrolled match · distance ${result.distance.toFixed(3)}`);
    content.append(title, detail);
    const time = document.createElement("time");
    time.textContent = new Date().toLocaleTimeString();
    item.append(icon, content, time);
    if (results.querySelector(".result-empty")) results.replaceChildren();
    results.prepend(item);
    while (results.children.length > 30) results.lastElementChild.remove();
  }

  async function scan() {
    if (busy || stopped || !video.videoWidth) return;
    busy = true;
    canvas.width = Math.min(video.videoWidth, 800);
    canvas.height = Math.round(canvas.width * video.videoHeight / video.videoWidth);
    canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
    try {
      const response = await fetch("/api/recognize", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": document.querySelector('meta[name="csrf-token"]').content,
        },
        body: JSON.stringify({ image: canvas.toDataURL("image/jpeg", 0.78) }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Recognition request failed.");
      data.results.forEach(showResult);
      setState(data.faces ? `Scanning · ${data.faces} face${data.faces === 1 ? "" : "s"} detected` : "Scanning · no faces detected", true);
    } catch (error) {
      setState(error.message, false);
      stop();
    } finally {
      busy = false;
    }
  }

  function stop() {
    stopped = true;
    clearInterval(timer);
    stream?.getTracks().forEach((track) => track.stop());
    video.srcObject = null;
    document.getElementById("live-placeholder").hidden = false;
    document.getElementById("scan-line").classList.remove("scanning");
    startButton.disabled = false;
    stopButton.disabled = true;
    setState("Camera is off", false);
  }

  startButton.addEventListener("click", async () => {
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "user" }, audio: false });
      video.srcObject = stream;
      await video.play();
      document.getElementById("live-placeholder").hidden = true;
      document.getElementById("scan-line").classList.add("scanning");
      stopped = false;
      startButton.disabled = true;
      stopButton.disabled = false;
      setState("Camera connected · starting scan", true);
      await scan();
      if (!stopped) timer = setInterval(scan, 2200);
    } catch (error) {
      setState(`Camera unavailable: ${error.message}`, false);
    }
  });

  stopButton.addEventListener("click", stop);
  document.getElementById("clear-results").addEventListener("click", () => {
    results.innerHTML = '<div class="result-empty"><i class="bi bi-person-vcard"></i><b>No scans yet</b><span>Recognized students and unknown faces will appear here.</span></div>';
  });
  window.addEventListener("pagehide", stop);
})();
