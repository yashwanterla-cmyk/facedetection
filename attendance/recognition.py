import base64
import binascii
import io
import json
import logging
import re
from datetime import date, datetime

import numpy as np
from cryptography.fernet import Fernet, InvalidToken
from flask import Blueprint, current_app, jsonify, render_template, request
from PIL import Image, UnidentifiedImageError

from attendance.auth import login_required
from attendance.db import get_db

recognition_bp = Blueprint("recognition", __name__)
logger = logging.getLogger(__name__)
DATA_URL = re.compile(r"^data:image/(?:jpeg|png|webp);base64,")


def _fernet():
    key = current_app.config["BIOMETRIC_KEY"]
    if isinstance(key, str):
        key = key.encode("ascii")
    return Fernet(key)


def encrypt_embedding(embedding):
    payload = json.dumps([float(value) for value in embedding], separators=(",", ":")).encode()
    return _fernet().encrypt(payload).decode("ascii")


def decrypt_embedding(value):
    try:
        return np.asarray(json.loads(_fernet().decrypt(value.encode("ascii"))), dtype=np.float32)
    except (InvalidToken, ValueError, TypeError, UnicodeError) as exc:
        raise ValueError("Stored biometric data cannot be decrypted; check BIOMETRIC_KEY.") from exc


def decode_image(value):
    if not isinstance(value, str):
        raise ValueError("Image data is required.")
    value = DATA_URL.sub("", value.strip(), count=1)
    try:
        raw = base64.b64decode(value, validate=True)
        image = Image.open(io.BytesIO(raw)).convert("RGB")
        image.thumbnail((1280, 1280))
        return np.asarray(image)[:, :, ::-1].copy()
    except (binascii.Error, UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValueError("The submitted image is invalid.") from exc


def _deepface():
    try:
        from deepface import DeepFace
    except ImportError as exc:
        raise RuntimeError("Face recognition dependencies are missing. Install requirements.txt.") from exc
    return DeepFace


def extract_faces(image, anti_spoofing=True):
    deepface = _deepface()
    return deepface.extract_faces(
        img_path=image,
        detector_backend="opencv",
        enforce_detection=True,
        align=True,
        anti_spoofing=anti_spoofing,
    )


def face_embedding(face_image):
    face_image = np.asarray(face_image)
    if np.issubdtype(face_image.dtype, np.floating) and face_image.size and face_image.max() <= 1:
        face_image = np.rint(face_image * 255).astype(np.uint8)
    if face_image.ndim == 3 and face_image.shape[2] == 3:
        face_image = face_image[:, :, ::-1].copy()
    representation = _deepface().represent(
        img_path=face_image,
        model_name="Facenet512",
        detector_backend="skip",
        enforce_detection=False,
        align=False,
    )
    if not representation:
        raise RuntimeError("The recognition model did not return a face embedding.")
    return np.asarray(representation[0]["embedding"], dtype=np.float32)


def cosine_distance(first, second):
    denominator = float(np.linalg.norm(first) * np.linalg.norm(second))
    if denominator == 0:
        return 1.0
    return 1.0 - float(np.dot(first, second) / denominator)


def match_embedding(embedding, students):
    best_student = None
    best_distance = float("inf")
    for student in students:
        known = decrypt_embedding(student["face_embedding"])
        if known.shape != embedding.shape:
            logger.error("Stored embedding dimension mismatch for student %s", student["student_id"])
            continue
        distance = cosine_distance(embedding, known)
        if distance < best_distance:
            best_distance, best_student = distance, student
    threshold = current_app.config["FACE_MATCH_THRESHOLD"]
    if best_student is None or best_distance >= threshold:
        return None, best_distance
    return best_student, best_distance


@recognition_bp.get("/recognition")
@login_required
def page():
    return render_template("recognition.html")


@recognition_bp.post("/api/recognize")
@login_required
def recognize():
    payload = request.get_json(silent=True) or {}
    try:
        image = decode_image(payload.get("image"))
        faces = extract_faces(image, anti_spoofing=True)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    except Exception as exc:
        logger.exception("Face detection or liveness check failed")
        return jsonify(error=f"Recognition is unavailable: {exc}"), 503

    students = get_db().execute(
        "SELECT student_id, name, face_embedding FROM students ORDER BY student_id"
    ).fetchall()
    results = []
    seen = set()
    today = date.today().isoformat()
    for face in faces:
        area = face.get("facial_area", {})
        is_real = face.get("is_real", False)
        if not is_real:
            results.append({"recognized": False, "reason": "Liveness check failed"})
            continue
        try:
            embedding = face_embedding(face["face"])
            student, distance = match_embedding(embedding, students)
        except Exception as exc:
            logger.exception("Embedding or matching failed")
            return jsonify(error=f"Recognition could not be completed: {exc}"), 503
        if student is None:
            results.append({
                "recognized": False,
                "reason": "Unknown face",
                "distance": round(distance, 4) if np.isfinite(distance) else None,
                "box": area,
            })
            continue

        already_seen = student["student_id"] in seen
        seen.add(student["student_id"])
        cursor = get_db().execute(
            """INSERT OR IGNORE INTO attendance
               (student_id, date, check_in_time, status, source)
               VALUES (?, ?, ?, 'present', 'recognition')""",
            (student["student_id"], today, datetime.now().strftime("%H:%M:%S")),
        )
        get_db().commit()
        results.append({
            "recognized": True,
            "student_id": student["student_id"],
            "name": student["name"],
            "distance": round(distance, 4),
            "attendance_marked": cursor.rowcount == 1,
            "already_seen_in_frame": already_seen,
            "box": area,
        })
    return jsonify(faces=len(faces), results=results)
