import base64
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from cryptography.fernet import Fernet
from PIL import Image
from werkzeug.security import check_password_hash, generate_password_hash

from app import create_app
from attendance.db import get_db, init_db
from attendance.recognition import decrypt_embedding, encrypt_embedding, match_embedding


class AttendanceAppTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = str(Path(self.temp_dir.name) / "test.sqlite3")
        self.app = create_app({
            "TESTING": True,
            "SECRET_KEY": "test-secret",
            "BIOMETRIC_KEY": Fernet.generate_key(),
            "DATABASE": self.database,
            "FACE_MATCH_THRESHOLD": 0.30,
            "WTF_CSRF_ENABLED": False,
        })
        self.client = self.app.test_client()
        with self.app.app_context():
            init_db()
            get_db().execute(
                "INSERT INTO admins (username, password_hash) VALUES (?, ?)",
                ("admin", generate_password_hash("a-secure-test-password")),
            )
            get_db().commit()

    def tearDown(self):
        self.temp_dir.cleanup()

    def login(self):
        return self.client.post("/login", data={
            "username": "admin",
            "password": "a-secure-test-password",
        }, follow_redirects=True)

    def image_payload(self):
        image_buffer = io.BytesIO()
        Image.new("RGB", (8, 8), color="white").save(image_buffer, format="PNG")
        encoded = base64.b64encode(image_buffer.getvalue()).decode("ascii")
        return f"data:image/png;base64,{encoded}"

    def add_student(self, student_id="ST-1", name="Test Student", embedding=None):
        with self.app.app_context():
            encrypted = encrypt_embedding(embedding if embedding is not None else [1.0, 0.0, 0.0])
            get_db().execute(
                """INSERT INTO students
                   (student_id, name, department, year, section, face_embedding, consent_at)
                   VALUES (?, ?, 'Computing', '1st Year', 'A', ?, '2026-01-01T10:00:00')""",
                (student_id, name, encrypted),
            )
            get_db().commit()

    def test_embedding_is_encrypted_and_round_trips(self):
        vector = np.array([0.25, -0.5, 0.75], dtype=np.float32)
        with self.app.app_context():
            encrypted = encrypt_embedding(vector)
            decoded = decrypt_embedding(encrypted)
        self.assertNotIn("0.25", encrypted)
        np.testing.assert_allclose(decoded, vector)

    def test_matching_rejects_unknown_face(self):
        self.add_student()
        with self.app.app_context():
            row = get_db().execute("SELECT * FROM students").fetchone()
            match, distance = match_embedding(np.array([0.0, 1.0, 0.0]), [row])
            self.assertIsNone(match)
            self.assertGreaterEqual(distance, self.app.config["FACE_MATCH_THRESHOLD"])

    def test_matching_accepts_a_close_enrolled_face(self):
        self.add_student(embedding=[1.0, 0.0, 0.0])
        with self.app.app_context():
            row = get_db().execute("SELECT * FROM students").fetchone()
            match, distance = match_embedding(np.array([1.0, 0.01, 0.0]), [row])
            self.assertEqual(match["student_id"], "ST-1")
            self.assertLess(distance, self.app.config["FACE_MATCH_THRESHOLD"])

    def test_authentication_and_duplicate_attendance_guard(self):
        self.add_student()
        self.assertEqual(self.client.get("/dashboard").status_code, 302)
        self.login()
        with self.app.app_context():
            record = ("ST-1", "2026-11-26", "09:00:00", "present", "recognition")
            get_db().execute(
                "INSERT OR IGNORE INTO attendance (student_id, date, check_in_time, status, source) VALUES (?, ?, ?, ?, ?)",
                record,
            )
            get_db().execute(
                "INSERT OR IGNORE INTO attendance (student_id, date, check_in_time, status, source) VALUES (?, ?, ?, ?, ?)",
                ("ST-1", "2026-11-26", "09:30:00", "present", "recognition"),
            )
            get_db().commit()
            count = get_db().execute("SELECT COUNT(*) FROM attendance").fetchone()[0]
            self.assertEqual(count, 1)

    def test_direct_signup_creates_admin_without_invitation(self):
        login_page = self.client.get("/login")
        self.assertIn(b'href="/signup"', login_page.data)
        signup_page = self.client.get("/signup")
        self.assertEqual(signup_page.status_code, 200)
        self.assertNotIn(b'name="token"', signup_page.data)
        self.assertNotIn(b"Invitation link required", signup_page.data)

        response = self.client.post("/signup", data={
            "username": "new.admin",
            "password": "a-different-secure-password",
            "confirm_password": "a-different-secure-password",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/login")
        login_page = self.client.get(response.headers["Location"])
        self.assertIn(b"account is ready", login_page.data)
        with self.app.app_context():
            admin = get_db().execute(
                "SELECT password_hash FROM admins WHERE username = 'new.admin'"
            ).fetchone()
            self.assertIsNotNone(admin)
            self.assertTrue(check_password_hash(admin["password_hash"], "a-different-secure-password"))
        signed_in = self.client.post("/login", data={
            "username": "new.admin",
            "password": "a-different-secure-password",
        }, follow_redirects=True)
        self.assertIn(b"Good day, new.admin", signed_in.data)

    def test_signup_rejects_duplicate_username_and_mismatched_passwords(self):
        duplicate = self.client.post("/signup", data={
            "username": "admin",
            "password": "a-different-secure-password",
            "confirm_password": "a-different-secure-password",
        })
        self.assertEqual(duplicate.status_code, 200)
        self.assertIn(b"already in use", duplicate.data)

        mismatch = self.client.post("/signup", data={
            "username": "mismatch",
            "password": "a-different-secure-password",
            "confirm_password": "a-notmatching-password",
        })
        self.assertEqual(mismatch.status_code, 200)
        self.assertIn(b"passwords do not match", mismatch.data)
        with self.app.app_context():
            self.assertIsNone(
                get_db().execute("SELECT admin_id FROM admins WHERE username = 'mismatch'").fetchone()
            )

    def test_multiple_recognized_faces_only_mark_one_check_in(self):
        self.add_student()
        self.login()
        face = {"face": np.zeros((8, 8, 3)), "is_real": True, "facial_area": {}}
        with patch("attendance.recognition.extract_faces", return_value=[face, face]), patch(
            "attendance.recognition.face_embedding", return_value=np.array([1.0, 0.0, 0.0])
        ):
            response = self.client.post("/api/recognize", json={"image": self.image_payload()})
        self.assertEqual(response.status_code, 200)
        results = response.get_json()["results"]
        self.assertTrue(results[0]["attendance_marked"])
        self.assertFalse(results[1]["attendance_marked"])
        self.assertTrue(results[1]["already_seen_in_frame"])
        with self.app.app_context():
            self.assertEqual(get_db().execute("SELECT COUNT(*) FROM attendance").fetchone()[0], 1)

    def test_unknown_and_non_live_faces_do_not_mark_attendance(self):
        self.add_student()
        self.login()
        faces = [
            {"face": np.zeros((8, 8, 3)), "is_real": True, "facial_area": {}},
            {"face": np.zeros((8, 8, 3)), "is_real": False, "facial_area": {}},
        ]
        with patch("attendance.recognition.extract_faces", return_value=faces), patch(
            "attendance.recognition.face_embedding", return_value=np.array([0.0, 1.0, 0.0])
        ):
            response = self.client.post("/api/recognize", json={"image": self.image_payload()})
        results = response.get_json()["results"]
        self.assertEqual(response.status_code, 200)
        self.assertEqual(results[0]["reason"], "Unknown face")
        self.assertEqual(results[1]["reason"], "Liveness check failed")
        with self.app.app_context():
            self.assertEqual(get_db().execute("SELECT COUNT(*) FROM attendance").fetchone()[0], 0)

    def test_manual_correction_and_report_exports(self):
        self.add_student()
        self.login()
        response = self.client.post("/reports", data={
            "student_id": "ST-1",
            "date": "2026-11-26",
            "status": "present",
            "check_in_time": "09:15",
        })
        self.assertEqual(response.status_code, 302)
        with self.app.app_context():
            row = get_db().execute("SELECT * FROM attendance").fetchone()
            self.assertEqual(row["check_in_time"], "09:15:00")
            self.assertEqual(row["source"], "manual")
        for file_format, mime in (
            ("xlsx", "spreadsheetml"),
            ("pdf", "application/pdf"),
        ):
            exported = self.client.get(f"/reports/export/{file_format}?start=2026-11-01&end=2026-11-30")
            self.assertEqual(exported.status_code, 200)
            self.assertIn(mime, exported.content_type)
            self.assertGreater(len(exported.data), 100)

    def test_report_rejects_impossible_calendar_date(self):
        self.login()
        response = self.client.get("/reports?start=2026-99-45&end=2026-11-30")
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
