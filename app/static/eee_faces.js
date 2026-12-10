// A driver's face in a circle: the photo of his file in HR -> Driver Hiring, or his initials when there is none.
// Used by the Driver Hiring list, Masters -> Driver master and the trip form's Driver Name list.
// The small picture (about 3 KB) is fetched only when it comes near the screen, once a visit; the server lets the
// browser keep it, as a photo changed by HR gets a new id. The route gives out the driver's photo and nothing else.
const FACE_API = "/api/eee-taxi/drivers/photos/";
const _faces = new Map();      // photo id -> its small picture's address, for this visit
const _facesWatched = new Set();
let _faceWatch = null;

function faceEsc(text) {
  return String(text ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function faceInitials(name) {
  const words = String(name || "").split(/\s+/).filter(word => /^[a-z]/i.test(word));
  return words.slice(0, 2).map(word => word[0].toUpperCase()).join("") || "?";
}

// size: "" (38px, the Driver Hiring list), "lg" (56px, the trip form's Driver Name list), "sm" (28px) or "xs" (24px).
function driverFace(name, photoId, size = "") {
  const sized = size ? ` ${size}` : "";
  const initials = faceEsc(faceInitials(name));
  return photoId ? `<span class="drv-face${sized}" data-photo="${faceEsc(photoId)}" aria-hidden="true">${initials}</span>`
    : `<span class="drv-face none${sized}" aria-hidden="true">${initials}</span>`;
}

// Starts watching the faces under root that have not been shown yet.
function facesWatch(root) {
  if (!root) return;
  if (!_faceWatch) {
    _faceWatch = new IntersectionObserver(entries => entries.forEach(entry => {
      if (!entry.isIntersecting) return;
      _faceWatch.unobserve(entry.target);
      _facesWatched.delete(entry.target);
      faceShow(entry.target);
    }), { rootMargin: "300px 0px" });
  }
  // Faces of a list drawn again are gone from the page: stop watching them.
  _facesWatched.forEach(face => { if (!face.isConnected) { _faceWatch.unobserve(face); _facesWatched.delete(face); } });
  root.querySelectorAll(".drv-face[data-photo]:not(.has)").forEach(face => {
    if (_faces.has(face.dataset.photo)) { faceShow(face); return; }   // already fetched this visit
    _facesWatched.add(face);
    _faceWatch.observe(face);
  });
}

async function faceShow(face) {
  const id = face.dataset.photo;
  if (!_faces.has(id)) {
    const promise = fetch(FACE_API + encodeURIComponent(id), { headers: authHeaders() })
      .then(response => { if (!response.ok) throw new Error("no picture"); return response.blob(); })
      .then(blob => URL.createObjectURL(blob));
    _faces.set(id, promise);
    promise.catch(() => _faces.delete(id));
  }
  try {
    const address = await _faces.get(id);
    face.style.backgroundImage = `url("${address}")`;
    face.classList.add("has");
  } catch (error) { /* the initials stay */ }
}
