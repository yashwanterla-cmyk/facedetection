# GreenLedger — Face Recognition Attendance

A Flask attendance dashboard for consent-based student enrollment, live webcam recognition, attendance correction, searchable history, and Excel/PDF reports. Face embeddings are encrypted before they are stored; enrollment photographs are processed in memory and discarded.

## Requirements

- Python 3.10–3.12 (TensorFlow/DeepFace compatibility varies by platform)
- Windows, macOS, or Linux
- A webcam and a modern browser for enrollment and live recognition
- HTTPS for browser camera permissions outside `localhost`

The first recognition request may download DeepFace model weights. Allow several GB of temporary space for its model dependencies and weights.

## Install and run

From the project directory, create and activate a virtual environment:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python setup.py
flask init-db
flask run
```

Open <http://127.0.0.1:5000> and choose **Sign up** to create an administrator account. Alternatively, create one from the command line with `flask create-admin`. `python setup.py` creates `.env` with unique Flask and Fernet keys; keep it private, back it up securely, and never commit it. The Fernet key is required to decrypt existing embeddings.

Sign-up is open: anyone who can reach the application can create an administrator account with full access to student and attendance data. Run the application only on a trusted network and restrict access at the firewall or reverse proxy. Do not expose public sign-up to the internet.

For production, set `COOKIE_SECURE=true`, serve behind HTTPS, configure a production WSGI server, restrict network access, and take encrypted database/key backups. Do not expose Flask's development server to the internet.

## Project layout

```text
app.py                       Flask application factory
attendance/
  auth.py                    Admin authentication, public sign-up, and CLI account creation
  db.py                      SQLite schema and connection management
  main.py                    Admin dashboard and statistics
  recognition.py             Encrypted embeddings, detection, matching, check-ins
  reports.py                 Search, manual corrections, PDF and Excel exports
  students.py                Consent-based enrollment and student history
templates/                    Bootstrap/Jinja pages
static/css/app.css            Responsive green/white dashboard theme
static/js/                    Webcam capture and live scanning
instance/                     Local SQLite database (created at setup)
requirements.txt
setup.py
tests/
```

## Student enrollment and recognition

1. Sign in, open **Students → Register student**, and enter the official student details.
2. Obtain informed consent before checking the consent box. Capture one clear face in even lighting.
3. The application detects exactly one face, generates a 512-dimensional FaceNet embedding, encrypts it with Fernet, and stores the consent timestamp. The source photograph is not retained.
4. Open **Live recognition**, grant camera permission, and start scanning. Detected faces are checked by DeepFace anti-spoofing and compared against enrolled embeddings using cosine distance.
5. A match is accepted only below `FACE_MATCH_THRESHOLD` in `.env` (default `0.30` for Facenet512). The threshold is a starting point, not a universal accuracy guarantee: validate it using consented, representative local data before operational use. Matching uses the closest enrolled embedding and rejects distances at or above the configured threshold.
6. Successful matches insert at most one attendance row per student per day. Unknown faces and failed liveness checks do not create attendance.

The camera must be available to the browser. The browser sends temporary image frames to the Flask server; images are not saved to disk. The app does not retain enrollment photos or recognition frames.

## Attendance and reporting

- Dashboard shows today's registered, present, and not-yet-present counts with a weekly activity chart.
- The reports page supports date range and student name/ID search, `.xlsx` and `.pdf` export, and manual present/absent corrections.
- Attendance has a database uniqueness constraint on `(student_id, date)`; recognition cannot create duplicates. Manual edits intentionally upsert the selected record.
- Individual attendance history is available from the Students table.

## Security and operational notes

- Admin passwords are hashed with Werkzeug's password hashing and need at least 12 characters. Public sign-up creates a full administrator account; anyone who can reach the app can register.
- Admin routes require a signed-in session. Mutating forms and the recognition API are protected by CSRF tokens.
- Face embeddings are encrypted at rest with the Fernet key in `.env`. SQLite metadata and attendance are not encrypted; use protected storage and encrypted backups.
- Consent is required before enrollment. Provide a manual alternative for anyone who cannot or does not wish to use facial recognition, and follow applicable privacy and biometric-data laws.
- Anti-spoofing is a safeguard, not a guarantee. Keep a human administrator present and do not make high-impact decisions solely from automated recognition. Provide a manual attendance alternative.
- Thresholds, liveness performance, lighting, pose, demographic accuracy, and camera conditions need institution-specific testing before deployment. No accuracy claim is made by this sample system.
- Recognition is unavailable if the DeepFace detector, models, or anti-spoofing dependencies fail; the application reports an error rather than silently marking attendance.

## Tests

Run the focused automated tests:

```powershell
python -m unittest discover -s tests -v
```

The tests cover encrypted embedding round-trips, distance-based matching and unknown rejection, database attendance de-duplication, manual correction, authentication, and report exports. Camera quality, real identity accuracy, and presentation attacks require controlled, consented hardware testing; they are not simulated by the automated suite.
