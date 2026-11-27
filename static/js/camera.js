(() => {
  const video = document.getElementById("camera-video");
  if (!video) return;
  const canvas = document.getElementById("camera-canvas");
  const data = document.getElementById("photo-data");
  const status = document.getElementById("capture-status");
  const start = document.getElementById("start-camera");
  const capture = document.getElementById("capture-photo");
  let stream;

  start.addEventListener("click", async () => {
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "user" }, audio: false });
      video.srcObject = stream;
      document.getElementById("camera-placeholder").hidden = true;
      capture.disabled = false;
      start.disabled = true;
      status.textContent = "Camera is ready. Center one face in the guide.";
    } catch (error) {
      status.textContent = `Camera access failed: ${error.message}`;
    }
  });

  capture.addEventListener("click", () => {
    if (!video.videoWidth) return;
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d").drawImage(video, 0, 0);
    data.value = canvas.toDataURL("image/jpeg", 0.88);
    status.innerHTML = '<i class="bi bi-check-circle-fill"></i> Photo captured and ready to submit.';
    status.classList.add("captured");
  });

  document.getElementById("register-form").addEventListener("submit", (event) => {
    if (!data.value) {
      event.preventDefault();
      status.textContent = "Capture a photo before registering.";
      status.classList.add("capture-error");
    }
  });

  window.addEventListener("pagehide", () => stream?.getTracks().forEach((track) => track.stop()));
})();
