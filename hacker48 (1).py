import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import requests
from PIL import Image
import io
import os
import json
import time
import sqlite3
import hashlib
from datetime import datetime, date, timedelta
import vertexai
from vertexai.generative_models import GenerativeModel, Part
import plotly.graph_objects as go
import plotly.express as px

# Setup credentials
os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = "vision_key.json"

# API Keys
USDA_API_KEY = "V1xuO5d1ZhPH5dwybvGfJqDVjdh36FXBMhRVjydM"
PROJECT_ID = "nutrivision-490405"

# Initialize Vertex AI
vertexai.init(project=PROJECT_ID, location="us-central1")

# Foods with variants
FOOD_VARIANTS = {
    "paratha": {
        "label": "What type of paratha?",
        "options": [
            "plain paratha", "aloo paratha", "paneer paratha",
            "onion paratha", "mixed vegetable paratha",
            "gobi paratha", "methi paratha", "dal paratha",
            "mooli paratha"
        ]
    },
    "roti": {
        "label": "What type of roti?",
        "options": [
            "plain roti", "wheat roti",
            "multigrain roti", "missi roti"
        ]
    },
    "dosa": {
        "label": "What type of dosa?",
        "options": [
            "plain dosa", "masala dosa", "onion dosa",
            "paneer dosa", "cheese dosa", "rava dosa"
        ]
    },
    "uttapam": {
        "label": "What type of uttapam?",
        "options": [
            "plain uttapam", "onion uttapam",
            "tomato uttapam", "mixed vegetable uttapam"
        ]
    },
    "juice": {
        "label": "What type of juice?",
        "options": [
            "apple juice", "orange juice", "mango juice",
            "mixed fruit juice", "watermelon juice",
            "pomegranate juice", "pineapple juice",
            "sugarcane juice", "mosambi juice"
        ]
    },
    "shake": {
        "label": "What type of shake?",
        "options": [
            "banana shake", "mango shake", "strawberry shake",
            "chocolate shake", "vanilla shake",
            "chikoo shake", "mixed fruit shake"
        ]
    },
    "lassi": {
        "label": "What type of lassi?",
        "options": [
            "plain lassi", "sweet lassi", "mango lassi",
            "strawberry lassi", "salted lassi"
        ]
    },
    "sandwich": {
        "label": "What type of sandwich?",
        "options": [
            "plain sandwich", "vegetable sandwich",
            "paneer sandwich", "cheese sandwich",
            "grilled cheese sandwich", "club sandwich",
            "egg sandwich"
        ]
    },
    "pizza": {
        "label": "What type of pizza?",
        "options": [
            "margherita pizza", "veggie pizza",
            "paneer tikka pizza", "cheese pizza",
            "pepperoni pizza"
        ]
    },
    "biryani": {
        "label": "What type of biryani?",
        "options": [
            "vegetable biryani", "chicken biryani",
            "mutton biryani", "egg biryani", "paneer biryani"
        ]
    },
    "pulao": {
        "label": "What type of pulao?",
        "options": [
            "vegetable pulao", "peas pulao",
            "mushroom pulao", "chicken pulao"
        ]
    },
    "curry": {
        "label": "What type of curry?",
        "options": [
            "paneer curry", "vegetable curry", "chicken curry",
            "mutton curry", "fish curry", "egg curry"
        ]
    },
    "dal": {
        "label": "What type of dal?",
        "options": [
            "dal tadka", "dal makhani", "chana dal",
            "moong dal", "masoor dal", "toor dal", "urad dal"
        ]
    },
    "rice": {
        "label": "What type of rice?",
        "options": [
            "plain rice", "jeera rice", "fried rice",
            "curd rice", "lemon rice"
        ]
    },
    "idli": {
        "label": "What type of idli?",
        "options": [
            "plain idli", "rava idli",
            "oats idli", "masala idli"
        ]
    },
    "vada": {
        "label": "What type of vada?",
        "options": [
            "medu vada", "dahi vada",
            "aloo vada", "bread vada"
        ]
    },
    "chai": {
        "label": "What type of chai?",
        "options": [
            "plain chai", "masala chai", "ginger chai",
            "cutting chai", "green tea"
        ]
    }
}

def get_variant_key(food_name):
    food_lower = food_name.lower().strip()
    for key in FOOD_VARIANTS:
        if key in food_lower or food_lower in key:
            return key
    return None

# ─────────────────────────────────────────────
# DATABASE SETUP + MIGRATION
# ─────────────────────────────────────────────

def get_db():
    conn = sqlite3.connect("nutrivision.db", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()

    # ── users table (existing, unchanged) ──
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            age INTEGER,
            weight REAL,
            height REAL,
            gender TEXT,
            activity_level TEXT,
            goal TEXT,
            target_calories REAL,
            target_protein REAL,
            target_carbs REAL,
            target_fats REAL,
            is_demo INTEGER DEFAULT 0
        )
    """)

    # ── meals table (existing + migrate new columns) ──
    c.execute("""
        CREATE TABLE IF NOT EXISTS meals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            food_name TEXT,
            calories REAL,
            protein REAL,
            carbs REAL,
            fats REAL,
            meal_date TEXT,
            logged_at TEXT,
            meal_number INTEGER DEFAULT 1,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    # Safe migration — add meal_number if it doesn't exist yet
    try:
        c.execute("ALTER TABLE meals ADD COLUMN meal_number INTEGER DEFAULT 1")
    except Exception:
        pass  # Column already exists

    # ── daily_logs table (new) ──
    c.execute("""
        CREATE TABLE IF NOT EXISTS daily_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            log_date TEXT NOT NULL,
            total_calories REAL DEFAULT 0,
            total_protein REAL DEFAULT 0,
            total_carbs REAL DEFAULT 0,
            total_fats REAL DEFAULT 0,
            meals_count INTEGER DEFAULT 0,
            calorie_target REAL DEFAULT 0,
            protein_target REAL DEFAULT 0,
            carbs_target REAL DEFAULT 0,
            fats_target REAL DEFAULT 0,
            calorie_adherence_pct REAL DEFAULT 0,
            energy_score INTEGER DEFAULT NULL,
            UNIQUE(user_id, log_date),
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    # ── weekly_logs table (new) ──
    c.execute("""
        CREATE TABLE IF NOT EXISTS weekly_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            week_start TEXT NOT NULL,
            week_end TEXT NOT NULL,
            days_logged INTEGER DEFAULT 0,
            days_on_target INTEGER DEFAULT 0,
            days_over_target INTEGER DEFAULT 0,
            days_under_target INTEGER DEFAULT 0,
            avg_calorie_adherence REAL DEFAULT 0,
            avg_protein_adherence REAL DEFAULT 0,
            avg_energy_score REAL DEFAULT NULL,
            UNIQUE(user_id, week_start),
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    # ── weight_logs table (new) ──
    c.execute("""
        CREATE TABLE IF NOT EXISTS weight_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            log_date TEXT NOT NULL,
            weight_kg REAL NOT NULL,
            note TEXT DEFAULT NULL,
            logged_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    conn.commit()

    # ── Backfill daily_logs from existing meals ──
    # For all existing meal dates, create daily_log entries
    c.execute("""
        SELECT DISTINCT user_id, meal_date FROM meals
    """)
    existing = c.fetchall()
    for row in existing:
        uid, mdate = row[0], row[1]
        # Get user targets
        c.execute("SELECT * FROM users WHERE id=?", (uid,))
        u = c.fetchone()
        if not u:
            continue
        # Check if daily_log already exists
        c.execute("SELECT id FROM daily_logs WHERE user_id=? AND log_date=?",
                  (uid, mdate))
        if c.fetchone():
            continue
        # Compute totals
        c.execute("""
            SELECT SUM(calories), SUM(protein), SUM(carbs), SUM(fats), COUNT(*)
            FROM meals WHERE user_id=? AND meal_date=?
        """, (uid, mdate))
        totals = c.fetchone()
        tot_cal = totals[0] or 0
        tot_pro = totals[1] or 0
        tot_carb = totals[2] or 0
        tot_fat = totals[3] or 0
        meals_ct = totals[4] or 0
        t_cal = u["target_calories"] or 1
        adherence = round((tot_cal / t_cal) * 100, 1)
        c.execute("""
            INSERT OR IGNORE INTO daily_logs
            (user_id, log_date, total_calories, total_protein,
             total_carbs, total_fats, meals_count,
             calorie_target, protein_target, carbs_target, fats_target,
             calorie_adherence_pct)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        """, (uid, mdate, tot_cal, tot_pro, tot_carb, tot_fat,
              meals_ct, u["target_calories"], u["target_protein"],
              u["target_carbs"], u["target_fats"], adherence))

    conn.commit()
    conn.close()

# ─────────────────────────────────────────────
# FITNESS FORMULAS
# ─────────────────────────────────────────────
def calculate_targets(age, weight, height, gender,
                      activity_level, goal):
    if gender == "Male":
        bmr = 10 * weight + 6.25 * height - 5 * age + 5
    else:
        bmr = 10 * weight + 6.25 * height - 5 * age - 161

    activity_multipliers = {
        "Sedentary": 1.2, "Light": 1.375,
        "Moderate": 1.55, "Active": 1.725, "Very Active": 1.9
    }
    tdee = bmr * activity_multipliers.get(activity_level, 1.55)

    if goal == "Weight Loss":
        target_calories = tdee - 500
        protein_per_kg = 1.6
        fat_ratio = 0.25
    elif goal == "Muscle Gain":
        target_calories = tdee + 300
        protein_per_kg = 2.2
        fat_ratio = 0.25
    elif goal == "Manage Diabetes":
        target_calories = tdee - 200
        protein_per_kg = 1.2
        fat_ratio = 0.35
    else:
        target_calories = tdee
        protein_per_kg = 1.4
        fat_ratio = 0.30

    target_protein = round(protein_per_kg * weight, 1)
    target_fats = round((target_calories * fat_ratio) / 9, 1)
    protein_calories = target_protein * 4
    fat_calories = target_fats * 9
    target_carbs = round(
        (target_calories - protein_calories - fat_calories) / 4, 1)

    return (round(target_calories, 1), target_protein,
            target_carbs, target_fats)

# ─────────────────────────────────────────────
# DEMO DATA POPULATION
# ─────────────────────────────────────────────
def populate_demo_data():
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM users WHERE is_demo=1")
    if c.fetchone()[0] > 0:
        conn.close()
        return

    # ── Create users ──
    # Raj: Muscle Gain — targets ~3161 kcal, 154g protein, 439g carbs, 88g fat
    cal, pro, carb, fat = calculate_targets(
        28, 70, 175, "Male", "Active", "Muscle Gain")
    c.execute("""
        INSERT INTO users
        (name, age, weight, height, gender, activity_level, goal,
         target_calories, target_protein, target_carbs, target_fats, is_demo)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,1)
    """, ("Raj", 28, 70, 175, "Male", "Active", "Muscle Gain",
          cal, pro, carb, fat))
    raj_id = c.lastrowid
    raj_user = {"target_calories": cal, "target_protein": pro,
                "target_carbs": carb, "target_fats": fat}

    # Priya: Manage Diabetes — targets ~1353 kcal, 82g protein, 138g carbs, 53g fat
    cal2, pro2, carb2, fat2 = calculate_targets(
        45, 68, 160, "Female", "Sedentary", "Manage Diabetes")
    c.execute("""
        INSERT INTO users
        (name, age, weight, height, gender, activity_level, goal,
         target_calories, target_protein, target_carbs, target_fats, is_demo)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,1)
    """, ("Priya", 45, 68, 160, "Female", "Sedentary", "Manage Diabetes",
          cal2, pro2, carb2, fat2))
    priya_id = c.lastrowid
    priya_user = {"target_calories": cal2, "target_protein": pro2,
                  "target_carbs": carb2, "target_fats": fat2}

    # ─────────────────────────────────────────────
    # RAJ — 14 days, Muscle Gain
    # Real pattern: skips meals when busy, weekends blow out on
    # carbs/fat, protein chronically inconsistent, weight barely
    # moving despite the surplus goal
    # Targets: ~3161 kcal | 154g P | 439g C | 88g F
    # ─────────────────────────────────────────────
    raj_14 = [
        # Day 0 — busy Monday, skipped dinner, protein way low
        ([("aloo paratha", 400, 9, 64, 14),
          ("masala chai", 60, 2, 8, 2)],
         [("plain rice", 390, 8, 84, 1),
          ("dal tadka", 174, 11, 29, 1)],
         []),
        # Day 1 — decent day, hit protein
        ([("banana shake", 320, 9, 58, 6),
          ("egg", 310, 26, 2, 22)],
         [("chicken biryani", 600, 43, 72, 16),
          ("dal tadka", 250, 16, 42, 2)],
         [("chicken curry", 380, 42, 12, 18),
          ("plain roti", 360, 10, 72, 4)]),
        # Day 2 — skipped breakfast, low overall
        ([],
         [("paneer curry", 360, 22, 12, 24),
          ("plain rice", 390, 8, 84, 1)],
         [("egg", 310, 26, 2, 22),
          ("plain roti", 240, 7, 48, 2),
          ("dal tadka", 174, 11, 29, 1)]),
        # Day 3 — good day, protein on target
        ([("masala dosa", 250, 6, 38, 8),
          ("egg", 310, 26, 2, 22),
          ("banana shake", 280, 8, 50, 5)],
         [("chicken curry", 450, 50, 14, 20),
          ("plain rice", 390, 8, 84, 1),
          ("plain roti", 240, 7, 48, 2)],
         [("paneer curry", 360, 22, 12, 24),
          ("moong dal", 208, 14, 36, 1),
          ("banana shake", 240, 7, 44, 5)]),
        # Day 4 — weekend, ate out, way over on calories, fat
        ([("aloo paratha", 480, 11, 76, 17),
          ("banana shake", 400, 11, 72, 8)],
         [("mutton biryani", 750, 48, 90, 22),
          ("dal makhani", 350, 16, 48, 12)],
         [("paneer tikka pizza", 680, 28, 84, 26),
          ("plain lassi", 250, 8, 42, 6)]),
        # Day 5 — Sunday hangover day, barely ate
        ([("plain idli", 174, 6, 33, 1),
          ("masala chai", 60, 2, 8, 2)],
         [("dal tadka", 174, 11, 29, 1),
          ("plain roti", 240, 7, 48, 2)],
         []),
        # Day 6 — back to it, decent
        ([("egg", 465, 39, 3, 33),
          ("banana shake", 320, 9, 58, 6)],
         [("chicken biryani", 600, 43, 72, 16),
          ("moong dal", 208, 14, 36, 1)],
         [("chicken curry", 380, 42, 12, 18),
          ("plain rice", 390, 8, 84, 1),
          ("plain roti", 240, 7, 48, 2)]),
        # Day 7 — strong day, best protein of two weeks
        ([("egg", 465, 39, 3, 33),
          ("banana shake", 320, 9, 58, 6),
          ("aloo paratha", 400, 9, 64, 14)],
         [("chicken curry", 450, 50, 14, 20),
          ("plain rice", 390, 8, 84, 1),
          ("plain roti", 360, 10, 72, 4)],
         [("chicken biryani", 500, 36, 60, 14),
          ("dal tadka", 250, 16, 42, 2)]),
        # Day 8 — rushed, skipped protein sources
        ([("masala chai", 60, 2, 8, 2),
          ("plain idli", 250, 9, 48, 2)],
         [("vegetable biryani", 360, 8, 70, 8),
          ("plain roti", 240, 7, 48, 2)],
         [("paneer curry", 280, 17, 8, 18),
          ("plain rice", 195, 4, 42, 1)]),
        # Day 9 — decent, close to target
        ([("banana shake", 320, 9, 58, 6),
          ("egg", 310, 26, 2, 22)],
         [("chicken biryani", 600, 43, 72, 16),
          ("dal tadka", 250, 16, 42, 2)],
         [("chicken curry", 380, 42, 12, 18),
          ("plain rice", 390, 8, 84, 1),
          ("plain roti", 240, 7, 48, 2)]),
        # Day 10 — weekend blowout again (carbs+fat over, protein ok)
        ([("aloo paratha", 560, 13, 90, 20),
          ("banana shake", 400, 11, 72, 8)],
         [("mutton biryani", 750, 48, 90, 22),
          ("dal makhani", 350, 16, 48, 12)],
         [("paneer tikka pizza", 680, 28, 84, 26),
          ("mango shake", 360, 7, 76, 6)]),
        # Day 11 — skipped lunch, low intake
        ([("egg", 310, 26, 2, 22),
          ("masala chai", 60, 2, 8, 2)],
         [],
         [("plain rice", 390, 8, 84, 1),
          ("dal tadka", 350, 22, 58, 3),
          ("plain roti", 240, 7, 48, 2)]),
        # Day 12 — good recovery day
        ([("egg", 465, 39, 3, 33),
          ("banana shake", 320, 9, 58, 6)],
         [("chicken curry", 450, 50, 14, 20),
          ("plain rice", 390, 8, 84, 1),
          ("plain roti", 240, 7, 48, 2)],
         [("paneer curry", 360, 22, 12, 24),
          ("moong dal", 208, 14, 36, 1),
          ("banana shake", 240, 7, 44, 5)]),
        # Day 13 (today) — morning + lunch logged, dinner pending
        ([("banana shake", 320, 9, 58, 6),
          ("egg", 310, 26, 2, 22)],
         [("chicken biryani", 500, 36, 60, 14),
          ("dal tadka", 174, 11, 29, 1)],
         []),
    ]

    # Energy: dips after skipped/low days, peaks after strong days
    raj_energy = [2, 4, 2, 4, 3, 1, 3, 5, 2, 4, 3, 2, 4, 3]

    # Weight barely moving — frustrating plateau for muscle gain
    raj_weights = [
        (13, 70.2), (10, 70.1), (7, 70.3),
        (4, 70.4), (1, 70.6)
    ]

    now_str = datetime.now().isoformat()

    # ── Insert Raj's meals + daily logs ──
    for i, day_meals in enumerate(raj_14):
        meal_date = (date.today() - timedelta(days=13 - i)).isoformat()
        base_time = datetime.now().replace(
            hour=7, minute=30, second=0, microsecond=0)
        meal_times = [base_time,
                      base_time + timedelta(hours=5),
                      base_time + timedelta(hours=11)]
        for mn, group in enumerate(day_meals, 1):
            if not group:
                continue
            t = meal_times[mn - 1].isoformat()
            for meal in group:
                c.execute("""
                    INSERT INTO meals
                    (user_id, food_name, calories, protein, carbs, fats,
                     meal_date, logged_at, meal_number)
                    VALUES (?,?,?,?,?,?,?,?,?)
                """, (raj_id, meal[0], meal[1], meal[2],
                      meal[3], meal[4], meal_date, t, mn))
        c.execute("""
            SELECT SUM(calories), SUM(protein), SUM(carbs), SUM(fats), COUNT(*)
            FROM meals WHERE user_id=? AND meal_date=?
        """, (raj_id, meal_date))
        row = c.fetchone()
        tot_cal = row[0] or 0; tot_pro = row[1] or 0
        tot_carb = row[2] or 0; tot_fat = row[3] or 0
        adherence = round((tot_cal / cal) * 100, 1)
        c.execute("""
            INSERT OR REPLACE INTO daily_logs
            (user_id, log_date, total_calories, total_protein, total_carbs,
             total_fats, meals_count, calorie_target, protein_target,
             carbs_target, fats_target, calorie_adherence_pct, energy_score)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (raj_id, meal_date, tot_cal, tot_pro, tot_carb, tot_fat, 3,
              cal, pro, carb, fat, adherence, raj_energy[i]))

    # ── Raj weight logs ──
    for days_ago, w in raj_weights:
        wdate = (date.today() - timedelta(days=days_ago)).isoformat()
        c.execute("""
            INSERT INTO weight_logs (user_id, log_date, weight_kg, note, logged_at)
            VALUES (?,?,?,?,?)
        """, (raj_id, wdate, w, "morning", now_str))

    # ─────────────────────────────────────────────
    # PRIYA — 14 days, Manage Diabetes
    # Real pattern: tries hard but regular sugar slips (juice, lassi,
    # sweets), carbs chronically over, protein always low,
    # energy crashes correlate with high-sugar days, weight creeping up
    # Targets: ~1353 kcal | 82g P | 138g C | 53g F
    # ─────────────────────────────────────────────
    priya_14 = [
        # Day 0 — slip: juice + extra paratha + lassi, clearly over
        ([("plain idli", 174, 6, 33, 1),
          ("apple juice", 100, 0.2, 26, 0.4),
          ("masala chai", 60, 2, 9, 2)],
         [("plain rice", 390, 8, 84, 1),
          ("aloo paratha", 320, 7, 52, 11)],
         [("aloo paratha", 320, 7, 52, 11),
          ("plain lassi", 180, 6, 28, 4),
          ("orange juice", 110, 1, 26, 0.4)]),
        # Day 1 — controlled, on target
        ([("plain idli", 174, 6, 33, 1),
          ("masala chai", 60, 2, 9, 2)],
         [("moong dal", 208, 14, 36, 1),
          ("multigrain roti", 200, 7, 38, 3),
          ("paneer curry", 200, 12, 6, 13)],
         [("dal tadka", 200, 13, 34, 2),
          ("plain roti", 160, 5, 32, 1)]),
        # Day 2 — slip: mango lassi + double rice + biryani, way over
        ([("rava idli", 200, 6, 38, 3),
          ("mango lassi", 280, 7, 52, 6)],
         [("plain rice", 390, 8, 84, 1),
          ("vegetable biryani", 280, 7, 54, 6)],
         [("plain rice", 390, 8, 84, 1),
          ("sweet lassi", 250, 7, 46, 5)]),
        # Day 3 — controlled, good day
        ([("oats idli", 180, 7, 32, 3),
          ("masala chai", 40, 1, 6, 1)],
         [("chana dal", 220, 14, 36, 3),
          ("multigrain roti", 200, 7, 38, 3),
          ("paneer curry", 200, 12, 6, 13)],
         [("moong dal", 208, 14, 36, 1),
          ("plain roti", 120, 3, 24, 1)]),
        # Day 4 — slip: sugarcane + heavy lunch + paratha dinner
        ([("plain idli", 174, 6, 33, 1),
          ("sugarcane juice", 160, 0.4, 40, 0.2),
          ("masala chai", 60, 2, 9, 2)],
         [("plain rice", 390, 8, 84, 1),
          ("aloo paratha", 400, 9, 64, 14)],
         [("aloo paratha", 320, 7, 52, 11),
          ("dal makhani", 250, 13, 34, 8)]),
        # Day 5 — controlled, slightly under but clean
        ([("plain idli", 116, 4, 22, 1),
          ("masala chai", 40, 1, 6, 1)],
         [("moong dal", 208, 14, 36, 1),
          ("multigrain roti", 160, 5, 30, 2),
          ("paneer curry", 200, 12, 6, 13)],
         [("dal tadka", 170, 11, 28, 1),
          ("plain roti", 120, 3, 24, 1)]),
        # Day 6 — slip: OJ + rice twice + biryani, clearly over
        ([("rava idli", 200, 6, 38, 3),
          ("orange juice", 110, 1.4, 26, 0.4)],
         [("plain rice", 390, 8, 84, 1),
          ("dal makhani", 250, 13, 34, 8)],
         [("plain rice", 390, 8, 84, 1),
          ("vegetable biryani", 280, 7, 54, 6)]),
        # Day 7 — best day, clean and on target
        ([("oats idli", 180, 7, 32, 3),
          ("masala chai", 40, 1, 6, 1)],
         [("chana dal", 220, 14, 36, 3),
          ("paneer curry", 280, 17, 8, 18),
          ("multigrain roti", 160, 5, 30, 2)],
         [("moong dal", 208, 14, 36, 1),
          ("plain roti", 120, 3, 24, 1),
          ("masala chai", 40, 1, 6, 1)]),
        # Day 8 — slip: sweet lassi + paratha + extra rice
        ([("plain idli", 174, 6, 33, 1),
          ("sweet lassi", 300, 8, 56, 6),
          ("masala chai", 60, 2, 9, 2)],
         [("plain rice", 390, 8, 84, 1),
          ("aloo paratha", 320, 7, 52, 11)],
         [("plain rice", 390, 8, 84, 1),
          ("dal makhani", 200, 10, 28, 6)]),
        # Day 9 — controlled, on target
        ([("plain idli", 174, 6, 33, 1),
          ("masala chai", 40, 1, 6, 1)],
         [("dal tadka", 250, 16, 42, 2),
          ("multigrain roti", 200, 7, 38, 3),
          ("paneer curry", 200, 12, 6, 13)],
         [("moong dal", 140, 10, 24, 1),
          ("plain roti", 120, 3, 24, 1)]),
        # Day 10 — slip: event blowout, mango shake + biryani + sweet lassi
        ([("plain idli", 174, 6, 33, 1),
          ("mango shake", 360, 7, 76, 6)],
         [("plain rice", 390, 8, 84, 1),
          ("dal makhani", 350, 16, 48, 12)],
         [("aloo paratha", 400, 9, 64, 14),
          ("sweet lassi", 250, 7, 46, 5)]),
        # Day 11 — recovery, very light (under)
        ([("plain idli", 116, 4, 22, 1),
          ("masala chai", 40, 1, 6, 1)],
         [("moong dal", 208, 14, 36, 1),
          ("plain roti", 160, 5, 32, 1)],
         [("dal tadka", 170, 11, 28, 1),
          ("plain roti", 120, 3, 24, 1)]),
        # Day 12 — controlled, on target
        ([("rava idli", 200, 6, 38, 3),
          ("masala chai", 40, 1, 6, 1)],
         [("chana dal", 220, 14, 36, 3),
          ("paneer curry", 200, 12, 6, 13),
          ("multigrain roti", 160, 5, 30, 2)],
         [("moong dal", 208, 14, 36, 1),
          ("plain roti", 120, 3, 24, 1)]),
        # Day 13 (today) — breakfast + lunch, dinner pending (under)
        ([("plain idli", 174, 6, 33, 1),
          ("masala chai", 40, 1, 6, 1)],
         [("chana dal", 220, 14, 36, 3),
          ("multigrain roti", 200, 7, 38, 3)],
         []),
    ]

    # Energy: high on clean/controlled days, low on slip/sugar days
    # D0 slip→2, D1 clean→4, D2 slip→2, D3 clean→4, D4 slip→2,
    # D5 light clean→3, D6 slip→2, D7 best→5, D8 slip→2, D9 clean→4,
    # D10 blowout→1, D11 light recovery→3, D12 clean→4, D13 partial→3
    priya_energy = [2, 4, 2, 4, 2, 3, 2, 5, 2, 4, 1, 3, 4, 3]

    # Weight creeping up slightly — the carb slippage is showing
    priya_weights = [
        (13, 67.8), (10, 68.0), (7, 68.2),
        (4, 68.1), (1, 68.4)
    ]

    for i, day_meals in enumerate(priya_14):
        meal_date = (date.today() - timedelta(days=13 - i)).isoformat()
        base_time = datetime.now().replace(
            hour=8, minute=0, second=0, microsecond=0)
        meal_times = [base_time,
                      base_time + timedelta(hours=4, minutes=30),
                      base_time + timedelta(hours=10)]
        for mn, group in enumerate(day_meals, 1):
            if not group:
                continue
            t = meal_times[mn - 1].isoformat()
            for meal in group:
                c.execute("""
                    INSERT INTO meals
                    (user_id, food_name, calories, protein, carbs, fats,
                     meal_date, logged_at, meal_number)
                    VALUES (?,?,?,?,?,?,?,?,?)
                """, (priya_id, meal[0], meal[1], meal[2],
                      meal[3], meal[4], meal_date, t, mn))
        # upsert daily log
        c.execute("""
            SELECT SUM(calories), SUM(protein), SUM(carbs), SUM(fats), COUNT(*)
            FROM meals WHERE user_id=? AND meal_date=?
        """, (priya_id, meal_date))
        row = c.fetchone()
        tot_cal = row[0] or 0; tot_pro = row[1] or 0
        tot_carb = row[2] or 0; tot_fat = row[3] or 0
        adherence = round((tot_cal / cal2) * 100, 1)
        c.execute("""
            INSERT OR REPLACE INTO daily_logs
            (user_id, log_date, total_calories, total_protein, total_carbs,
             total_fats, meals_count, calorie_target, protein_target,
             carbs_target, fats_target, calorie_adherence_pct, energy_score)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (priya_id, meal_date, tot_cal, tot_pro, tot_carb, tot_fat, 3,
              cal2, pro2, carb2, fat2, adherence, priya_energy[i]))

    # Priya weight logs
    for days_ago, w in priya_weights:
        wdate = (date.today() - timedelta(days=days_ago)).isoformat()
        c.execute("""
            INSERT INTO weight_logs (user_id, log_date, weight_kg, note, logged_at)
            VALUES (?,?,?,?,?)
        """, (priya_id, wdate, w, "morning", now_str))

    conn.commit()
    conn.close()

# ─────────────────────────────────────────────
# DATABASE HELPERS
# ─────────────────────────────────────────────

def get_all_users():
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM users ORDER BY is_demo DESC, name")
    users = [dict(row) for row in c.fetchall()]
    conn.close()
    return users

def get_user(user_id):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE id=?", (user_id,))
    user = c.fetchone()
    conn.close()
    return dict(user) if user else None

def create_user(name, age, weight, height, gender,
                activity_level, goal):
    cal, pro, carb, fat = calculate_targets(
        age, weight, height, gender, activity_level, goal)
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        INSERT INTO users
        (name, age, weight, height, gender, activity_level, goal,
         target_calories, target_protein, target_carbs, target_fats, is_demo)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,0)
    """, (name, age, weight, height, gender, activity_level, goal,
          cal, pro, carb, fat))
    conn.commit()
    user_id = c.lastrowid
    conn.close()
    return user_id

def upsert_daily_log(conn, user_id, log_date, user):
    """Recompute and upsert daily_logs for a given user+date."""
    c = conn.cursor()
    c.execute("""
        SELECT SUM(calories), SUM(protein), SUM(carbs), SUM(fats),
               COUNT(DISTINCT meal_number)
        FROM meals WHERE user_id=? AND meal_date=?
    """, (user_id, log_date))
    row = c.fetchone()
    tot_cal  = row[0] or 0
    tot_pro  = row[1] or 0
    tot_carb = row[2] or 0
    tot_fat  = row[3] or 0
    meals_ct = row[4] or 0
    t_cal    = user["target_calories"] or 1
    adherence = round((tot_cal / t_cal) * 100, 1)

    c.execute("""
        INSERT INTO daily_logs
        (user_id, log_date, total_calories, total_protein,
         total_carbs, total_fats, meals_count,
         calorie_target, protein_target, carbs_target, fats_target,
         calorie_adherence_pct)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(user_id, log_date) DO UPDATE SET
            total_calories=excluded.total_calories,
            total_protein=excluded.total_protein,
            total_carbs=excluded.total_carbs,
            total_fats=excluded.total_fats,
            meals_count=excluded.meals_count,
            calorie_target=excluded.calorie_target,
            protein_target=excluded.protein_target,
            carbs_target=excluded.carbs_target,
            fats_target=excluded.fats_target,
            calorie_adherence_pct=excluded.calorie_adherence_pct
    """, (user_id, log_date, tot_cal, tot_pro, tot_carb, tot_fat,
          meals_ct, user["target_calories"], user["target_protein"],
          user["target_carbs"], user["target_fats"], adherence))

def log_meals_to_db(user_id, items, user):
    conn = get_db()
    c = conn.cursor()
    today = date.today().isoformat()
    now = datetime.now().isoformat()

    # Get next meal_number for today
    c.execute("""
        SELECT COALESCE(MAX(meal_number), 0) FROM meals
        WHERE user_id=? AND meal_date=?
    """, (user_id, today))
    next_meal_num = (c.fetchone()[0] or 0) + 1

    for item in items:
        c.execute("""
            INSERT INTO meals
            (user_id, food_name, calories, protein, carbs, fats,
             meal_date, logged_at, meal_number)
            VALUES (?,?,?,?,?,?,?,?,?)
        """, (user_id, item["food"],
              item["calories"], item["protein"],
              item["carbs"], item["fats"],
              today, now, next_meal_num))

    upsert_daily_log(conn, user_id, today, user)
    conn.commit()
    conn.close()

def log_energy_score(user_id, score, log_date=None):
    if log_date is None:
        log_date = date.today().isoformat()
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        UPDATE daily_logs SET energy_score=?
        WHERE user_id=? AND log_date=?
    """, (score, user_id, log_date))
    conn.commit()
    conn.close()

def log_weight(user_id, weight_kg, note=""):
    conn = get_db()
    c = conn.cursor()
    today = date.today().isoformat()
    now = datetime.now().isoformat()
    c.execute("""
        INSERT INTO weight_logs (user_id, log_date, weight_kg, note, logged_at)
        VALUES (?,?,?,?,?)
    """, (user_id, today, weight_kg, note, now))
    conn.commit()
    conn.close()

def get_today_meals(user_id):
    conn = get_db()
    c = conn.cursor()
    today = date.today().isoformat()
    c.execute("""
        SELECT * FROM meals
        WHERE user_id=? AND meal_date=?
        ORDER BY meal_number, logged_at
    """, (user_id, today))
    meals = [dict(row) for row in c.fetchall()]
    conn.close()
    return meals

def get_week_daily_logs(user_id, offset=0):
    """Return daily_logs for the 7 days of the week at given offset."""
    conn = get_db()
    c = conn.cursor()
    dates = get_week_dates(offset)
    week_start = dates[0]
    week_end   = dates[6]
    c.execute("""
        SELECT * FROM daily_logs
        WHERE user_id=? AND log_date>=? AND log_date<=?
        ORDER BY log_date
    """, (user_id, week_start, week_end))
    rows = [dict(row) for row in c.fetchall()]
    conn.close()
    return rows

def get_week_summary(user_id):
    """Legacy helper — still used by AI coach."""
    conn = get_db()
    c = conn.cursor()
    week_ago = (date.today() - timedelta(days=6)).isoformat()
    c.execute("""
        SELECT meal_date,
               SUM(calories) as cal,
               SUM(protein) as pro,
               SUM(carbs) as carb,
               SUM(fats) as fat
        FROM meals
        WHERE user_id=? AND meal_date>=?
        GROUP BY meal_date
        ORDER BY meal_date
    """, (user_id, week_ago))
    rows = [dict(row) for row in c.fetchall()]
    conn.close()
    return rows

def get_meals_for_date(user_id, meal_date):
    """Return meals grouped by meal_number for a given date."""
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        SELECT * FROM meals
        WHERE user_id=? AND meal_date=?
        ORDER BY meal_number, logged_at, id
    """, (user_id, meal_date))
    meals = [dict(row) for row in c.fetchall()]
    conn.close()
    # Group by meal_number
    groups = {}
    for m in meals:
        mn = m["meal_number"] or 1
        if mn not in groups:
            groups[mn] = []
        groups[mn].append(m)
    return groups

def get_daily_log(user_id, log_date):
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        SELECT * FROM daily_logs
        WHERE user_id=? AND log_date=?
    """, (user_id, log_date))
    row = c.fetchone()
    conn.close()
    return dict(row) if row else None

def get_weight_history(user_id, weeks=2):
    conn = get_db()
    c = conn.cursor()
    since = (date.today() - timedelta(weeks=weeks)).isoformat()
    c.execute("""
        SELECT log_date, weight_kg FROM weight_logs
        WHERE user_id=? AND log_date>=?
        ORDER BY log_date
    """, (user_id, since))
    rows = [dict(row) for row in c.fetchall()]
    conn.close()
    return rows

def get_latest_weight(user_id):
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        SELECT weight_kg, log_date FROM weight_logs
        WHERE user_id=? ORDER BY log_date DESC, id DESC LIMIT 1
    """, (user_id,))
    row = c.fetchone()
    conn.close()
    return dict(row) if row else None

def get_frequent_foods(user_id, limit=5):
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        SELECT food_name, COUNT(*) as count,
               AVG(protein) as avg_protein,
               AVG(calories) as avg_calories
        FROM meals WHERE user_id=?
        GROUP BY food_name
        ORDER BY count DESC LIMIT ?
    """, (user_id, limit))
    foods = [dict(row) for row in c.fetchall()]
    conn.close()
    return foods

def get_available_dates(user_id):
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        SELECT DISTINCT meal_date FROM meals
        WHERE user_id=? ORDER BY meal_date DESC
    """, (user_id,))
    dates = [row[0] for row in c.fetchall()]
    conn.close()
    return dates

def get_energy_history(user_id, days=14):
    """Return daily_logs with energy scores for last N days."""
    conn = get_db()
    c = conn.cursor()
    since = (date.today() - timedelta(days=days-1)).isoformat()
    c.execute("""
        SELECT log_date, energy_score, calorie_adherence_pct,
               total_protein, protein_target
        FROM daily_logs
        WHERE user_id=? AND log_date>=?
        ORDER BY log_date
    """, (user_id, since))
    rows = [dict(row) for row in c.fetchall()]
    conn.close()
    return rows

# ─────────────────────────────────────────────
# GOAL BASED SUGGESTIONS
# ─────────────────────────────────────────────
def get_goal_suggestions(user, today_meals, week_summary):
    goal = user["goal"]
    target_cal = user["target_calories"]
    target_pro = user["target_protein"]
    target_carb = user["target_carbs"]

    today_cal = sum(m["calories"] for m in today_meals)
    today_pro = sum(m["protein"] for m in today_meals)
    today_carb = sum(m["carbs"] for m in today_meals)
    today_fat = sum(m["fats"] for m in today_meals)

    if week_summary:
        avg_pro = sum(d["pro"] for d in week_summary) / len(week_summary)
        avg_cal = sum(d["cal"] for d in week_summary) / len(week_summary)
    else:
        avg_pro = today_pro
        avg_cal = today_cal

    suggestions = []

    if goal == "Muscle Gain":
        pro_gap = target_pro - today_pro
        if pro_gap > 20:
            suggestions.append({
                "type": "warning",
                "message": (f"You need {pro_gap:.0f}g more protein today. "
                            f"Add eggs, paneer, or dal to your next meal.")
            })
        if avg_pro < target_pro * 0.8:
            suggestions.append({
                "type": "warning",
                "message": (f"Weekly avg protein is {avg_pro:.0f}g vs "
                            f"target {target_pro:.0f}g. "
                            f"Consistently low protein will slow muscle gain.")
            })
        if today_cal > target_cal * 1.1:
            suggestions.append({
                "type": "info",
                "message": ("Calories slightly above target. "
                            "Ensure excess comes from protein not carbs.")
            })
        if today_pro >= target_pro * 0.9:
            suggestions.append({
                "type": "success",
                "message": ("Great protein intake today! "
                            "Keep it up for optimal muscle recovery.")
            })

    elif goal == "Weight Loss":
        cal_remaining = target_cal - today_cal
        if today_cal > target_cal:
            suggestions.append({
                "type": "warning",
                "message": (f"Exceeded calorie target by "
                            f"{today_cal - target_cal:.0f} kcal. "
                            f"Skip evening snacks today.")
            })
        elif cal_remaining < 300:
            suggestions.append({
                "type": "info",
                "message": (f"Only {cal_remaining:.0f} kcal remaining. "
                            f"Choose a light meal if hungry.")
            })
        if today_carb > target_carb * 1.2:
            suggestions.append({
                "type": "warning",
                "message": ("High carb intake detected. "
                            "Replace rice with dal or salad at next meal.")
            })
        if today_pro < target_pro * 0.7:
            suggestions.append({
                "type": "info",
                "message": ("Protein is low. Higher protein helps with "
                            "satiety and prevents muscle loss.")
            })
        if today_cal <= target_cal * 0.9 and today_pro >= target_pro * 0.8:
            suggestions.append({
                "type": "success",
                "message": ("Excellent day so far! "
                            "Calories and protein both on track.")
            })

    elif goal == "Manage Diabetes":
        high_sugar_foods = [
            "juice", "shake", "lassi", "sweet", "sugar",
            "halwa", "kheer", "mithai", "gulab jamun",
            "rasgulla", "jalebi"
        ]
        risky_meals = [m["food_name"] for m in today_meals
                       if any(s in m["food_name"].lower()
                              for s in high_sugar_foods)]
        if risky_meals:
            suggestions.append({
                "type": "warning",
                "message": (f"High sugar items detected: "
                            f"{', '.join(risky_meals)}. "
                            f"Monitor blood sugar levels.")
            })
        if today_carb > target_carb:
            suggestions.append({
                "type": "warning",
                "message": (f"Carb intake {today_carb:.0f}g exceeds "
                            f"diabetic target of {target_carb:.0f}g. "
                            f"Choose lower GI foods next meal.")
            })
        if today_pro < target_pro * 0.8:
            suggestions.append({
                "type": "info",
                "message": ("Include more protein — it helps stabilise "
                            "blood sugar levels.")
            })
        if today_carb <= target_carb and not risky_meals:
            suggestions.append({
                "type": "success",
                "message": ("Blood sugar friendly day! "
                            "Carbs and sugar intake well controlled.")
            })

    frequent = get_frequent_foods(user["id"], limit=3)
    if frequent and goal == "Muscle Gain":
        high_pro = [f for f in frequent if f["avg_protein"] > 8]
        if high_pro:
            suggestions.append({
                "type": "info",
                "message": (f"You frequently eat "
                            f"{high_pro[0]['food_name']} — "
                            f"a good protein source. "
                            f"Consider adding it today.")
            })

    if not suggestions:
        suggestions.append({
            "type": "success",
            "message": "Everything looks balanced today. Keep it up!"
        })

    return suggestions

# ─────────────────────────────────────────────
# WEEKLY COACH SUGGESTIONS (dashboard col 3)
# ─────────────────────────────────────────────
def get_weekly_suggestions(user, daily_logs_list):
    """
    Suggestions based purely on the 7-day daily_logs data.
    Never references today's meals — always talks in weekly terms.
    """
    goal = user["goal"]
    target_cal = user["target_calories"]
    target_pro = user["target_protein"]
    target_carb = user["target_carbs"]

    logged_days = [d for d in daily_logs_list
                   if (d.get("total_calories") or 0) > 0]
    n = len(logged_days)

    suggestions = []

    if n == 0:
        suggestions.append({
            "type": "info",
            "message": "No meals logged this week yet. Start logging to get weekly insights."
        })
        return suggestions

    avg_cal  = sum(d["total_calories"] for d in logged_days) / n
    avg_pro  = sum(d["total_protein"]  for d in logged_days) / n
    avg_carb = sum(d.get("total_carbs") or 0 for d in logged_days) / n
    avg_fat  = sum(d.get("total_fats")  or 0 for d in logged_days) / n

    days_on_target = sum(
        1 for d in logged_days
        if 85 <= (d.get("calorie_adherence_pct") or 0) <= 110)
    days_over = sum(
        1 for d in logged_days
        if (d.get("calorie_adherence_pct") or 0) > 110)
    days_under = sum(
        1 for d in logged_days
        if (d.get("calorie_adherence_pct") or 0) < 85)

    pro_hit_days = sum(
        1 for d in logged_days
        if (d.get("total_protein") or 0) >= target_pro * 0.8)

    energy_scores = [d["energy_score"] for d in logged_days
                     if d.get("energy_score") is not None]
    avg_energy = sum(energy_scores) / len(energy_scores) if energy_scores else None

    if goal == "Muscle Gain":
        # Protein trend
        if avg_pro < target_pro * 0.8:
            gap = target_pro - avg_pro
            suggestions.append({
                "type": "warning",
                "message": (f"Weekly avg protein is {avg_pro:.0f}g — "
                            f"{gap:.0f}g below your {target_pro:.0f}g target. "
                            f"Consistently low protein will stall muscle gain. "
                            f"Aim to add eggs, paneer, or chicken to most meals.")
            })
        elif pro_hit_days >= 5:
            suggestions.append({
                "type": "success",
                "message": (f"Excellent protein consistency — hit ≥80% of target "
                            f"on {pro_hit_days}/{n} logged days this week. "
                            f"Your muscles are getting what they need.")
            })
        else:
            suggestions.append({
                "type": "info",
                "message": (f"Protein on target {pro_hit_days}/{n} days this week. "
                            f"Try to be consistent daily rather than catching up on some days.")
            })

        # Calorie surplus check
        if avg_cal > target_cal * 1.15:
            suggestions.append({
                "type": "info",
                "message": (f"Weekly avg calories are {avg_cal:.0f} kcal — "
                            f"above your {target_cal:.0f} target. "
                            f"A slight surplus is fine for muscle gain, "
                            f"but ensure excess is protein-driven, not carbs.")
            })
        elif avg_cal < target_cal * 0.85:
            suggestions.append({
                "type": "warning",
                "message": (f"Weekly avg calories ({avg_cal:.0f} kcal) are "
                            f"below your target. Under-eating limits muscle growth "
                            f"even when protein is sufficient.")
            })

    elif goal == "Weight Loss":
        # Calorie adherence
        if days_on_target >= 5:
            suggestions.append({
                "type": "success",
                "message": (f"Strong week — calorie goal hit on {days_on_target}/{n} "
                            f"logged days. Consistency like this drives real results.")
            })
        elif days_over >= 3:
            excess = avg_cal - target_cal
            suggestions.append({
                "type": "warning",
                "message": (f"Calories exceeded target on {days_over}/{n} days this week "
                            f"(avg {excess:.0f} kcal over). "
                            f"Identify which meals are pushing you over and swap in "
                            f"lighter options.")
            })
        else:
            suggestions.append({
                "type": "info",
                "message": (f"Calorie goal hit on {days_on_target}/{n} days. "
                            f"Aim for at least 5 consistent days next week.")
            })

        # Protein adequacy for muscle preservation
        if avg_pro < target_pro * 0.75:
            suggestions.append({
                "type": "warning",
                "message": (f"Weekly avg protein ({avg_pro:.0f}g) is quite low. "
                            f"Adequate protein during weight loss prevents muscle loss "
                            f"and keeps you fuller longer.")
            })

        # Carb pattern
        if avg_carb > target_carb * 1.2:
            suggestions.append({
                "type": "info",
                "message": (f"Weekly avg carbs ({avg_carb:.0f}g) are running high. "
                            f"Replacing some rice or roti with dal or salad a few "
                            f"days a week can help hit your target.")
            })

    elif goal == "Manage Diabetes":
        # Carb consistency
        carb_ok_days = sum(
            1 for d in logged_days
            if (d.get("total_carbs") or 0) <= target_carb)
        if carb_ok_days >= 5:
            suggestions.append({
                "type": "success",
                "message": (f"Good carb control this week — "
                            f"within target on {carb_ok_days}/{n} logged days. "
                            f"Consistent carb management is key for blood sugar stability.")
            })
        else:
            over_carb_days = n - carb_ok_days
            suggestions.append({
                "type": "warning",
                "message": (f"Carbs exceeded target on {over_carb_days}/{n} days this week "
                            f"(avg {avg_carb:.0f}g vs {target_carb:.0f}g target). "
                            f"Prioritise low-GI foods like dal, vegetables, and "
                            f"multigrain roti instead of white rice or maida.")
            })

        # Protein for blood sugar stability
        if avg_pro < target_pro * 0.8:
            suggestions.append({
                "type": "info",
                "message": (f"Weekly avg protein ({avg_pro:.0f}g) is below target. "
                            f"Including protein in every meal helps slow glucose "
                            f"absorption and stabilise blood sugar.")
            })
        elif pro_hit_days >= 4:
            suggestions.append({
                "type": "success",
                "message": (f"Protein goal met on {pro_hit_days}/{n} days — "
                            f"great for blood sugar regulation. Keep it up.")
            })

    else:  # Maintenance
        if days_on_target >= 5:
            suggestions.append({
                "type": "success",
                "message": (f"Well-balanced week — on target {days_on_target}/{n} days. "
                            f"Avg {avg_cal:.0f} kcal/day vs your {target_cal:.0f} target.")
            })
        else:
            suggestions.append({
                "type": "info",
                "message": (f"Avg {avg_cal:.0f} kcal/day this week vs "
                            f"{target_cal:.0f} target. "
                            f"Try to stay within ±10% most days.")
            })

    # Energy vs nutrition correlation (cross-goal)
    if avg_energy is not None and len(energy_scores) >= 3:
        if avg_energy <= 2.5:
            suggestions.append({
                "type": "warning",
                "message": (f"Average energy score this week is low "
                            f"({avg_energy:.1f}/5). "
                            f"Check if you're eating enough and hitting protein targets.")
            })
        elif avg_energy >= 4.0:
            suggestions.append({
                "type": "success",
                "message": (f"High average energy ({avg_energy:.1f}/5) this week — "
                            f"your nutrition is fuelling you well.")
            })

    # Logging consistency nudge
    if n < 4:
        suggestions.append({
            "type": "info",
            "message": (f"Only {n} days logged this week. "
                        f"More consistent logging gives better insights and "
                        f"keeps you accountable.")
        })

    if not suggestions:
        suggestions.append({
            "type": "success",
            "message": "Solid week overall. Keep up the consistency!"
        })

    return suggestions

# ─────────────────────────────────────────────
# GEMINI AI COACH — deep personalised analysis
# ─────────────────────────────────────────────
def get_gemini_coach_suggestions(user, today_meals, daily_logs_list,
                                  week_summary, frequent_foods):
    """
    Call Gemini 2.5 Flash with full user context to get 3 specific,
    actionable coaching suggestions. Falls back to rule-based if API fails.
    """
    try:
        # Build a rich context string
        goal = user["goal"]
        t_cal = user["target_calories"]
        t_pro = user["target_protein"]
        t_carb = user["target_carbs"]
        t_fat = user["target_fats"]

        today_cal = sum(m["calories"] for m in today_meals)
        today_pro = sum(m["protein"] for m in today_meals)
        today_carb = sum(m["carbs"] for m in today_meals)
        today_fat = sum(m["fats"] for m in today_meals)
        today_foods = [m["food_name"] for m in today_meals]

        # Weekly stats
        logged_days = [d for d in daily_logs_list
                       if (d.get("total_calories") or 0) > 0]
        n = len(logged_days)
        avg_cal = sum(d["total_calories"] for d in logged_days) / n if n else 0
        avg_pro = sum(d["total_protein"] for d in logged_days) / n if n else 0
        days_on_target = sum(
            1 for d in logged_days
            if 85 <= (d.get("calorie_adherence_pct") or 0) <= 115)
        energy_scores = [d["energy_score"] for d in logged_days
                         if d.get("energy_score") is not None]
        avg_energy = sum(energy_scores) / len(energy_scores) \
            if energy_scores else None

        freq_str = ", ".join(
            f"{f['food_name']} (×{f['count']})" for f in frequent_foods[:5]
        ) if frequent_foods else "not enough data"

        week_days_str = ""
        for d in daily_logs_list:
            ld = d.get("log_date", "")[-5:]
            cal_d = d.get("total_calories") or 0
            pro_d = d.get("total_protein") or 0
            adh_d = d.get("calorie_adherence_pct") or 0
            e_d = d.get("energy_score")
            e_str = f"{e_d}/5" if e_d else "not logged"
            week_days_str += (f"  {ld}: {cal_d:.0f} kcal "
                              f"({adh_d:.0f}% target), {pro_d:.0f}g protein, "
                              f"energy {e_str}\n")

        prompt = f"""You are a concise nutrition coach. Analyse this user's data and give 3 short, specific suggestions.

USER: {user['name']} | Goal: {goal} | Targets: {t_cal:.0f} kcal, {t_pro:.0f}g protein
TODAY: {today_cal:.0f} kcal consumed, {today_pro:.0f}g protein | Foods: {', '.join(today_foods) if today_foods else 'nothing yet'}
THIS WEEK ({n} days): avg {avg_cal:.0f} kcal/day, avg {avg_pro:.0f}g protein/day, {days_on_target}/{n} days on target{f', avg energy {avg_energy:.1f}/5' if avg_energy else ''}
HABITS (most logged): {freq_str}

Rules for each suggestion:
- Max 2 sentences. Be direct. Use specific numbers from their data.
- Cover different angles: today's gap, a weekly pattern, one habit to change.
- Classify: "warning" = something to fix, "success" = praise something real, "info" = useful tip.

Return ONLY JSON, no extra text:
[
  {{"type": "warning|success|info", "message": "..."}},
  {{"type": "warning|success|info", "message": "..."}},
  {{"type": "warning|success|info", "message": "..."}}
]"""

        model = GenerativeModel("gemini-2.5-flash")
        response = model.generate_content([prompt])
        text = response.text.strip()
        text = text.replace("```json", "").replace("```", "").strip()
        suggestions = json.loads(text)
        # Validate structure
        if (isinstance(suggestions, list) and len(suggestions) >= 3
                and all("type" in s and "message" in s
                        for s in suggestions)):
            return suggestions[:3]
    except Exception:
        pass

    # Fallback to rule-based if Gemini fails
    return get_goal_suggestions(user, today_meals, week_summary)


# ─────────────────────────────────────────────
# FOOD DETECTION
# ─────────────────────────────────────────────
def identify_food(image_file):
    try:
        model = GenerativeModel("gemini-2.5-flash")
        image_file.seek(0)
        content = image_file.read()
        image_part = Part.from_data(content, mime_type="image/jpeg")

        max_retries = 3
        for attempt in range(max_retries):
            try:
                response = model.generate_content([
                    image_part,
                    "List the DISTINCT food items visible in this image. "
                    "STRICT RULES: "
                    "1. Each unique food appears EXACTLY ONCE in the array — never repeat. "
                    "2. If you see multiple of the same item (e.g. 3 bread slices), "
                    "list it once with quantity=3, do NOT create 3 entries. "
                    "3. Use ONE canonical name per food — pick the most specific "
                    "(e.g. 'bread slice' not both 'bread' and 'bread slice'). "
                    "4. Skip garnishes: cilantro, curry leaves, onion slices, lemon. "
                    "Unit rules: 'piece' for countable, 'grams' for weighed, "
                    "'ml' for liquids, 'condiment' for butter/chutney/sauce/raita/jam/pickle. "
                    "Realistic unit_weight: "
                    "bread slice=25g, roti=40g, puri=30g, idli=50g, "
                    "paratha=80g, naan=90g, egg=50g, dosa=100g, "
                    "vada=45g, samosa=60g, biscuit=10g, uttapam=120g, "
                    "dal/curry/sabzi=150g, rice=150g, biryani=200g, "
                    "chai=150ml, lassi=200ml, juice=200ml, "
                    "butter=10g, chutney=15g, raita=30g. "
                    "Return ONLY a valid JSON array, no markdown, no explanation: "
                    "[{\"name\": \"bread slice\", \"unit\": \"piece\", "
                    "\"unit_weight\": 25, \"quantity\": 2}] "
                    "If no food visible return the string NOT_FOOD."
                ])
                break
            except Exception as e:
                if "429" in str(e) and attempt < max_retries - 1:
                    st.warning(
                        f"API busy, retrying... ({attempt + 1}/{max_retries})")
                    time.sleep(10)
                else:
                    raise e

        result = response.text.strip()
        result = result.replace("```json", "").replace("```", "").strip()

        if result == "NOT_FOOD":
            return "NOT_FOOD"

        food_items = json.loads(result)

        # Deduplicate — catch exact matches AND near-identical names
        # (e.g. "bread" vs "bread slice" vs "white bread" are the same thing)
        deduped = []
        seen_names = []
        for item in food_items:
            name = item.get("name", "").lower().strip()
            # Check if this name is a substring of, or contains, an already-seen name
            is_dup = False
            for seen in seen_names:
                if name == seen or name in seen or seen in name:
                    is_dup = True
                    break
            if not is_dup:
                seen_names.append(name)
                deduped.append(item)
        food_items = deduped

        for food_item in food_items:
            if food_item.get("unit") == "piece":
                food_item["unit_weight"] = max(5, min(300,
                    food_item.get("unit_weight", 50)))
            elif food_item.get("unit") == "ml":
                food_item["unit_weight"] = max(50, min(500,
                    food_item.get("unit_weight", 150)))
            elif food_item.get("unit") == "condiment":
                food_item["unit_weight"] = max(5, min(50,
                    food_item.get("unit_weight", 15)))
            else:
                food_item["unit_weight"] = max(50, min(500,
                    food_item.get("unit_weight", 100)))

        return food_items

    except Exception as e:
        st.error(f"Food detection error: {e}")
        return None

# ─────────────────────────────────────────────
# NUTRITION LOOKUP
# ─────────────────────────────────────────────
@st.cache_resource
def load_indb():
    try:
        df = pd.read_excel("INDB.xlsx")
        df["food_name_lower"] = df["food_name"].str.lower().str.strip()
        df = df.sort_values("food_name_lower").reset_index(drop=True)
        df = df[(df["energy_kcal"] > 10) &
                (df["energy_kcal"] < 900)].reset_index(drop=True)
        return df
    except Exception as e:
        st.error(f"INDB load error: {e}")
        return None

def get_nutrition(food_name):
    df = load_indb()
    if df is not None:
        food_lower = food_name.lower().strip()
        exact = df[df["food_name_lower"] == food_lower]
        if not exact.empty:
            row = exact.iloc[0]
            cal = round(float(row["energy_kcal"] or 0), 2)
            pro = round(float(row["protein_g"] or 0), 2)
            carb = round(float(row["carb_g"] or 0), 2)
            fat = round(float(row["fat_g"] or 0), 2)
            if 10 < cal < 900:
                return cal, pro, carb, fat
        contains = df[df["food_name_lower"].str.contains(
            food_lower, regex=False, na=False)]
        if not contains.empty:
            row = contains.iloc[0]
            cal = round(float(row["energy_kcal"] or 0), 2)
            pro = round(float(row["protein_g"] or 0), 2)
            carb = round(float(row["carb_g"] or 0), 2)
            fat = round(float(row["fat_g"] or 0), 2)
            if 10 < cal < 900:
                return cal, pro, carb, fat
        reverse = df[df["food_name_lower"].apply(lambda x: x in food_lower)]
        if not reverse.empty:
            row = reverse.iloc[0]
            cal = round(float(row["energy_kcal"] or 0), 2)
            pro = round(float(row["protein_g"] or 0), 2)
            carb = round(float(row["carb_g"] or 0), 2)
            fat = round(float(row["fat_g"] or 0), 2)
            if 10 < cal < 900:
                return cal, pro, carb, fat

    try:
        url = "https://api.nal.usda.gov/fdc/v1/foods/search"
        params = {
            "api_key": USDA_API_KEY,
            "query": food_name,
            "pageSize": 1,
            "dataType": "SR Legacy"
        }
        response = requests.get(url, params=params, timeout=15)
        data = response.json()
        if data.get("foods"):
            food = data["foods"][0]
            nutrients = {n["nutrientName"]: n["value"]
                        for n in food.get("foodNutrients", [])}
            cal = round(nutrients.get("Energy", 0), 2)
            pro = round(nutrients.get("Protein", 0), 2)
            carb = round(nutrients.get("Carbohydrate, by difference", 0), 2)
            fat = round(nutrients.get("Total lipid (fat)", 0), 2)
            if 10 < cal < 900:
                return cal, pro, carb, fat
    except Exception as e:
        st.error(f"USDA API error: {e}")

    try:
        model = GenerativeModel("gemini-2.5-flash")
        response = model.generate_content([
            f"Give nutritional values per 100g for "
            f"{food_name} (Indian food). "
            f"Return ONLY JSON: "
            f"{{\"calories\": 150, \"protein\": 5.2, "
            f"\"carbs\": 20.1, \"fats\": 4.3}} Nothing else."
        ])
        text = response.text.strip()
        text = text.replace("```json", "").replace("```", "").strip()
        data = json.loads(text)
        cal = round(float(data.get("calories", 0)), 2)
        pro = round(float(data.get("protein", 0)), 2)
        carb = round(float(data.get("carbs", 0)), 2)
        fat = round(float(data.get("fats", 0)), 2)
        if 10 < cal < 900:
            return cal, pro, carb, fat
        return 0, 0, 0, 0
    except Exception as e:
        st.error(f"Gemini fallback error: {e}")
        return 0, 0, 0, 0

# ─────────────────────────────────────────────
# FORMATTING
# ─────────────────────────────────────────────
def fmt(value):
    return f"{value:.2f}".rstrip("0").rstrip(".")

# ─────────────────────────────────────────────
# WEEKLY DASHBOARD HELPERS
# ─────────────────────────────────────────────

def get_week_dates(offset=0):
    """Return list of 7 date strings Mon-Sun for week at given offset.
    offset=0 is current week, offset=-1 is last week, etc.
    """
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    monday = monday + timedelta(weeks=offset)
    return [(monday + timedelta(days=i)).isoformat() for i in range(7)]

def get_week_label(offset=0):
    """Return human-readable week label e.g. 'Mar 13 – Mar 19, 2026'"""
    dates = get_week_dates(offset)
    start = datetime.fromisoformat(dates[0])
    end   = datetime.fromisoformat(dates[6])
    if start.month == end.month:
        return f"{start.strftime('%b %d')} – {end.strftime('%d, %Y')}"
    return f"{start.strftime('%b %d')} – {end.strftime('%b %d, %Y')}"

def day_circle_color(adherence_pct):
    """Return color class based on calorie adherence."""
    if adherence_pct is None or adherence_pct == 0:
        return "future"
    if adherence_pct > 110:
        return "over"      # red
    elif adherence_pct >= 85:
        return "good"      # green
    else:
        return "avg"       # yellow

def compute_week_score(daily_logs_list, user):
    """Compute 0-100 week score from daily logs."""
    if not daily_logs_list:
        return 0
    days = len(daily_logs_list)
    days_on_target = sum(
        1 for d in daily_logs_list
        if 85 <= (d.get("calorie_adherence_pct") or 0) <= 110)
    days_logged = sum(
        1 for d in daily_logs_list
        if (d.get("total_calories") or 0) > 0)
    # Protein adherence per day
    pro_adherences = []
    for d in daily_logs_list:
        pt = d.get("protein_target") or user["target_protein"]
        pa = d.get("total_protein") or 0
        if pt > 0:
            pro_adherences.append(min(pa / pt, 1.0))
    avg_pro_adh = sum(pro_adherences) / len(pro_adherences) \
        if pro_adherences else 0
    energy_scores = [d.get("energy_score") for d in daily_logs_list
                     if d.get("energy_score") is not None]
    avg_energy = sum(energy_scores) / len(energy_scores) \
        if energy_scores else 3.0  # neutral default

    score = (
        (days_on_target / 7) * 40 +
        avg_pro_adh * 35 +
        (days_logged / 7) * 15 +
        (avg_energy / 5) * 10
    )
    return round(score)

def render_week_strip(week_dates, daily_logs_map, today_str):
    """Render the 7-day week overview strip using HTML."""
    day_labels = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
    color_map = {
        "good":   ("#22C55E", "#14532D"),
        "over":   ("#EF4444", "#450a0a"),
        "avg":    ("#F59E0B", "#451a03"),
        "today":  ("#00C9A7", "#064e3b"),
        "future": ("#334155", "#1e293b"),
    }
    html_parts = []
    html_parts.append(
        "<div style='display:flex;align-items:center;gap:10px;"
        "background:#0F1824;border:1px solid #1A2B40;"
        "border-radius:14px;padding:14px 18px;margin-bottom:16px;'>"
        "<div style='font-family:Syne,sans-serif;font-size:13px;"
        "font-weight:700;color:#F0F4FF;margin-right:14px;"
        "white-space:nowrap;'>Week Overview</div>"
        "<div style='display:flex;gap:6px;flex:1;align-items:center;'>"
    )
    for i, d in enumerate(week_dates):
        dl = daily_logs_map.get(d, {})
        adh = dl.get("calorie_adherence_pct") or 0
        has_data = (dl.get("total_calories") or 0) > 0
        is_today = d == today_str
        is_future = d > today_str

        if is_future and not has_data:
            status = "future"
        elif is_today and not has_data:
            status = "today"
        elif is_today:
            status = "today"
        else:
            status = day_circle_color(adh) if has_data else "future"

        ring_color, bg_color = color_map[status]
        day_num = d.split("-")[2]
        if is_today:
            pct_label = "<span style='color:#00C9A7;'>Today</span>"
        elif has_data:
            pct_label = (f"<span style='color:{ring_color};'>"
                         f"{adh:.0f}%</span>")
        else:
            pct_label = "<span style='color:#334155;'>—</span>"

        html_parts.append(
            f"<div style='display:flex;flex-direction:column;"
            f"align-items:center;gap:4px;flex:1;cursor:pointer;'>"
            f"<div style='font-size:9px;font-family:DM Mono,monospace;"
            f"color:#334155;letter-spacing:1px;'>{day_labels[i]}</div>"
            f"<div style='width:40px;height:40px;border-radius:50%;"
            f"border:2.5px solid {ring_color};"
            f"background:{bg_color};"
            f"display:flex;align-items:center;justify-content:center;"
            f"font-size:15px;font-weight:700;font-family:Syne,sans-serif;"
            f"color:{ring_color};'>{day_num}</div>"
            f"<div style='font-size:9px;font-family:DM Mono,monospace;'>"
            f"{pct_label}</div>"
            f"</div>"
        )

    html_parts.append("</div>")

    # Week score
    html_parts.append(
        "<div style='margin-left:20px;text-align:center;"
        "border-left:1px solid #1A2B40;padding-left:20px;'>"
    )
    html_parts.append("</div></div>")
    return "".join(html_parts)

# ─────────────────────────────────────────────
# INITIALIZE
# ─────────────────────────────────────────────
init_db()
populate_demo_data()

# Session state
if "food_log" not in st.session_state:
    st.session_state.food_log = []
if "detected_items" not in st.session_state:
    st.session_state.detected_items = []
if "food_list" not in st.session_state:
    st.session_state.food_list = []
if "last_uploaded" not in st.session_state:
    st.session_state.last_uploaded = None
if "nutrition_calculated" not in st.session_state:
    st.session_state.nutrition_calculated = False
if "current_user_id" not in st.session_state:
    st.session_state.current_user_id = None
if "show_new_user_form" not in st.session_state:
    st.session_state.show_new_user_form = False
if "selected_dash_date" not in st.session_state:
    st.session_state.selected_dash_date = date.today().isoformat()
if "week_offset" not in st.session_state:
    st.session_state.week_offset = 0  # 0 = current week, -1 = last week

# ─────────────────────────────────────────────
# APP CONFIG
# ─────────────────────────────────────────────
st.set_page_config(
    page_title="NutriVision",
    page_icon="🥗",
    layout="wide"
)

st.markdown(
    f"""<div style='display:flex;align-items:center;gap:16px;
                    padding:8px 0 16px 0;'>
  <img src="data:image/jpeg;base64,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AAMAAAAh88888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888888x/883f388888888888888888888888888888888888888888888888888888888888888888888888888888x88EE8//wCP/PPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPJI3/AA4ry3/zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzfNT/AM28888888888888888888888888888888888888888888888888888888888888888888888888888885mvIZlbwe84nP8AvPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPONeOB/wDlTeltLxTzrhkiP7zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzPO2R0B77bfMHOO//AE4bJczOV88888888888888888888888888888888888888888888888888888888888886Vn1NSznLrtmLLDHXc8M/98888888888888888888888888888888888888888888888888888888888888889i01iRyJmkqdl9nCCCGf08sMc888888888888888888888888888888888888888888888888888888888888875nwtln0ergb0ELQCGMXE5phJ9888888888888888888888888888888888888888888888888888888888888/IZIaYJ29tRY4smSZXkOczja1c9888888888888888888888888888888888888888888888888888888888888DePndds8k1EjZLm2aPm08No0888888888888888888888888888888888888888888888888888888888888882t0TYf7FbblvkSZKkWE8888M68888888888888888888888888888888888888888888888888888888888888/XJ0m/CmlS4P1lsaZcL28888m38888888888888888888888888888888888888888888888888888888888888xi6syqInnSWRZAonTZLlN38qR18888888888888888888888888888888888888888888888888888888888888PUv/ABYTonYn0q5z+z38rpvNWJvPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPOxjbK5OV3NJXj4YNXPPLLe56TH/PPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPKNuFVwrfPOYLoDUBap/PPC7vYnPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPL25Lp3/ADzywDtW214X/wA8y1mHRL888888888888888888888888888888888888888888888888888888888888888mlO3888V1YlLZWZ8cpu8+cDB88888888888888888888888888888888888888888888888888888888888887Dh8aXT587lPuwMbt3Q3RsodLh8888888888888888888888888888888888888888888888888888888888888cvWeNzKxa2x3+80Lyn1K5E0kxU8888888888888888888888888888888888888888888888888888888888889Vg5SvCc6U26Wr3b9pSn3+88Fsb888888888888888888888888888888888888888888888888888888888888p+1XP88/8ASGokPXoYtKLPPPKa+5PPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPAT6ViF/PPPDnL7zre8ND1tPNqvXvPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPE2Na9nfPMcYfPPPPHK/Dqtu0gH/ADzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzwZ/zbe/HzSLzBnybTxN3zzwUw/fzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz2bzzyfhnHzzhCTxUzw5B/wA/YW288888888888888888888888888888888888888888888888888888888888889+888q2sCV8/R+8VI4wU4/8ALPHvPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPFfPPPLeDJGePOMNJLPPVTbZd/PPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPNfPPPPO/mHydPM/81YfVry/PPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPbT/s3vVx67TFTf/PPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPXzgvfa+vDXPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPD/rnXPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPOPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPAAAFPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPLHPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPPP/xAAC/9oADAMBAAIAAwAAABAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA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"
       style='width:56px;height:56px;border-radius:12px;
              object-fit:cover;flex-shrink:0;'>
  <div>
    <div style='font-size:28px;font-weight:800;letter-spacing:-0.5px;
                color:#E2E8F6;line-height:1.1;'>NutriVision</div>
    <div style='font-size:13px;color:#7E8FA8;margin-top:3px;'>
      AI-Powered Food Recognition &amp; Personalised Nutrition Coach
    </div>
  </div>
</div>""",
    unsafe_allow_html=True
)

# ─────────────────────────────────────────────
# SIDEBAR
# ─────────────────────────────────────────────
with st.sidebar:
    st.markdown("## 👤 Profile")

    users = get_all_users()
    user_options = {
        f"{u['name']} ({'Demo' if u['is_demo'] else 'User'}) — {u['goal']}": u["id"]
        for u in users
    }

    if user_options:
        selected_label = st.selectbox("Select Profile", list(user_options.keys()))
        selected_id = user_options[selected_label]

        if selected_id != st.session_state.current_user_id:
            st.session_state.current_user_id = selected_id
            st.session_state.food_log = []
            st.session_state.food_list = []
            st.session_state.detected_items = []
            st.session_state.nutrition_calculated = False
            st.session_state.last_uploaded = None
            st.session_state.selected_dash_date = date.today().isoformat()

    st.divider()

    if st.button("➕ Create New Profile", use_container_width=True):
        st.session_state.show_new_user_form = True

    if st.session_state.show_new_user_form:
        st.markdown("### New Profile")
        with st.form("new_user_form"):
            name = st.text_input("Name")
            age = st.number_input("Age", min_value=10, max_value=100, value=25)
            gender = st.selectbox("Gender", ["Male", "Female"])
            weight = st.number_input("Weight (kg)", min_value=30.0,
                                     max_value=200.0, value=65.0)
            height = st.number_input("Height (cm)", min_value=100.0,
                                     max_value=250.0, value=165.0)
            activity = st.selectbox("Activity Level",
                                    ["Sedentary", "Light", "Moderate",
                                     "Active", "Very Active"])
            goal = st.selectbox("Goal",
                                ["Weight Loss", "Muscle Gain",
                                 "Manage Diabetes", "Maintenance"])
            submitted = st.form_submit_button("Create Profile")
            if submitted and name:
                new_id = create_user(name, age, weight, height,
                                     gender, activity, goal)
                st.session_state.current_user_id = new_id
                st.session_state.show_new_user_form = False
                st.success(f"Profile created for {name}!")
                st.rerun()

    # Show profile info + energy tap
    if st.session_state.current_user_id:
        user_sb = get_user(st.session_state.current_user_id)
        if user_sb:
            st.divider()
            st.markdown("### 📊 Daily Targets")
            st.metric("Calories", f"{fmt(user_sb['target_calories'])} kcal")
            st.metric("Protein", f"{fmt(user_sb['target_protein'])}g")
            st.metric("Carbs", f"{fmt(user_sb['target_carbs'])}g")
            st.metric("Fats", f"{fmt(user_sb['target_fats'])}g")
            st.caption(f"Goal: {user_sb['goal']} | "
                       f"Activity: {user_sb['activity_level']}")

            st.divider()

            # ── Energy Score ──
            st.markdown("#### ⚡ Today's Energy")
            today_log = get_daily_log(
                st.session_state.current_user_id,
                date.today().isoformat())
            current_energy = today_log.get("energy_score") \
                if today_log else None

            energy_labels = {
                1: "😴", 2: "😔", 3: "😐", 4: "😊", 5: "⚡"
            }
            energy_names = {
                1: "Exhausted", 2: "Low", 3: "Okay",
                4: "Good", 5: "Great"
            }
            e_cols = st.columns(5)
            for i, (score, emoji) in enumerate(energy_labels.items()):
                with e_cols[i]:
                    btn_type = "primary" if current_energy == score \
                        else "secondary"
                    if st.button(emoji, key=f"energy_{score}",
                                 type=btn_type,
                                 use_container_width=True,
                                 help=energy_names[score]):
                        log_energy_score(
                            st.session_state.current_user_id, score)
                        st.rerun()
            if current_energy:
                st.caption(
                    f"Logged: {energy_labels[current_energy]} "
                    f"{energy_names[current_energy]}")

            st.divider()

            # ── Weight Log ──
            st.markdown("#### ⚖️ Log Weight")
            latest_w = get_latest_weight(
                st.session_state.current_user_id)
            if latest_w:
                st.caption(f"Last: {latest_w['weight_kg']} kg "
                           f"· {latest_w['log_date'][-5:]}")
            with st.form("weight_form"):
                new_weight = st.number_input(
                    "kg", min_value=30.0, max_value=200.0,
                    value=float(user_sb["weight"]), step=0.1,
                    label_visibility="collapsed")
                w_note = st.text_input(
                    "note", placeholder="morning / after gym...",
                    label_visibility="collapsed")
                if st.form_submit_button("Log Weight",
                                         use_container_width=True):
                    log_weight(st.session_state.current_user_id,
                               new_weight, w_note)
                    st.success(f"✓ {new_weight} kg logged!")
                    st.rerun()

# ─────────────────────────────────────────────
# GUARD — no user selected
# ─────────────────────────────────────────────
if not st.session_state.current_user_id:
    st.info("👈 Please select or create a profile from the sidebar.")
    st.stop()

user = get_user(st.session_state.current_user_id)
today_meals = get_today_meals(st.session_state.current_user_id)
week_summary = get_week_summary(st.session_state.current_user_id)

tab1, tab2, tab3 = st.tabs(["📸 Log Meal", "📊 Dashboard", "🤖 AI Coach"])

# ─────────────────────────────────────────────
# TAB 1 — LOG MEAL
# ─────────────────────────────────────────────
with tab1:
    col1, _gap, col2 = st.columns([1, 0.08, 1])

    with col1:
        st.markdown("### Upload Food Photo")

        input_method = st.radio(
            "Choose input method:",
            ["Upload Photo", "Take Photo"],
            horizontal=True
        )

        if input_method == "Upload Photo":
            uploaded_file = st.file_uploader(
                "Upload a photo of your meal",
                type=["jpg", "jpeg", "png"]
            )
        else:
            uploaded_file = st.camera_input("Take a photo of your meal")

        if uploaded_file:
            image = Image.open(uploaded_file)
            st.image(image, caption="Uploaded Meal",
                     use_container_width=True)

            if uploaded_file.name != st.session_state.last_uploaded:
                with st.spinner("Identifying food items with AI..."):
                    detection_result = identify_food(uploaded_file)

                if detection_result == "NOT_FOOD":
                    st.warning("⚠️ This does not appear to be a food item.")
                    st.session_state.food_list = []
                elif detection_result:
                    st.session_state.food_list = detection_result
                    st.session_state.last_uploaded = uploaded_file.name
                    st.session_state.nutrition_calculated = False
                    st.session_state.detected_items = []

            if st.session_state.food_list:
                food_list = st.session_state.food_list
                names = [i["name"] for i in food_list]
                st.success(
                    f"Detected {len(food_list)} item(s): "
                    f"**{', '.join(names)}**")

                st.markdown("### Quantity / Portion")
                item_settings = {}

                for idx, item in enumerate(food_list):
                    food = item["name"]
                    unit = item.get("unit", "grams")
                    unit_weight = item.get("unit_weight", 100)

                    with st.container():
                        st.markdown(f"**{food.title()}**")

                        variant_key = get_variant_key(food)
                        if variant_key:
                            vi = FOOD_VARIANTS[variant_key]
                            st.selectbox(vi["label"], vi["options"],
                                         key=f"variant_{idx}_{food}")

                        ci, ce, cc = st.columns([2, 2, 1.4])

                        # Clamp Gemini's quantity suggestion to safe range
                        raw_qty = max(1, int(item.get("quantity", 1)))

                        with ci:
                            if unit == "piece":
                                max_qty = 100
                                default_qty = min(raw_qty, max_qty)
                                qty = st.number_input(
                                    "Pieces", min_value=1, max_value=max_qty,
                                    value=default_qty, step=1,
                                    key=f"qty_{idx}_{food}")
                                mult = (qty * unit_weight) / 100
                                st.caption(
                                    f"≈{unit_weight}g × {qty} = "
                                    f"{int(qty*unit_weight)}g")
                            elif unit == "ml":
                                qty = st.number_input(
                                    "ml", min_value=50, max_value=1000,
                                    value=int(unit_weight), step=50,
                                    key=f"qty_{idx}_{food}")
                                mult = qty / 100
                                st.caption(f"{qty}ml")
                            elif unit == "condiment":
                                por = st.selectbox(
                                    "Portion",
                                    ["Small (10g)", "Medium (20g)",
                                     "Large (30g)", "Custom"],
                                    key=f"portion_{idx}_{food}")
                                if por == "Custom":
                                    with ce:
                                        g = st.number_input(
                                            "Grams", min_value=5,
                                            max_value=100, value=15,
                                            key=f"grams_{idx}_{food}")
                                    mult = g / 100
                                else:
                                    cm = {"Small (10g)": 0.1,
                                          "Medium (20g)": 0.2,
                                          "Large (30g)": 0.3}
                                    mult = cm[por]
                            else:
                                por = st.selectbox(
                                    "Portion",
                                    ["Small (50g)", "Medium (100g)",
                                     "Large (150g)", "Extra Large (200g)",
                                     "Custom"],
                                    key=f"portion_{idx}_{food}")
                                if por == "Custom":
                                    with ce:
                                        g = st.number_input(
                                            "Grams", min_value=5,
                                            max_value=1000, value=100,
                                            key=f"grams_{idx}_{food}")
                                    mult = g / 100
                                else:
                                    pm = {"Small (50g)": 0.5,
                                          "Medium (100g)": 1.0,
                                          "Large (150g)": 1.5,
                                          "Extra Large (200g)": 2.0}
                                    mult = pm[por]

                        with cc:
                            inc = st.checkbox("Include", value=True,
                                              key=f"include_{idx}_{food}")

                        item_settings[f"{idx}_{food}"] = {
                            "food": food, "idx": idx,
                            "multiplier": mult, "include": inc,
                            "unit": unit, "unit_weight": unit_weight,
                        }

                st.divider()

                if st.button("Calculate Nutrition",
                             use_container_width=True):
                    detected_items = []
                    included = [v for v in item_settings.values()
                                if v["include"]]
                    total = len(included)
                    pb = st.progress(0)
                    status = st.empty()

                    for i, settings in enumerate(included):
                        food = settings["food"]
                        f_idx = settings["idx"]
                        vk = get_variant_key(food)
                        if vk:
                            lookup = st.session_state.get(
                                f"variant_{f_idx}_{food}", food)
                        else:
                            lookup = food

                        status.text(f"Looking up {lookup.title()}...")
                        pb.progress((i + 1) / total)

                        cal, pro, carb, fat = get_nutrition(lookup)
                        mult = settings["multiplier"]
                        detected_items.append({
                            "food": lookup,
                            "calories": round(cal * mult, 2),
                            "protein": round(pro * mult, 2),
                            "carbs": round(carb * mult, 2),
                            "fats": round(fat * mult, 2)
                        })

                    pb.empty()
                    status.empty()
                    st.session_state.detected_items = detected_items
                    st.session_state.nutrition_calculated = True

                if (st.session_state.nutrition_calculated
                        and st.session_state.detected_items):

                    st.markdown("### Nutrition Breakdown")
                    for item in st.session_state.detected_items:
                        st.write(
                            f"🍽️ **{item['food'].title()}**"
                            f" — {fmt(item['calories'])} kcal"
                            f" | P: {fmt(item['protein'])}g"
                            f" | C: {fmt(item['carbs'])}g"
                            f" | F: {fmt(item['fats'])}g"
                        )

                    mc = round(sum(i["calories"] for i in
                                   st.session_state.detected_items), 2)
                    mp = round(sum(i["protein"] for i in
                                   st.session_state.detected_items), 2)
                    mcarb = round(sum(i["carbs"] for i in
                                      st.session_state.detected_items), 2)
                    mf = round(sum(i["fats"] for i in
                                   st.session_state.detected_items), 2)

                    st.markdown("### Meal Calories")
                    st.metric("Total Calories", f"{fmt(mc)} kcal")
                    st.markdown("### Meal Macros")
                    m1, m2, m3 = st.columns(3)
                    m1.metric("Protein", f"{fmt(mp)}g")
                    m2.metric("Carbs", f"{fmt(mcarb)}g")
                    m3.metric("Fats", f"{fmt(mf)}g")

                    if st.button("Log This Meal",
                                 use_container_width=True):
                        log_meals_to_db(
                            st.session_state.current_user_id,
                            st.session_state.detected_items,
                            user)
                        st.success(
                            f"{len(st.session_state.detected_items)} "
                            f"items logged!")
                        st.session_state.detected_items = []
                        st.session_state.nutrition_calculated = False
                        st.session_state.food_list = []
                        # Keep last_uploaded set so the file widget
                        # doesn't re-trigger detection on rerun
                        st.session_state.last_uploaded = \
                            uploaded_file.name
                        st.rerun()

    with col2:
        st.markdown("### Today's Summary")
        today_meals_fresh = get_today_meals(
            st.session_state.current_user_id)

        tc = sum(m["calories"] for m in today_meals_fresh)
        tp = sum(m["protein"] for m in today_meals_fresh)
        tcarb = sum(m["carbs"] for m in today_meals_fresh)
        tf = sum(m["fats"] for m in today_meals_fresh)

        target_cal = user["target_calories"]
        target_pro = user["target_protein"]
        target_carb = user["target_carbs"]
        target_fat = user["target_fats"]

        remaining_cal = max(target_cal - tc, 0)
        cal_pct = tc / target_cal * 100 if target_cal > 0 else 0
        pro_pct = tp / target_pro * 100 if target_pro > 0 else 0
        carb_pct = tcarb / target_carb * 100 if target_carb > 0 else 0
        fat_pct = tf / target_fat * 100 if target_fat > 0 else 0

        CAL_FULL = 188.5
        MACRO_FULL = 175.93

        cal_arc = min(cal_pct / 100 * CAL_FULL, CAL_FULL)
        pro_arc = min(pro_pct / 100 * MACRO_FULL, MACRO_FULL)
        carb_arc = min(carb_pct / 100 * MACRO_FULL, MACRO_FULL)
        fat_arc = min(fat_pct / 100 * MACRO_FULL, MACRO_FULL)

        cal_color_start = "#ff1744" if cal_pct >= 100 else "#00e676"
        cal_color_end = "#ff6b6b" if cal_pct >= 100 else "#29b6f6"
        pro_color = "#ff4444" if pro_pct >= 100 else "#FFC107"
        carb_color = "#ff4444" if carb_pct >= 100 else "#00e676"
        fat_color = "#ff4444" if fat_pct >= 100 else "#29b6f6"

        tc_fmt = fmt(tc)
        tp_fmt = fmt(tp)
        tcarb_fmt = fmt(tcarb)
        tf_fmt = fmt(tf)
        target_cal_fmt = fmt(target_cal)
        target_pro_fmt = fmt(target_pro)
        target_carb_fmt = fmt(target_carb)
        target_fat_fmt = fmt(target_fat)
        remaining_fmt = fmt(remaining_cal)

        actual_pct_fmt = f"{cal_pct:.0f}"
        pro_pct_fmt = f"{pro_pct:.0f}"
        carb_pct_fmt = f"{carb_pct:.0f}"
        fat_pct_fmt = f"{fat_pct:.0f}"

        cal_arc_fmt = f"{cal_arc:.1f}"
        pro_arc_fmt = f"{pro_arc:.1f}"
        carb_arc_fmt = f"{carb_arc:.1f}"
        fat_arc_fmt = f"{fat_arc:.1f}"

        over_by = tc - target_cal

        if cal_pct >= 100:
            status_msg = f"Over by {fmt(over_by)} kcal today."
            status_icon = "⚠️"
            status_color = "#ff4444"
        elif cal_pct >= 90:
            status_msg = "Almost at target. Watch your next meal!"
            status_icon = "✨"
            status_color = "#ff9800"
        elif cal_pct >= 60:
            status_msg = "Doing great! Keep going."
            status_icon = "🔥"
            status_color = "#00e676"
        else:
            status_msg = "Log more meals to track progress."
            status_icon = "📊"
            status_color = "#29b6f6"

        over_pro_html = (
            f"<div style='color:#ff4444;font-size:10px'>"
            f"Over by {fmt(max(tp - target_pro, 0))}g</div>"
            if pro_pct >= 100 else ""
        )
        over_carb_html = (
            f"<div style='color:#ff4444;font-size:10px'>"
            f"Over by {fmt(max(tcarb - target_carb, 0))}g</div>"
            if carb_pct >= 100 else ""
        )
        over_fat_html = (
            f"<div style='color:#ff4444;font-size:10px'>"
            f"Over by {fmt(max(tf - target_fat, 0))}g</div>"
            if fat_pct >= 100 else ""
        )

        html = (
            f"<div style='background:linear-gradient(145deg,#1a1a2e,#16213e,#0f3460);"
            f"border-radius:20px;padding:24px;font-family:Segoe UI,sans-serif;"
            f"color:white;box-shadow:0 8px 32px rgba(0,0,0,0.4)'>"
            f"<div style='display:flex;align-items:center;margin-bottom:6px'>"
            f"<div style='width:10px;height:10px;border-radius:50%;"
            f"background:#00e676;margin-right:8px'></div>"
            f"<span style='font-size:11px;letter-spacing:2px;color:#aaa;"
            f"text-transform:uppercase'>Daily Calorie Progress</span></div>"
            f"<div style='display:flex;justify-content:center;"
            f"align-items:center;margin:16px 0 8px 0'>"
            f"<svg width='160' height='100' viewBox='0 0 160 100'>"
            f"<path d='M 20 90 A 60 60 0 0 1 140 90' fill='none' "
            f"stroke='#2a2a4a' stroke-width='12' stroke-linecap='round'/>"
            f"<defs><linearGradient id='cg' x1='0%' y1='0%' x2='100%' y2='0%'>"
            f"<stop offset='0%' stop-color='{cal_color_start}'/>"
            f"<stop offset='100%' stop-color='{cal_color_end}'/>"
            f"</linearGradient></defs>"
            f"<path d='M 20 90 A 60 60 0 0 1 140 90' fill='none' "
            f"stroke='url(#cg)' stroke-width='12' stroke-linecap='round' "
            f"stroke-dasharray='{cal_arc_fmt} 188.5'/>"
            f"<text x='80' y='65' text-anchor='middle' fill='white' "
            f"font-size='18' font-weight='bold'>{tc_fmt}</text>"
            f"<text x='80' y='76' text-anchor='middle' fill='#aaa' "
            f"font-size='8'>consumed kcal</text>"
            f"<text x='80' y='88' text-anchor='middle' fill='{cal_color_start}' "
            f"font-size='9' font-weight='bold'>{actual_pct_fmt}% of target</text>"
            f"<text x='16' y='100' text-anchor='middle' fill='#aaa' "
            f"font-size='8'>0</text>"
            f"<text x='144' y='100' text-anchor='middle' fill='#aaa' "
            f"font-size='8'>{target_cal_fmt}</text>"
            f"</svg></div>"
            f"<div style='display:flex;justify-content:space-around;"
            f"margin-bottom:20px;margin-top:8px'>"
            f"<div style='text-align:center'>"
            f"<div style='font-size:11px;color:#aaa;text-transform:uppercase;"
            f"letter-spacing:1px'>Consumed</div>"
            f"<div style='font-size:20px;font-weight:bold;color:{cal_color_start}'>"
            f"{tc_fmt} kcal</div></div>"
            f"<div style='width:1px;background:#2a2a4a'></div>"
            f"<div style='text-align:center'>"
            f"<div style='font-size:11px;color:#aaa;text-transform:uppercase;"
            f"letter-spacing:1px'>Target</div>"
            f"<div style='font-size:20px;font-weight:bold;color:white'>"
            f"{target_cal_fmt} kcal</div></div>"
            f"<div style='width:1px;background:#2a2a4a'></div>"
            f"<div style='text-align:center'>"
            f"<div style='font-size:11px;color:#aaa;text-transform:uppercase;"
            f"letter-spacing:1px'>Remaining</div>"
            f"<div style='font-size:20px;font-weight:bold;color:{cal_color_end}'>"
            f"{remaining_fmt} kcal</div></div>"
            f"</div>"
            f"<hr style='border:none;border-top:1px solid #2a2a4a;margin:16px 0'>"
            f"<div style='display:flex;align-items:center;margin-bottom:16px'>"
            f"<div style='width:10px;height:10px;border-radius:50%;"
            f"background:#bf5af2;margin-right:8px'></div>"
            f"<span style='font-size:11px;letter-spacing:2px;color:#aaa;"
            f"text-transform:uppercase'>Macros Today</span></div>"
            f"<div style='display:flex;justify-content:space-around;"
            f"align-items:center;margin-bottom:16px'>"
            f"<div style='text-align:center'>"
            f"<svg width='80' height='80' viewBox='0 0 80 80'>"
            f"<circle cx='40' cy='40' r='28' fill='none' stroke='#1a2a3a' "
            f"stroke-width='8'/>"
            f"<circle cx='40' cy='40' r='28' fill='none' stroke='{pro_color}' "
            f"stroke-width='8' stroke-linecap='round' "
            f"stroke-dasharray='{pro_arc_fmt} 1000' "
            f"transform='rotate(-90 40 40)'/>"
            f"<text x='40' y='36' text-anchor='middle' fill='{pro_color}' "
            f"font-size='11' font-weight='bold'>{pro_pct_fmt}%</text>"
            f"<text x='40' y='48' text-anchor='middle' fill='#666' "
            f"font-size='7'>PROTEIN</text></svg>"
            f"<div style='color:{pro_color};font-weight:bold;font-size:14px'>"
            f"{tp_fmt}g</div>"
            f"<div style='color:#555;font-size:11px'>/ {target_pro_fmt}g</div>"
            f"{over_pro_html}</div>"
            f"<div style='text-align:center'>"
            f"<svg width='80' height='80' viewBox='0 0 80 80'>"
            f"<circle cx='40' cy='40' r='28' fill='none' stroke='#1a2a3a' "
            f"stroke-width='8'/>"
            f"<circle cx='40' cy='40' r='28' fill='none' stroke='{carb_color}' "
            f"stroke-width='8' stroke-linecap='round' "
            f"stroke-dasharray='{carb_arc_fmt} 1000' "
            f"transform='rotate(-90 40 40)'/>"
            f"<text x='40' y='36' text-anchor='middle' fill='{carb_color}' "
            f"font-size='11' font-weight='bold'>{carb_pct_fmt}%</text>"
            f"<text x='40' y='48' text-anchor='middle' fill='#666' "
            f"font-size='7'>CARBS</text></svg>"
            f"<div style='color:{carb_color};font-weight:bold;font-size:14px'>"
            f"{tcarb_fmt}g</div>"
            f"<div style='color:#555;font-size:11px'>/ {target_carb_fmt}g</div>"
            f"{over_carb_html}</div>"
            f"<div style='text-align:center'>"
            f"<svg width='80' height='80' viewBox='0 0 80 80'>"
            f"<circle cx='40' cy='40' r='28' fill='none' stroke='#1a2a3a' "
            f"stroke-width='8'/>"
            f"<circle cx='40' cy='40' r='28' fill='none' stroke='{fat_color}' "
            f"stroke-width='8' stroke-linecap='round' "
            f"stroke-dasharray='{fat_arc_fmt} 1000' "
            f"transform='rotate(-90 40 40)'/>"
            f"<text x='40' y='36' text-anchor='middle' fill='{fat_color}' "
            f"font-size='11' font-weight='bold'>{fat_pct_fmt}%</text>"
            f"<text x='40' y='48' text-anchor='middle' fill='#666' "
            f"font-size='7'>FATS</text></svg>"
            f"<div style='color:{fat_color};font-weight:bold;font-size:14px'>"
            f"{tf_fmt}g</div>"
            f"<div style='color:#555;font-size:11px'>/ {target_fat_fmt}g</div>"
            f"{over_fat_html}</div>"
            f"</div>"
            f"<div style='background:rgba(255,255,255,0.05);border-radius:12px;"
            f"padding:12px 20px;text-align:center;font-size:15px;font-weight:bold;"
            f"color:{status_color};border:1px solid rgba(255,255,255,0.08)'>"
            f"{status_icon} {status_msg}</div></div>"
        )
        st.markdown(html, unsafe_allow_html=True)
        st.divider()

        if today_meals_fresh:
            meal_groups = {}
            for m in today_meals_fresh:
                mn = m.get("meal_number") or 1
                if mn not in meal_groups:
                    meal_groups[mn] = []
                meal_groups[mn].append(m)

            meals_html = (
                "<div style='background:#0D1420;border:1px solid #1C2738;"
                "border-radius:12px;padding:16px 18px;margin-top:12px;'>"
                "<div style='font-size:10px;font-weight:700;letter-spacing:1px;"
                "text-transform:uppercase;color:#00E5A0;display:flex;"
                "align-items:center;gap:6px;margin-bottom:4px;'>"
                "<span style='width:6px;height:6px;border-radius:50%;"
                "background:#00E5A0;display:inline-block;'></span>"
                "Today's Meals</div>"
            )

            for mn in sorted(meal_groups.keys()):
                group = meal_groups[mn]
                group_cal = sum(i["calories"] for i in group)
                time_str = group[0]["logged_at"][11:16] \
                    if group[0].get("logged_at") else ""

                # Meal group header — divider line + badge + time + kcal
                meals_html += (
                    f"<div style='display:flex;align-items:center;gap:8px;"
                    f"margin:12px 0 6px;'>"
                    f"<div style='flex:1;height:1px;background:#1C2738;'></div>"
                    f"<div style='font-size:10px;font-weight:600;color:#00E5A0;"
                    f"background:#0D1420;border:1px solid #1C2738;"
                    f"border-radius:5px;padding:2px 9px;white-space:nowrap;'>"
                    f"Meal {mn}</div>"
                    f"<div style='font-size:9px;color:#3A4A60;"
                    f"font-family:monospace;'>{time_str}</div>"
                    f"<div style='font-size:9px;color:#3A4A60;"
                    f"font-family:monospace;'>{fmt(group_cal)} kcal</div>"
                    f"<div style='flex:1;height:1px;background:#1C2738;'></div>"
                    f"</div>"
                )

                # Each food item as a detected-item style card
                for m in group:
                    meals_html += (
                        f"<div style='display:flex;align-items:center;"
                        f"gap:12px;padding:10px 12px;border-radius:8px;"
                        f"background:#111826;border:1px solid #1C2738;"
                        f"margin-bottom:6px;'>"
                        f"<div style='font-size:20px;flex-shrink:0;'>🍽️</div>"
                        f"<div style='flex:1;min-width:0;'>"
                        f"<div style='font-size:13px;font-weight:600;"
                        f"color:#E2E8F6;'>{m['food_name'].title()}</div>"
                        f"<div style='font-size:11px;color:#7E8FA8;"
                        f"margin-top:2px;font-family:monospace;'>"
                        f"P:{fmt(m['protein'])}g · "
                        f"C:{fmt(m['carbs'])}g · "
                        f"F:{fmt(m['fats'])}g</div>"
                        f"</div>"
                        f"<div style='font-size:15px;font-weight:700;"
                        f"color:#00E5A0;flex-shrink:0;'>"
                        f"{fmt(m['calories'])} kcal</div>"
                        f"</div>"
                    )

            meals_html += "</div>"
            st.markdown(meals_html, unsafe_allow_html=True)
        else:
            st.markdown(
                "<div style='background:#0D1420;border:1px solid #1C2738;"
                "border-radius:12px;padding:40px 20px;text-align:center;"
                "margin-top:12px;'>"
                "<div style='font-size:36px;margin-bottom:10px;'>🍽️</div>"
                "<div style='color:#3A4A60;font-size:13px;'>"
                "No meals logged today. Upload a food photo to get started."
                "</div></div>",
                unsafe_allow_html=True
            )

# ─────────────────────────────────────────────
# TAB 2 — DASHBOARD
# ─────────────────────────────────────────────
with tab2:
    st.markdown(f"### 📊 Weekly Dashboard — {user['name']}")
    st.caption(f"Goal: {user['goal']} | "
               f"Target: {fmt(user['target_calories'])} kcal | "
               f"Protein: {fmt(user['target_protein'])}g")

    # ── Data fetch ──
    today_str = date.today().isoformat()
    offset    = st.session_state.week_offset
    week_dates = get_week_dates(offset)
    week_label = get_week_label(offset)

    daily_logs_list = get_week_daily_logs(
        st.session_state.current_user_id, offset)
    daily_logs_map = {d["log_date"]: d for d in daily_logs_list}
    week_score = compute_week_score(daily_logs_list, user)

    # ── Week navigation arrows + label ──
    nav_l, nav_mid, nav_r, nav_score = st.columns([1, 4, 1, 1.2])

    with nav_l:
        if st.button("◀  Prev", use_container_width=True):
            st.session_state.week_offset -= 1
            # Move selected date to last day of previous week that has data
            new_dates = get_week_dates(st.session_state.week_offset)
            st.session_state.selected_dash_date = new_dates[6]
            st.rerun()

    with nav_mid:
        st.markdown(
            f"<div style='text-align:center;padding:6px 0;"
            f"font-size:14px;font-weight:600;color:#94A3B8;'>"
            f"{week_label}</div>",
            unsafe_allow_html=True
        )

    with nav_r:
        # Only allow going forward up to current week
        next_disabled = offset >= 0
        if not next_disabled:
            if st.button("Next  ▶", use_container_width=True):
                st.session_state.week_offset += 1
                new_dates = get_week_dates(st.session_state.week_offset)
                st.session_state.selected_dash_date = new_dates[0]
                st.rerun()
        else:
            st.button("Next  ▶", use_container_width=True, disabled=True)

    with nav_score:
        st.markdown(
            f"<div style='background:#0F1824;border:1px solid #1A2B40;"
            f"border-radius:10px;padding:8px 12px;text-align:center;'>"
            f"<div style='font-size:8px;color:#334155;"
            f"font-family:monospace;letter-spacing:2px;'>WEEK SCORE</div>"
            f"<div style='font-size:28px;font-weight:800;"
            f"color:#00C9A7;line-height:1.1;'>{week_score}</div>"
            f"<div style='font-size:8px;color:#334155;"
            f"font-family:monospace;'>/ 100</div>"
            f"</div>",
            unsafe_allow_html=True
        )

    # ── Week strip — 7 clickable day buttons ──
    day_labels = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
    color_map = {
        "good":   ("#22C55E", "#14532D"),
        "over":   ("#EF4444", "#450a0a"),
        "avg":    ("#F59E0B", "#451a03"),
        "today":  ("#00C9A7", "#064e3b"),
        "future": ("#334155", "#1e293b"),
        "sel":    ("#38BDF8", "#0c2a3a"),
    }

    day_cols = st.columns(7)
    for i, d in enumerate(week_dates):
        dl        = daily_logs_map.get(d, {})
        adh       = dl.get("calorie_adherence_pct") or 0
        has_data  = (dl.get("total_calories") or 0) > 0
        is_today  = d == today_str
        is_future = d > today_str
        is_sel    = d == st.session_state.selected_dash_date

        if is_sel:
            status = "sel"
        elif is_future and not has_data:
            status = "future"
        elif is_today:
            status = "today"
        else:
            status = day_circle_color(adh) if has_data else "future"

        ring_color, bg_color = color_map[status]
        day_num = d.split("-")[2]

        if is_today and not has_data:
            pct_txt = "Today"
        elif has_data:
            pct_txt = f"{adh:.0f}%"
        else:
            pct_txt = "—"

        with day_cols[i]:
            # Day label above
            st.markdown(
                f"<div style='text-align:center;font-size:9px;"
                f"font-family:monospace;color:#334155;"
                f"letter-spacing:1px;margin-bottom:3px;'>"
                f"{day_labels[i]}</div>",
                unsafe_allow_html=True
            )
            # The circle — rendered as a small styled button
            circle_html = (
                f"<div style='width:40px;height:40px;border-radius:50%;"
                f"border:2.5px solid {ring_color};background:{bg_color};"
                f"display:flex;align-items:center;justify-content:center;"
                f"font-size:14px;font-weight:700;color:{ring_color};"
                f"margin:0 auto;'>{day_num}</div>"
            )
            st.markdown(circle_html, unsafe_allow_html=True)

            # Invisible Streamlit button underneath — triggers selection
            btn_label = pct_txt
            if st.button(
                btn_label,
                key=f"day_btn_{d}",
                use_container_width=True,
                disabled=(is_future and not has_data)
            ):
                st.session_state.selected_dash_date = d
                st.rerun()

    # Use session state as the selected date from here on
    selected_date = st.session_state.selected_dash_date
    # Clamp: if selected date is outside current week view, pick first date
    if selected_date not in week_dates:
        selected_date = week_dates[0]
        st.session_state.selected_dash_date = selected_date

    st.divider()

    # ── Three column layout ──
    dash_col1, dash_col2, dash_col3 = st.columns([1.1, 1, 0.9])

    # ── COL 1: Meal History for selected date ──
    with dash_col1:
        st.markdown(f"**📋 Meal History — {selected_date}**")

        sel_daily = daily_logs_map.get(selected_date) or \
            get_daily_log(st.session_state.current_user_id, selected_date)

        if sel_daily:
            d_cal = sel_daily.get("total_calories") or 0
            d_pro = sel_daily.get("total_protein") or 0
            d_carb = sel_daily.get("total_carbs") or 0
            d_fat = sel_daily.get("total_fats") or 0
            d_adh = sel_daily.get("calorie_adherence_pct") or 0
            t_cal = sel_daily.get("calorie_target") or \
                user["target_calories"]

            if d_adh > 110:
                adh_color = "#EF4444"
                adh_label = f"⚠ Over by {d_cal - t_cal:.0f} kcal"
            elif d_adh >= 85:
                adh_color = "#22C55E"
                adh_label = "✓ On target"
            else:
                adh_color = "#F59E0B"
                adh_label = "↓ Under target"

            # Day summary header
            st.markdown(
                f"<div style='background:#0F1824;border:1px solid #1A2B40;"
                f"border-radius:10px;padding:12px 14px;margin-bottom:10px;'>"
                f"<div style='display:flex;justify-content:space-between;"
                f"align-items:center;'>"
                f"<div>"
                f"<div style='font-size:11px;color:#94A3B8;'>Total</div>"
                f"<div style='font-size:20px;font-weight:800;"
                f"color:#00C9A7;'>{d_cal:.0f} kcal</div>"
                f"</div>"
                f"<div style='font-size:12px;font-weight:600;"
                f"color:{adh_color};'>{adh_label}</div>"
                f"</div>"
                f"</div>",
                unsafe_allow_html=True
            )

            # Macro pills
            t_pro = sel_daily.get("protein_target") or \
                user["target_protein"]
            t_carb = sel_daily.get("carbs_target") or \
                user["target_carbs"]
            t_fat = sel_daily.get("fats_target") or \
                user["target_fats"]

            mp1, mp2, mp3 = st.columns(3)
            pro_c = "#EF4444" if d_pro > t_pro else "#F59E0B"
            carb_c = "#EF4444" if d_carb > t_carb else "#22C55E"
            fat_c = "#EF4444" if d_fat > t_fat else "#38BDF8"

            mp1.markdown(
                f"<div style='background:#0F1824;border:1px solid #1A2B40;"
                f"border-radius:8px;padding:8px;text-align:center;'>"
                f"<div style='font-size:8px;color:#94A3B8;letter-spacing:1px;'>"
                f"PROTEIN</div>"
                f"<div style='font-size:16px;font-weight:700;"
                f"color:{pro_c};'>{d_pro:.0f}g</div>"
                f"<div style='font-size:9px;color:#334155;'>/ {t_pro:.0f}g</div>"
                f"</div>", unsafe_allow_html=True)
            mp2.markdown(
                f"<div style='background:#0F1824;border:1px solid #1A2B40;"
                f"border-radius:8px;padding:8px;text-align:center;'>"
                f"<div style='font-size:8px;color:#94A3B8;letter-spacing:1px;'>"
                f"CARBS</div>"
                f"<div style='font-size:16px;font-weight:700;"
                f"color:{carb_c};'>{d_carb:.0f}g</div>"
                f"<div style='font-size:9px;color:#334155;'>/ {t_carb:.0f}g</div>"
                f"</div>", unsafe_allow_html=True)
            mp3.markdown(
                f"<div style='background:#0F1824;border:1px solid #1A2B40;"
                f"border-radius:8px;padding:8px;text-align:center;'>"
                f"<div style='font-size:8px;color:#94A3B8;letter-spacing:1px;'>"
                f"FATS</div>"
                f"<div style='font-size:16px;font-weight:700;"
                f"color:{fat_c};'>{d_fat:.0f}g</div>"
                f"<div style='font-size:9px;color:#334155;'>/ {t_fat:.0f}g</div>"
                f"</div>", unsafe_allow_html=True)

        # Meal items grouped by meal_number
        meal_groups = get_meals_for_date(
            st.session_state.current_user_id, selected_date)

        if meal_groups:
            st.markdown("<div style='margin-top:12px;'>",
                        unsafe_allow_html=True)
            for mn in sorted(meal_groups.keys()):
                items = meal_groups[mn]
                group_cal = sum(i["calories"] for i in items)
                time_str = items[0]["logged_at"][11:16] \
                    if items[0].get("logged_at") else ""

                # Meal divider
                st.markdown(
                    f"<div style='display:flex;align-items:center;"
                    f"gap:8px;margin:10px 0 6px;'>"
                    f"<div style='flex:1;height:1px;background:#1A2B40;'>"
                    f"</div>"
                    f"<div style='font-size:10px;color:#00C9A7;font-weight:700;"
                    f"background:#0F1824;border:1px solid #1A2B40;"
                    f"border-radius:5px;padding:2px 10px;white-space:nowrap;'>"
                    f"Meal {mn}</div>"
                    f"<div style='font-size:9px;color:#334155;"
                    f"font-family:monospace;'>{time_str}</div>"
                    f"<div style='font-size:9px;color:#334155;"
                    f"font-family:monospace;'>{group_cal:.0f} kcal</div>"
                    f"<div style='flex:1;height:1px;background:#1A2B40;'>"
                    f"</div>"
                    f"</div>",
                    unsafe_allow_html=True
                )

                # Food items
                for item in items:
                    st.markdown(
                        f"<div style='display:flex;align-items:center;"
                        f"justify-content:space-between;padding:5px 8px;"
                        f"border-radius:7px;background:#0D1928;"
                        f"margin-bottom:3px;'>"
                        f"<div>"
                        f"<div style='font-size:11px;color:#F0F4FF;'>"
                        f"{item['food_name'].title()}</div>"
                        f"<div style='font-size:9px;color:#94A3B8;"
                        f"font-family:monospace;'>"
                        f"P:{item['protein']:.1f}g · "
                        f"C:{item['carbs']:.1f}g · "
                        f"F:{item['fats']:.1f}g</div>"
                        f"</div>"
                        f"<div style='font-size:11px;font-weight:600;"
                        f"color:#00C9A7;font-family:monospace;'>"
                        f"{item['calories']:.0f} kcal</div>"
                        f"</div>",
                        unsafe_allow_html=True
                    )
            st.markdown("</div>", unsafe_allow_html=True)
        else:
            st.info("No meals logged for this day.")

    # ── COL 2: Nutritional Info for selected date ──
    with dash_col2:
        # Format display date
        try:
            sel_dt = datetime.fromisoformat(selected_date)
            sel_date_label = sel_dt.strftime("%-d %b")
        except Exception:
            try:
                sel_dt = datetime.fromisoformat(selected_date)
                sel_date_label = sel_dt.strftime("%d %b").lstrip("0")
            except Exception:
                sel_date_label = selected_date

        st.markdown(f"**🎯 Nutritional Info — {sel_date_label}**")

        t_cal_d = user["target_calories"]
        t_pro_d = user["target_protein"]
        t_carb_d = user["target_carbs"]
        t_fat_d = user["target_fats"]

        # Use selected_date — same source as meal history col
        sel_dl = daily_logs_map.get(selected_date) or \
            get_daily_log(st.session_state.current_user_id, selected_date)
        if sel_dl:
            tc_d    = sel_dl.get("total_calories") or 0
            tp_d    = sel_dl.get("total_protein")  or 0
            tcarb_d = sel_dl.get("total_carbs")    or 0
            tf_d    = sel_dl.get("total_fats")     or 0
            # Use stored targets if available (they may differ from current)
            t_cal_d  = sel_dl.get("calorie_target")  or t_cal_d
            t_pro_d  = sel_dl.get("protein_target")  or t_pro_d
            t_carb_d = sel_dl.get("carbs_target")    or t_carb_d
            t_fat_d  = sel_dl.get("fats_target")     or t_fat_d
        else:
            tc_d = tp_d = tcarb_d = tf_d = 0

        rem_d = max(t_cal_d - tc_d, 0)
        cpct  = tc_d    / t_cal_d  * 100 if t_cal_d  > 0 else 0
        ppct  = tp_d    / t_pro_d  * 100 if t_pro_d  > 0 else 0
        capct = tcarb_d / t_carb_d * 100 if t_carb_d > 0 else 0
        fpct  = tf_d    / t_fat_d  * 100 if t_fat_d  > 0 else 0

        CF = 188.5
        MF = 175.93
        ca  = min(cpct  / 100 * CF, CF)
        pa  = min(ppct  / 100 * MF, MF)
        caa = min(capct / 100 * MF, MF)
        fa  = min(fpct  / 100 * MF, MF)

        cs  = "#ff1744" if cpct  >= 100 else "#00e676"
        ce  = "#ff6b6b" if cpct  >= 100 else "#29b6f6"
        pc  = "#ff4444" if ppct  >= 100 else "#FFC107"
        cc2 = "#ff4444" if capct >= 100 else "#00e676"
        fc  = "#ff4444" if fpct  >= 100 else "#29b6f6"

        # "kcal on this day" sub-label in arc
        arc_sublabel = "kcal this day"

        ring_html = (
            f"<div style='background:#0F1824;border:1px solid #1A2B40;"
            f"border-radius:14px;padding:16px;'>"
            f"<div style='display:flex;justify-content:center;"
            f"align-items:center;margin-bottom:10px;position:relative;'>"
            f"<svg width='150' height='100' viewBox='0 0 160 100'>"
            f"<path d='M 20 90 A 60 60 0 0 1 140 90' fill='none' "
            f"stroke='#1E293B' stroke-width='13' stroke-linecap='round'/>"
            f"<defs><linearGradient id='cg2' x1='0%' y1='0%' "
            f"x2='100%' y2='0%'>"
            f"<stop offset='0%' stop-color='{cs}'/>"
            f"<stop offset='100%' stop-color='{ce}'/>"
            f"</linearGradient></defs>"
            f"<path d='M 20 90 A 60 60 0 0 1 140 90' fill='none' "
            f"stroke='url(#cg2)' stroke-width='13' stroke-linecap='round' "
            f"stroke-dasharray='{ca:.1f} 188.5'/>"
            f"<text x='80' y='62' text-anchor='middle' fill='white' "
            f"font-size='17' font-weight='bold'>{tc_d:.0f}</text>"
            f"<text x='80' y='73' text-anchor='middle' fill='#64748b' "
            f"font-size='8'>{arc_sublabel}</text>"
            f"<text x='80' y='86' text-anchor='middle' fill='{cs}' "
            f"font-size='9' font-weight='bold'>{cpct:.0f}% of target</text>"
            f"</svg></div>"
            f"<div style='display:flex;justify-content:space-around;"
            f"text-align:center;margin-bottom:12px;'>"
            f"<div><div style='font-size:9px;color:#64748b;'>Consumed</div>"
            f"<div style='font-size:14px;font-weight:700;color:{cs};'>"
            f"{tc_d:.0f} kcal</div></div>"
            f"<div><div style='font-size:9px;color:#64748b;'>Remaining</div>"
            f"<div style='font-size:14px;font-weight:700;color:{ce};'>"
            f"{rem_d:.0f} kcal</div></div>"
            f"</div>"
            f"<div style='display:flex;justify-content:space-around;'>"
        )
        for label, val, tgt, arc, color in [
            ("Protein",  tp_d,    t_pro_d,  pa,  pc),
            ("Carbs",    tcarb_d, t_carb_d, caa, cc2),
            ("Fats",     tf_d,    t_fat_d,  fa,  fc),
        ]:
            ring_html += (
                f"<div style='text-align:center;'>"
                f"<div style='font-size:8px;color:#64748b;letter-spacing:1px;'>"
                f"{label.upper()}</div>"
                f"<svg width='54' height='54' viewBox='0 0 54 54'>"
                f"<circle cx='27' cy='27' r='20' fill='none' "
                f"stroke='#1E293B' stroke-width='6'/>"
                f"<circle cx='27' cy='27' r='20' fill='none' "
                f"stroke='{color}' stroke-width='6' stroke-linecap='round'"
                f" stroke-dasharray='{arc:.1f} 1000' "
                f"transform='rotate(-90 27 27)'/>"
                f"<text x='27' y='31' text-anchor='middle' fill='{color}' "
                f"font-size='9' font-weight='bold'>{val:.0f}g</text>"
                f"</svg>"
                f"<div style='font-size:9px;color:#334155;'>/ {tgt:.0f}g</div>"
                f"</div>"
            )
        ring_html += "</div></div>"
        st.markdown(ring_html, unsafe_allow_html=True)

        # ── Day Insight — factual, data-driven, no AI needed ──
        try:
            glance_dt = datetime.fromisoformat(selected_date)
            try:
                glance_label = glance_dt.strftime("%-d %b") + " at a Glance"
            except ValueError:
                glance_label = glance_dt.strftime("%d %b").lstrip("0") + " at a Glance"
        except Exception:
            glance_label = f"{selected_date} at a Glance"

        st.markdown(
            f"<div style='margin-top:12px;font-size:10px;font-weight:700;"
            f"color:#94A3B8;letter-spacing:1.5px;text-transform:uppercase;"
            f"margin-bottom:6px;'>📊 {glance_label}</div>",
            unsafe_allow_html=True
        )

        # Build insights — purely about this selected day vs its targets
        insights = []

        # ── Calorie insight ──
        if tc_d > 0:
            if cpct > 115:
                over_amt = tc_d - t_cal_d
                insights.append({
                    "icon": "🔴",
                    "text": (f"Ate {tc_d:.0f} kcal — {over_amt:.0f} kcal "
                             f"over the {t_cal_d:.0f} kcal target ({cpct:.0f}%).")
                })
            elif cpct > 100:
                over_amt = tc_d - t_cal_d
                insights.append({
                    "icon": "🟡",
                    "text": (f"Slightly over target — {tc_d:.0f} kcal consumed, "
                             f"{over_amt:.0f} kcal above the {t_cal_d:.0f} kcal goal.")
                })
            elif cpct >= 85:
                insights.append({
                    "icon": "🟢",
                    "text": (f"Calorie target hit — {tc_d:.0f} of {t_cal_d:.0f} kcal "
                             f"consumed ({cpct:.0f}%).")
                })
            else:
                rem = t_cal_d - tc_d
                insights.append({
                    "icon": "🟡",
                    "text": (f"Under target — {tc_d:.0f} kcal consumed, "
                             f"{rem:.0f} kcal short of the {t_cal_d:.0f} kcal goal.")
                })
        else:
            insights.append({
                "icon": "⚪",
                "text": "No meals logged on this day."
            })

        # ── Protein insight ──
        if tp_d > 0 and t_pro_d > 0:
            if ppct >= 90:
                insights.append({
                    "icon": "✅",
                    "text": (f"Protein target met — {tp_d:.0f}g of {t_pro_d:.0f}g "
                             f"({ppct:.0f}%).")
                })
            else:
                gap = t_pro_d - tp_d
                insights.append({
                    "icon": "⚠️",
                    "text": (f"Protein came up {gap:.0f}g short — "
                             f"{tp_d:.0f}g of {t_pro_d:.0f}g target ({ppct:.0f}%).")
                })

        # ── Carb insight ──
        if tcarb_d > 0 and t_carb_d > 0:
            if capct > 115:
                over_c = tcarb_d - t_carb_d
                insights.append({
                    "icon": "🍚",
                    "text": (f"Carbs ran high — {tcarb_d:.0f}g consumed, "
                             f"{over_c:.0f}g above the {t_carb_d:.0f}g target.")
                })
            elif capct >= 80:
                insights.append({
                    "icon": "🌾",
                    "text": (f"Carb intake balanced — {tcarb_d:.0f}g "
                             f"of {t_carb_d:.0f}g target ({capct:.0f}%).")
                })

        # ── Fat insight ──
        if tf_d > 0 and t_fat_d > 0:
            if fpct > 120:
                over_f = tf_d - t_fat_d
                insights.append({
                    "icon": "🧈",
                    "text": (f"Fat intake high — {tf_d:.0f}g consumed, "
                             f"{over_f:.0f}g above the {t_fat_d:.0f}g target.")
                })

        # ── Energy insight (if logged) ──
        day_energy = sel_dl.get("energy_score") if sel_dl else None
        if day_energy is not None:
            energy_labels = {
                1: "😴 Exhausted",
                2: "😔 Low energy",
                3: "😐 Okay",
                4: "😊 Good energy",
                5: "⚡ Peak energy"
            }
            e_label = energy_labels.get(day_energy, str(day_energy))
            insights.append({
                "icon": "⚡",
                "text": f"Energy logged: {e_label} ({day_energy}/5)."
            })

        # ── Render insights ──
        for ins in insights:
            st.markdown(
                f"<div style='display:flex;align-items:flex-start;"
                f"gap:8px;background:#0D1928;border-radius:8px;"
                f"padding:8px 11px;margin-bottom:6px;'>"
                f"<span style='font-size:13px;flex-shrink:0;"
                f"margin-top:1px;'>{ins['icon']}</span>"
                f"<span style='font-size:11px;color:#94A3B8;"
                f"line-height:1.5;'>{ins['text']}</span>"
                f"</div>",
                unsafe_allow_html=True
            )

    # ── COL 3: Week Stats ──
    with dash_col3:
        st.markdown("**📈 Week Stats**")

        days_logged = sum(
            1 for d in daily_logs_list
            if (d.get("total_calories") or 0) > 0)
        days_on_target = sum(
            1 for d in daily_logs_list
            if 85 <= (d.get("calorie_adherence_pct") or 0) <= 110)
        days_over = sum(
            1 for d in daily_logs_list
            if (d.get("calorie_adherence_pct") or 0) > 110)

        pro_days_hit = 0
        for d in daily_logs_list:
            pt = d.get("protein_target") or user["target_protein"]
            pa = d.get("total_protein") or 0
            if pt > 0 and pa / pt >= 0.8:
                pro_days_hit += 1

        energy_scores = [d.get("energy_score") for d in daily_logs_list
                         if d.get("energy_score") is not None]
        avg_energy = sum(energy_scores) / len(energy_scores) \
            if energy_scores else None

        latest_w = get_latest_weight(st.session_state.current_user_id)

        def stat_row(label, value, sub, bar_pct, bar_color):
            return (
                f"<div style='background:#111827;border-radius:8px;"
                f"padding:7px 10px;margin-bottom:6px;'>"
                f"<div style='font-size:9px;color:#94A3B8;margin-bottom:1px;'>"
                f"{label}</div>"
                f"<div style='display:flex;align-items:center;"
                f"justify-content:space-between;'>"
                f"<div style='font-size:14px;font-weight:700;"
                f"color:{bar_color};'>{value}</div>"
                f"<div style='font-size:9px;color:#334155;"
                f"font-family:monospace;'>{sub}</div>"
                f"</div>"
                f"<div style='height:3px;background:#1E293B;"
                f"border-radius:2px;margin-top:4px;overflow:hidden;'>"
                f"<div style='height:100%;width:{min(bar_pct,100):.0f}%;"
                f"background:{bar_color};border-radius:2px;'></div>"
                f"</div></div>"
            )

        stats_html = ""
        stats_html += stat_row(
            "Logging Streak",
            f"{days_logged} days",
            f"{days_logged}/7 days",
            days_logged / 7 * 100,
            "#38BDF8"
        )
        stats_html += stat_row(
            "Calorie Goal Hit",
            f"{days_on_target} days",
            f"{days_on_target}/7 days",
            days_on_target / 7 * 100,
            "#00C9A7"
        )
        stats_html += stat_row(
            "Protein Goal Hit",
            f"{pro_days_hit} days",
            f"{pro_days_hit}/7 days",
            pro_days_hit / 7 * 100,
            "#A78BFA"
        )
        if avg_energy is not None:
            energy_emojis = {1: "😴", 2: "😔", 3: "😐", 4: "😊", 5: "⚡"}
            e_icon = energy_emojis.get(round(avg_energy), "😐")
            stats_html += stat_row(
                "Avg Energy Score",
                f"{e_icon} {avg_energy:.1f}/5",
                f"{len(energy_scores)} days logged",
                avg_energy / 5 * 100,
                "#F59E0B"
            )
        if latest_w:
            try:
                wdt = datetime.fromisoformat(latest_w['log_date'])
                try:
                    w_date_label = wdt.strftime("%-d %b")
                except ValueError:
                    w_date_label = wdt.strftime("%d %b").lstrip("0")
            except Exception:
                w_date_label = latest_w['log_date']
            stats_html += stat_row(
                "Latest Weight",
                f"{latest_w['weight_kg']} kg",
                f"on {w_date_label}",
                50,
                "#22C55E"
            )
        else:
            stats_html += (
                "<div style='background:#111827;border-radius:9px;"
                "padding:10px 12px;margin-bottom:8px;"
                "font-size:10px;color:#334155;'>"
                "⚖️ No weight logged yet — use sidebar to log</div>"
            )

        # Goal pills
        stats_html += (
            f"<div style='display:flex;gap:6px;margin-top:4px;'>"
            f"<div style='flex:1;background:#111827;border-radius:8px;"
            f"padding:8px 5px;text-align:center;'>"
            f"<div style='font-size:12px;'>📋</div>"
            f"<div style='font-size:8px;color:#94A3B8;letter-spacing:.8px;'>"
            f"LOGGED</div>"
            f"<div style='font-size:14px;font-weight:700;"
            f"color:#38BDF8;'>{days_logged}/7</div>"
            f"</div>"
            f"<div style='flex:1;background:#111827;border-radius:8px;"
            f"padding:8px 5px;text-align:center;'>"
            f"<div style='font-size:12px;'>🔥</div>"
            f"<div style='font-size:8px;color:#94A3B8;letter-spacing:.8px;'>"
            f"ON TARGET</div>"
            f"<div style='font-size:14px;font-weight:700;"
            f"color:#00C9A7;'>{days_on_target}/7</div>"
            f"</div>"
            f"<div style='flex:1;background:#111827;border-radius:8px;"
            f"padding:8px 5px;text-align:center;'>"
            f"<div style='font-size:12px;'>⚠️</div>"
            f"<div style='font-size:8px;color:#94A3B8;letter-spacing:.8px;'>"
            f"OVER</div>"
            f"<div style='font-size:14px;font-weight:700;"
            f"color:#EF4444;'>{days_over}/7</div>"
            f"</div>"
            f"</div>"
        )

        st.markdown(stats_html, unsafe_allow_html=True)

        # ── Weekly Coach Suggestions ──
        st.markdown(
            "<div style='margin-top:10px;font-size:9px;font-weight:700;"
            "color:#94A3B8;letter-spacing:1.5px;text-transform:uppercase;"
            "margin-bottom:6px;'>🤖 Weekly Coach</div>",
            unsafe_allow_html=True
        )
        week_suggestions = get_weekly_suggestions(user, daily_logs_list)
        _WSTYLES = {
            "warning": ("rgba(255,184,64,0.08)", "rgba(255,184,64,0.25)",
                        "#C8933A", "⚠️"),
            "success": ("rgba(0,229,160,0.08)", "rgba(0,229,160,0.25)",
                        "#00A87A", "✅"),
            "info":    ("rgba(77,168,255,0.08)", "rgba(77,168,255,0.25)",
                        "#3A80C8", "💡"),
        }
        ws_html = ""
        for s in week_suggestions[:2]:
            bg, border, color, icon = _WSTYLES.get(
                s.get("type", "info"), _WSTYLES["info"])
            # Trim to first sentence only to keep compact
            msg = s.get("message", "")
            first_sentence = msg.split(".")[0].strip()
            if first_sentence:
                first_sentence += "."
            ws_html += (
                f"<div style='border-radius:6px;padding:6px 9px;"
                f"margin-bottom:5px;border:1px solid {border};"
                f"background:{bg};display:flex;gap:7px;"
                f"align-items:flex-start;'>"
                f"<span style='font-size:11px;flex-shrink:0;"
                f"margin-top:1px;'>{icon}</span>"
                f"<span style='font-size:10px;color:{color};"
                f"line-height:1.4;'>{first_sentence}</span>"
                f"</div>"
            )
        st.markdown(ws_html, unsafe_allow_html=True)

    st.divider()

    # ── Trends section ──
    st.markdown(
        "<div style='font-size:11px;font-weight:700;letter-spacing:1.5px;"
        "text-transform:uppercase;color:#00C9A7;display:flex;align-items:center;"
        "gap:8px;margin-bottom:16px;'>"
        "<span style='width:7px;height:7px;border-radius:50%;"
        "background:#00C9A7;display:inline-block;'></span>"
        "📊 Trends</div>",
        unsafe_allow_html=True
    )

    # ── Row 1: Calorie history + Protein history (week-synced) ──
    macro_col1, macro_col2 = st.columns(2)

    # Build labels and values from daily_logs_list (already week-offset-aware)
    def _day_label(iso):
        try:
            return datetime.fromisoformat(iso).strftime("%a")
        except Exception:
            return iso

    week_day_labels = [_day_label(d) for d in week_dates]
    week_cal_vals   = []
    week_pro_vals   = []
    for d in week_dates:
        dl = daily_logs_map.get(d)
        week_cal_vals.append(round(dl["total_calories"], 1) if dl and dl.get("total_calories") else 0)
        week_pro_vals.append(round(dl["total_protein"], 1)  if dl and dl.get("total_protein")  else 0)

    t_cal_w = user["target_calories"]
    t_pro_w = user["target_protein"]

    labels_json_w  = str(week_day_labels).replace("'", '"')
    cal_vals_json  = str(week_cal_vals)
    pro_vals_json  = str(week_pro_vals)

    # Bar colors for calories: green ≥85%, amber ≥60%, red <60%
    cal_bg = "[" + ",".join(
        f"'rgba(0,229,160,0.7)'"  if v >= t_cal_w * 0.85
        else f"'rgba(255,184,64,0.7)'" if v >= t_cal_w * 0.60
        else f"'rgba(255,75,107,0.7)'"
        for v in week_cal_vals) + "]"
    # Bar colors for protein: amber ≥80%, red <80%
    pro_bg = "[" + ",".join(
        f"'rgba(255,184,64,0.75)'" if v >= t_pro_w * 0.80
        else f"'rgba(255,75,107,0.7)'"
        for v in week_pro_vals) + "]"

    with macro_col1:
        # ── Calorie stats for the insight row ──
        logged_cal_days = [v for v in week_cal_vals if v > 0]
        avg_cal_w   = round(sum(logged_cal_days) / len(logged_cal_days)) \
                      if logged_cal_days else 0
        days_cal_hit = sum(1 for v in week_cal_vals if v >= t_cal_w * 0.85)
        best_cal_day = max(week_cal_vals) if week_cal_vals else 0
        cal_vs_target = avg_cal_w - t_cal_w

        if cal_vs_target >= 0:
            cal_delta_str = f"+{cal_vs_target:.0f} kcal avg vs target"
            cal_delta_col = "#FF4B6B"
        else:
            cal_delta_str = f"{cal_vs_target:.0f} kcal avg vs target"
            cal_delta_col = "#FFB840"

        cal_html = f"""
<div style="background:#0D1420;border:1px solid #1C2738;border-radius:12px;padding:14px 16px 10px;">
  <div style="font-size:10px;font-weight:700;letter-spacing:1px;text-transform:uppercase;
              color:#4DA8FF;display:flex;align-items:center;gap:6px;margin-bottom:10px;">
    <span style="width:6px;height:6px;border-radius:50%;background:#4DA8FF;display:inline-block;"></span>
    7-Day Calorie History
  </div>
  <div style="display:flex;gap:14px;margin-bottom:8px;flex-wrap:wrap;">
    <div style="display:flex;align-items:center;gap:5px;font-size:11px;color:#7E8FA8;">
      <div style="width:10px;height:10px;background:rgba(0,229,160,0.7);border-radius:2px;"></div>On target (≥85%)
    </div>
    <div style="display:flex;align-items:center;gap:5px;font-size:11px;color:#7E8FA8;">
      <div style="width:10px;height:10px;background:rgba(255,184,64,0.7);border-radius:2px;"></div>Near target
    </div>
    <div style="display:flex;align-items:center;gap:5px;font-size:11px;color:#7E8FA8;">
      <div style="width:10px;height:10px;background:rgba(255,75,107,0.7);border-radius:2px;"></div>Off target
    </div>
  </div>
  <div style="position:relative;height:180px;">
    <canvas id="calHistChart"></canvas>
  </div>
  <div style="display:flex;gap:0;margin-top:10px;padding-top:10px;
              border-top:1px solid #1C2738;">
    <div style="flex:1;text-align:center;border-right:1px solid #1C2738;padding:0 4px;">
      <div style="font-size:15px;font-weight:700;color:#4DA8FF;">{avg_cal_w}</div>
      <div style="font-size:9px;color:#3A4A60;margin-top:2px;text-transform:uppercase;letter-spacing:.5px;">Avg kcal/day</div>
    </div>
    <div style="flex:1;text-align:center;border-right:1px solid #1C2738;padding:0 4px;">
      <div style="font-size:15px;font-weight:700;color:#00E5A0;">{days_cal_hit}<span style="font-size:10px;color:#3A4A60;">/7</span></div>
      <div style="font-size:9px;color:#3A4A60;margin-top:2px;text-transform:uppercase;letter-spacing:.5px;">Days on target</div>
    </div>
    <div style="flex:1;text-align:center;padding:0 4px;">
      <div style="font-size:15px;font-weight:700;color:{cal_delta_col};">{cal_delta_str.split(' ')[0]}</div>
      <div style="font-size:9px;color:#3A4A60;margin-top:2px;text-transform:uppercase;letter-spacing:.5px;">vs target</div>
    </div>
  </div>
</div>
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.js"></script>
<script>
(function(){{
  const C={{tick:{{color:'#7E8FA8',font:{{size:10}}}},grid:{{color:'rgba(28,39,56,0.8)'}}}};
  new Chart(document.getElementById('calHistChart'),{{
    type:'bar',
    data:{{
      labels:{labels_json_w},
      datasets:[
        {{data:{cal_vals_json},backgroundColor:{cal_bg},borderRadius:5,borderSkipped:false}},
        {{type:'line',data:Array(7).fill({t_cal_w:.0f}),
          borderColor:'rgba(255,75,107,0.7)',borderWidth:1.5,
          borderDash:[5,4],pointRadius:0,fill:false}}
      ]
    }},
    options:{{
      responsive:true,maintainAspectRatio:false,
      plugins:{{legend:{{display:false}},tooltip:{{callbacks:{{
        label:ctx=>ctx.datasetIndex===0?ctx.raw+' kcal':'Target: '+ctx.raw+' kcal'
      }}}}}},
      scales:{{
        x:{{ticks:C.tick,grid:C.grid}},
        y:{{ticks:{{...C.tick,callback:v=>v+' kcal'}},grid:C.grid,beginAtZero:true}}
      }}
    }}
  }});
}})();
</script>
"""
        components.html(cal_html, height=340)

    with macro_col2:
        # ── Protein stats ──
        logged_pro_days = [v for v in week_pro_vals if v > 0]
        avg_pro_w    = round(sum(logged_pro_days) / len(logged_pro_days)) \
                       if logged_pro_days else 0
        days_pro_hit = sum(1 for v in week_pro_vals if v >= t_pro_w * 0.80)
        pro_gap      = avg_pro_w - t_pro_w
        pro_gap_str  = f"+{pro_gap:.0f}g" if pro_gap >= 0 else f"{pro_gap:.0f}g"
        pro_gap_col  = "#00E5A0" if pro_gap >= 0 else "#FF4B6B"

        pro_html = f"""
<div style="background:#0D1420;border:1px solid #1C2738;border-radius:12px;padding:14px 16px 10px;">
  <div style="font-size:10px;font-weight:700;letter-spacing:1px;text-transform:uppercase;
              color:#FFB840;display:flex;align-items:center;gap:6px;margin-bottom:10px;">
    <span style="width:6px;height:6px;border-radius:50%;background:#FFB840;display:inline-block;"></span>
    7-Day Protein History
  </div>
  <div style="display:flex;gap:14px;margin-bottom:8px;flex-wrap:wrap;">
    <div style="display:flex;align-items:center;gap:5px;font-size:11px;color:#7E8FA8;">
      <div style="width:10px;height:10px;background:rgba(255,184,64,0.75);border-radius:2px;"></div>On target (>=80%)
    </div>
    <div style="display:flex;align-items:center;gap:5px;font-size:11px;color:#7E8FA8;">
      <div style="width:10px;height:10px;background:rgba(255,75,107,0.7);border-radius:2px;"></div>Below target
    </div>
  </div>
  <div style="position:relative;height:180px;">
    <canvas id="proHistChart"></canvas>
  </div>
  <div style="display:flex;gap:0;margin-top:10px;padding-top:10px;border-top:1px solid #1C2738;">
    <div style="flex:1;text-align:center;border-right:1px solid #1C2738;padding:0 4px;">
      <div style="font-size:15px;font-weight:700;color:#FFB840;">{avg_pro_w}g</div>
      <div style="font-size:9px;color:#3A4A60;margin-top:2px;text-transform:uppercase;letter-spacing:.5px;">Avg / day</div>
    </div>
    <div style="flex:1;text-align:center;border-right:1px solid #1C2738;padding:0 4px;">
      <div style="font-size:15px;font-weight:700;color:#00E5A0;">{days_pro_hit}<span style="font-size:10px;color:#3A4A60;font-weight:400;">/7</span></div>
      <div style="font-size:9px;color:#3A4A60;margin-top:2px;text-transform:uppercase;letter-spacing:.5px;">Days on target</div>
    </div>
    <div style="flex:1;text-align:center;padding:0 4px;">
      <div style="font-size:15px;font-weight:700;color:{pro_gap_col};">{pro_gap_str}</div>
      <div style="font-size:9px;color:#3A4A60;margin-top:2px;text-transform:uppercase;letter-spacing:.5px;">vs target</div>
    </div>
  </div>
</div>
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.js"></script>
<script>
(function(){{
  const C={{tick:{{color:'#7E8FA8',font:{{size:10}}}},grid:{{color:'rgba(28,39,56,0.8)'}}}};
  new Chart(document.getElementById('proHistChart'),{{
    type:'bar',
    data:{{
      labels:{labels_json_w},
      datasets:[
        {{data:{pro_vals_json},backgroundColor:{pro_bg},borderRadius:5,borderSkipped:false}},
        {{type:'line',data:Array(7).fill({t_pro_w:.0f}),
          borderColor:'rgba(255,75,107,0.7)',borderWidth:1.5,
          borderDash:[5,4],pointRadius:0,fill:false}}
      ]
    }},
    options:{{
      responsive:true,maintainAspectRatio:false,
      plugins:{{legend:{{display:false}},tooltip:{{callbacks:{{
        label:ctx=>ctx.datasetIndex===0?ctx.raw+'g protein':'Target: '+ctx.raw+'g'
      }}}}}},
      scales:{{
        x:{{ticks:C.tick,grid:C.grid}},
        y:{{ticks:{{...C.tick,callback:v=>v+'g'}},grid:C.grid,beginAtZero:true}}
      }}
    }}
  }});
}})();
</script>
"""
        components.html(pro_html, height=340)

    # ── Row 2: Weight trend + Energy chart ──
    chart_col1, chart_col2 = st.columns([1.5, 1])

    with chart_col1:
        st.markdown(
            "<div style='font-size:10px;font-weight:700;letter-spacing:1px;"
            "text-transform:uppercase;color:#FFB840;display:flex;align-items:center;"
            "gap:6px;margin-bottom:10px;'>"
            "<span style='width:6px;height:6px;border-radius:50%;"
            "background:#FFB840;display:inline-block;'></span>"
            "Weight Trend</div>",
            unsafe_allow_html=True
        )
        weight_history = get_weight_history(
            st.session_state.current_user_id, weeks=4)

        # Build 14-day date axis
        from datetime import date as _date, timedelta as _td
        date_range = [(_date.today() - _td(days=13 - i)).isoformat()
                      for i in range(14)]

        wt_map = {w["log_date"]: w["weight_kg"] for w in weight_history}
        chart_labels = []
        wt_vals_w    = []
        for d in date_range:
            try:
                lbl = datetime.fromisoformat(d).strftime("%b %-d")
            except ValueError:
                lbl = datetime.fromisoformat(d).strftime("%b %d").lstrip("0")
            chart_labels.append(lbl)
            wt_vals_w.append(wt_map.get(d))   # None if no weight logged

        # Snug y-axis around actual weight values
        known_wts = [v for v in wt_vals_w if v is not None]
        if known_wts:
            w_min = round(min(known_wts) - 0.4, 1)
            w_max = round(max(known_wts) + 0.4, 1)
        else:
            w_min = 60; w_max = 100

        # Weight insight stats
        wt_logs_count = len(known_wts)
        if len(known_wts) >= 2:
            wt_change = round(known_wts[-1] - known_wts[0], 1)
            wt_chg_str = f"+{wt_change} kg" if wt_change > 0 \
                         else f"{wt_change} kg" if wt_change < 0 else "No change"
            # colour based on goal
            if user["goal"] == "Weight Loss":
                wt_chg_col = "#00E5A0" if wt_change < 0 else "#FF4B6B"
            elif user["goal"] == "Muscle Gain":
                wt_chg_col = "#00E5A0" if wt_change > 0 else "#FFB840"
            else:
                wt_chg_col = "#FFB840"
        else:
            wt_chg_str = "N/A"
            wt_chg_col = "#3A4A60"
        wt_current_str = f"{known_wts[-1]} kg" if known_wts else "—"

        labels_json = str(chart_labels).replace("'", '"')
        wt_json     = "[" + ",".join(
            str(v) if v is not None else "null" for v in wt_vals_w) + "]"

        wt_html = f"""
<div style="background:#0D1420;border:1px solid #1C2738;border-radius:12px;padding:14px 16px 10px;">
  <div style="display:flex;gap:14px;margin-bottom:8px;flex-wrap:wrap;">
    <div style="display:flex;align-items:center;gap:6px;font-size:11px;color:#7E8FA8;">
      <div style="width:16px;height:3px;background:#FFB840;border-radius:2px;"></div>
      Weight (kg)
    </div>
    <div style="display:flex;align-items:center;gap:6px;font-size:11px;color:#7E8FA8;">
      <div style="width:16px;height:2px;background:rgba(77,168,255,0.6);
                  border-top:2px dashed rgba(77,168,255,0.6);"></div>
      Trend line
    </div>
  </div>
  <div style="position:relative;height:190px;">
    <canvas id="weightTrendChart"></canvas>
  </div>
  <div style="display:flex;gap:0;margin-top:10px;padding-top:10px;border-top:1px solid #1C2738;">
    <div style="flex:1;text-align:center;border-right:1px solid #1C2738;padding:0 4px;">
      <div style="font-size:15px;font-weight:700;color:#FFB840;">{wt_current_str}</div>
      <div style="font-size:9px;color:#3A4A60;margin-top:2px;text-transform:uppercase;letter-spacing:.5px;">Current</div>
    </div>
    <div style="flex:1;text-align:center;border-right:1px solid #1C2738;padding:0 4px;">
      <div style="font-size:15px;font-weight:700;color:{wt_chg_col};">{wt_chg_str}</div>
      <div style="font-size:9px;color:#3A4A60;margin-top:2px;text-transform:uppercase;letter-spacing:.5px;">14-day change</div>
    </div>
    <div style="flex:1;text-align:center;padding:0 4px;">
      <div style="font-size:15px;font-weight:700;color:#4DA8FF;">{wt_logs_count}</div>
      <div style="font-size:9px;color:#3A4A60;margin-top:2px;text-transform:uppercase;letter-spacing:.5px;">Weigh-ins</div>
    </div>
  </div>
</div>
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.js"></script>
<script>
(function(){{
  const C={{
    tick:{{color:'#7E8FA8',font:{{size:10,family:'DM Mono'}}}},
    grid:{{color:'rgba(28,39,56,0.8)'}}
  }};
  const wts = {wt_json};

  // Compute simple linear trendline over non-null points
  const pts = wts.map((v,i)=>v!==null?{{x:i,y:v}}:null).filter(Boolean);
  let trendData = Array({len(wt_vals_w)}).fill(null);
  if(pts.length >= 2){{
    const n=pts.length, sx=pts.reduce((s,p)=>s+p.x,0), sy=pts.reduce((s,p)=>s+p.y,0);
    const sxy=pts.reduce((s,p)=>s+p.x*p.y,0), sx2=pts.reduce((s,p)=>s+p.x*p.x,0);
    const m=(n*sxy-sx*sy)/(n*sx2-sx*sx), b=(sy-m*sx)/n;
    trendData=Array.from({{length:{len(wt_vals_w)}}},(_,i)=>Math.round((m*i+b)*100)/100);
  }}

  new Chart(document.getElementById('weightTrendChart'),{{
    type:'line',
    data:{{
      labels:{labels_json},
      datasets:[
        {{
          label:'Weight (kg)',
          data:wts,
          borderColor:'#FFB840',
          backgroundColor:'rgba(255,184,64,0.08)',
          fill:true,
          tension:0.4,
          pointRadius:wts.map(v=>v!==null?5:0),
          pointBackgroundColor:'#FFB840',
          pointBorderColor:'#0D1420',
          pointBorderWidth:2,
          spanGaps:true
        }},
        {{
          label:'Trend',
          data:trendData,
          borderColor:'rgba(77,168,255,0.5)',
          borderWidth:1.5,
          borderDash:[5,4],
          pointRadius:0,
          fill:false,
          tension:0
        }}
      ]
    }},
    options:{{
      responsive:true,
      maintainAspectRatio:false,
      plugins:{{legend:{{display:false}}}},
      scales:{{
        x:{{ticks:{{...C.tick,maxRotation:45}},grid:C.grid}},
        y:{{
          min:{w_min},max:{w_max},
          ticks:{{...C.tick,callback:v=>v+' kg'}},
          grid:C.grid
        }}
      }}
    }}
  }});
}})();
</script>
"""
        components.html(wt_html, height=340)

    with chart_col2:
        st.markdown(
            "<div style='font-size:10px;font-weight:700;letter-spacing:1px;"
            "text-transform:uppercase;color:#00C9A7;display:flex;align-items:center;"
            "gap:6px;margin-bottom:10px;'>"
            "<span style='width:6px;height:6px;border-radius:50%;"
            "background:#00C9A7;display:inline-block;'></span>"
            "Energy vs Macro Goals</div>",
            unsafe_allow_html=True
        )
        energy_data = get_energy_history(
            st.session_state.current_user_id, days=7)

        if energy_data:
            def fmt_day(d):
                try:
                    return datetime.fromisoformat(d).strftime("%a")
                except Exception:
                    return d

            labels_e = [fmt_day(d["log_date"]) for d in energy_data]
            adh_e    = [round(d.get("calorie_adherence_pct") or 0, 1)
                        for d in energy_data]
            # None → null in JS; present values as numbers
            energy_e = [d.get("energy_score") for d in energy_data]
            energy_js = [str(v) if v is not None else "null"
                         for v in energy_e]
            dot_colors = []
            for v in energy_e:
                if v is None:
                    dot_colors.append("'#4A5568'")
                elif v >= 5:
                    dot_colors.append("'#00C9A7'")
                elif v >= 4:
                    dot_colors.append("'#22C55E'")
                elif v >= 3:
                    dot_colors.append("'#F59E0B'")
                else:
                    dot_colors.append("'#EF4444'")

            labels_json  = str(labels_e).replace("'", '"')
            adh_json     = str(adh_e)
            energy_json  = "[" + ",".join(energy_js) + "]"
            dotcol_json  = "[" + ",".join(dot_colors) + "]"

            # Energy insight stats
            valid_e = [v for v in energy_e if v is not None]
            avg_energy_val = sum(valid_e) / len(valid_e) if valid_e else None
            avg_energy_str = f"{avg_energy_val:.1f}/5" if avg_energy_val else "—"
            valid_adh = [v for v in adh_e if v > 0]
            avg_adh_str = f"{sum(valid_adh)/len(valid_adh):.0f}" \
                          if valid_adh else "—"
            peak_e = max(valid_e) if valid_e else None
            peak_e_labels = {1:"😴 1",2:"😔 2",3:"😐 3",4:"😊 4",5:"⚡ 5"}
            peak_e_str = peak_e_labels.get(peak_e, "—") if peak_e else "—"
            peak_e_col = "#00E5A0" if peak_e and peak_e >= 4 \
                         else "#FFB840" if peak_e and peak_e == 3 else "#FF4B6B"

            chart_html = f"""
<div style="background:#0D1420;border:1px solid #1C2738;border-radius:12px;padding:14px 16px 10px;">
  <div style="position:relative;height:180px;">
    <canvas id="energyChart"></canvas>
  </div>
  <div style="display:flex;gap:14px;margin-top:8px;flex-wrap:wrap;">
    <div style="display:flex;align-items:center;gap:5px;font-size:11px;color:#7E8FA8;">
      <div style="width:14px;height:10px;background:rgba(127,119,221,0.45);
                  border:1px solid #8B72FF;border-radius:2px;"></div>
      Calorie adherence %
    </div>
    <div style="display:flex;align-items:center;gap:6px;font-size:11px;color:#7E8FA8;">
      <div style="width:16px;height:3px;background:#F59E0B;border-radius:2px;"></div>
      Energy (1–5)
    </div>
  </div>
  <div style="display:flex;gap:0;margin-top:10px;padding-top:10px;border-top:1px solid #1C2738;">
    <div style="flex:1;text-align:center;border-right:1px solid #1C2738;padding:0 4px;">
      <div style="font-size:15px;font-weight:700;color:#F59E0B;">{avg_energy_str}</div>
      <div style="font-size:9px;color:#3A4A60;margin-top:2px;text-transform:uppercase;letter-spacing:.5px;">Avg energy</div>
    </div>
    <div style="flex:1;text-align:center;border-right:1px solid #1C2738;padding:0 4px;">
      <div style="font-size:15px;font-weight:700;color:#8B72FF;">{avg_adh_str}%</div>
      <div style="font-size:9px;color:#3A4A60;margin-top:2px;text-transform:uppercase;letter-spacing:.5px;">Avg adherence</div>
    </div>
    <div style="flex:1;text-align:center;padding:0 4px;">
      <div style="font-size:15px;font-weight:700;color:{peak_e_col};">{peak_e_str}</div>
      <div style="font-size:9px;color:#3A4A60;margin-top:2px;text-transform:uppercase;letter-spacing:.5px;">Best day</div>
    </div>
  </div>
</div>
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.js"></script>
<script>
(function(){{
  const C={{
    tick:{{color:'#7E8FA8',font:{{size:10,family:'DM Mono'}}}},
    grid:{{color:'rgba(28,39,56,0.8)'}}
  }};
  const rawAdh = {adh_json};
  // Cap at 100 so overshot days don't burst out of chart
  const adh = rawAdh.map(v => Math.min(v, 100));
  const energy = {energy_json};
  const dotCols = {dotcol_json};

  new Chart(document.getElementById('energyChart'), {{
    data: {{
      labels: {labels_json},
      datasets: [
        {{
          type: 'bar',
          label: 'Calorie adherence %',
          data: adh,
          backgroundColor: 'rgba(139,114,255,0.30)',
          borderColor: '#8B72FF',
          borderWidth: 1,
          borderRadius: 4,
          yAxisID: 'y2'
        }},
        {{
          type: 'line',
          label: 'Energy (1–5)',
          data: energy,
          borderColor: '#F59E0B',
          borderWidth: 2.5,
          pointBackgroundColor: dotCols,
          pointBorderColor: '#0D1420',
          pointBorderWidth: 2,
          pointRadius: 5,
          tension: 0.35,
          yAxisID: 'y1',
          spanGaps: true
        }}
      ]
    }},
    options: {{
      responsive: true,
      maintainAspectRatio: false,
      plugins: {{ legend: {{ display: false }} }},
      scales: {{
        y1: {{
          position: 'left',
          min: 0, max: 6,
          ticks: {{
            ...C.tick,
            stepSize: 1,
            callback: v => ['','😴','😔','😐','😊','⚡'][v] || ''
          }},
          grid: C.grid
        }},
        y2: {{
          position: 'right',
          min: 0, max: 110,
          ticks: {{
            ...C.tick,
            stepSize: 25,
            callback: v => v + '%'
          }},
          grid: {{ display: false }}
        }},
        x: {{ ticks: C.tick, grid: C.grid }}
      }}
    }}
  }});
}})();
</script>
"""
            components.html(chart_html, height=320)

        else:
            st.markdown(
                "<div style='background:#0F1824;border-radius:10px;"
                "padding:40px;text-align:center;color:#334155;font-size:12px;'>"
                "No data yet — log meals and energy scores</div>",
                unsafe_allow_html=True
            )

        # Coach insight on energy
        if energy_data:
            hit_days_e = [d for d in energy_data
                          if 85 <= (d.get("calorie_adherence_pct") or 0) <= 115
                          and d.get("energy_score") is not None]
            miss_days_e = [d for d in energy_data
                           if ((d.get("calorie_adherence_pct") or 0) < 70
                               or (d.get("calorie_adherence_pct") or 0) > 120)
                           and d.get("energy_score") is not None]
            if hit_days_e and miss_days_e:
                hit_avg  = sum(d["energy_score"] for d in hit_days_e) / len(hit_days_e)
                miss_avg = sum(d["energy_score"] for d in miss_days_e) / len(miss_days_e)
                st.markdown(
                    f"<div style='font-size:11px;color:#7E8FA8;margin-top:6px;'>"
                    f"Energy averages <strong style='color:#F59E0B'>{hit_avg:.1f}/5</strong>"
                    f" on target days vs "
                    f"<strong style='color:#FF4B6B'>{miss_avg:.1f}/5</strong>"
                    f" on off-track days.</div>",
                    unsafe_allow_html=True
                )

# ─────────────────────────────────────────────
# TAB 3 — AI COACH
# ─────────────────────────────────────────────
with tab3:
    st.markdown(f"### 🤖 AI Coach — {user['name']}")
    st.caption(f"Personalised for: {user['goal']}")

    today_meals_coach = get_today_meals(
        st.session_state.current_user_id)
    frequent_coach = get_frequent_foods(
        st.session_state.current_user_id, limit=5)

    # ── Gemini-powered suggestions — cached per user+week so reruns don't re-call ──
    suggestions_key = (f"coach_suggestions_"
                       f"{st.session_state.current_user_id}_"
                       f"{st.session_state.week_offset}")
    if suggestions_key not in st.session_state:
        with st.spinner("Analysing your data..."):
            st.session_state[suggestions_key] = get_gemini_coach_suggestions(
                user, today_meals_coach, daily_logs_list,
                week_summary, frequent_coach)
    suggestions = st.session_state[suggestions_key]

    # ── Render suggestions as colour-coded cards matching HTML reference ──
    SUGGESTION_STYLES = {
        "warning": {
            "bg":     "rgba(255,184,64,0.08)",
            "border": "rgba(255,184,64,0.25)",
            "color":  "#C8933A",
            "icon":   "⚠️",
        },
        "success": {
            "bg":     "rgba(0,229,160,0.08)",
            "border": "rgba(0,229,160,0.25)",
            "color":  "#00A87A",
            "icon":   "✅",
        },
        "info": {
            "bg":     "rgba(77,168,255,0.08)",
            "border": "rgba(77,168,255,0.25)",
            "color":  "#3A80C8",
            "icon":   "💡",
        },
    }

    cards_html = ""
    for s in suggestions:
        stype = s.get("type", "info")
        msg   = s.get("message", "")
        st_   = SUGGESTION_STYLES.get(stype, SUGGESTION_STYLES["info"])
        cards_html += f"""
<div style="border-radius:8px;padding:10px 14px;margin-bottom:10px;
            border:1px solid {st_['border']};
            background:{st_['bg']};
            display:flex;gap:10px;align-items:flex-start;">
  <span style="font-size:15px;flex-shrink:0;margin-top:1px;">{st_['icon']}</span>
  <span style="font-size:13px;line-height:1.55;color:{st_['color']};">{msg}</span>
</div>"""

    st.markdown(cards_html, unsafe_allow_html=True)

    st.divider()
    st.markdown("### 📈 Goal Progress Summary")

    today_cal_c = sum(m["calories"] for m in today_meals_coach)
    today_pro_c = sum(m["protein"] for m in today_meals_coach)
    t_cal_c     = user["target_calories"]
    t_pro_c     = user["target_protein"]

    cal_pct_c   = min(today_cal_c / t_cal_c, 1.0) if t_cal_c > 0 else 0
    pro_pct_c   = min(today_pro_c / t_pro_c, 1.0) if t_pro_c > 0 else 0
    cal_rem_c   = max(t_cal_c - today_cal_c, 0)
    pro_rem_c   = max(t_pro_c - today_pro_c, 0)
    cal_pct_disp = f"{cal_pct_c*100:.0f}%"
    pro_pct_disp = f"{pro_pct_c*100:.0f}%"

    col_a, col_b = st.columns(2)

    with col_a:
        cal_gauge_html = f"""
<div style="background:#0D1420;border:1px solid #1C2738;border-radius:12px;padding:16px;">
  <div style="font-size:10px;font-weight:700;letter-spacing:1px;text-transform:uppercase;
              color:#00E5A0;display:flex;align-items:center;gap:6px;margin-bottom:12px;">
    <span style="width:6px;height:6px;border-radius:50%;background:#00E5A0;
                 display:inline-block;"></span>
    Today's Calories
  </div>
  <div style="display:flex;align-items:center;justify-content:center;padding:4px 0;">
    <canvas id="gaugeCalories" width="220" height="130"></canvas>
  </div>
  <div style="text-align:center;margin-top:-8px;">
    <div style="font-size:24px;font-weight:800;color:#E2E8F6;">
      {today_cal_c:,.0f}
    </div>
    <div style="font-size:11px;color:#7E8FA8;margin-top:2px;">
      of {t_cal_c:,.0f} kcal target
    </div>
    <div style="font-size:12px;font-weight:600;margin-top:5px;
                color:{'#00E5A0' if cal_pct_c < 1 else '#FF4B6B'};">
      {cal_pct_disp} — {cal_rem_c:,.0f} kcal {'remaining' if cal_rem_c > 0 else 'exceeded'}
    </div>
  </div>
</div>
<script>
(function(){{
  const canvas = document.getElementById('gaugeCalories');
  if(!canvas) return;
  const ctx = canvas.getContext('2d');
  const W=canvas.width, H=canvas.height, cx=W/2, cy=H-10, r=80;
  const pct = {cal_pct_c:.4f};
  const startAngle = Math.PI, endAngle = 2*Math.PI;
  const valAngle = startAngle + pct * Math.PI;
  ctx.beginPath(); ctx.arc(cx,cy,r,startAngle,endAngle);
  ctx.strokeStyle='#161E2E'; ctx.lineWidth=14; ctx.lineCap='round'; ctx.stroke();
  const grad = ctx.createLinearGradient(cx-r,0,cx+r,0);
  grad.addColorStop(0,'#4DA8FF'); grad.addColorStop(1,'#00E5A0');
  ctx.beginPath(); ctx.arc(cx,cy,r,startAngle,valAngle);
  ctx.strokeStyle=grad; ctx.lineWidth=14; ctx.lineCap='round'; ctx.stroke();
  const nx=cx+r*Math.cos(valAngle), ny=cy+r*Math.sin(valAngle);
  ctx.beginPath(); ctx.arc(nx,ny,5,0,Math.PI*2);
  ctx.fillStyle='#fff'; ctx.fill();
  ctx.fillStyle='#3A4A60'; ctx.font='10px DM Mono';
  ctx.textAlign='left';  ctx.fillText('0',cx-r-4,cy+14);
  ctx.textAlign='right'; ctx.fillText('{t_cal_c:,.0f}',cx+r+4,cy+14);
}})();
</script>
"""
        components.html(cal_gauge_html, height=240)

    with col_b:
        pro_gauge_html = f"""
<div style="background:#0D1420;border:1px solid #1C2738;border-radius:12px;padding:16px;">
  <div style="font-size:10px;font-weight:700;letter-spacing:1px;text-transform:uppercase;
              color:#FFB840;display:flex;align-items:center;gap:6px;margin-bottom:12px;">
    <span style="width:6px;height:6px;border-radius:50%;background:#FFB840;
                 display:inline-block;"></span>
    Today's Protein
  </div>
  <div style="display:flex;align-items:center;justify-content:center;padding:4px 0;">
    <canvas id="gaugeProtein" width="220" height="130"></canvas>
  </div>
  <div style="text-align:center;margin-top:-8px;">
    <div style="font-size:24px;font-weight:800;color:#E2E8F6;">
      {today_pro_c:.0f}g
    </div>
    <div style="font-size:11px;color:#7E8FA8;margin-top:2px;">
      of {t_pro_c:.0f}g target
    </div>
    <div style="font-size:12px;font-weight:600;margin-top:5px;
                color:{'#FFB840' if pro_pct_c < 1 else '#00E5A0'};">
      {pro_pct_disp} — {pro_rem_c:.0f}g {'remaining' if pro_rem_c > 0 else 'exceeded'}
    </div>
  </div>
</div>
<script>
(function(){{
  const canvas = document.getElementById('gaugeProtein');
  if(!canvas) return;
  const ctx = canvas.getContext('2d');
  const W=canvas.width, H=canvas.height, cx=W/2, cy=H-10, r=80;
  const pct = {pro_pct_c:.4f};
  const startAngle = Math.PI, endAngle = 2*Math.PI;
  const valAngle = startAngle + pct * Math.PI;
  ctx.beginPath(); ctx.arc(cx,cy,r,startAngle,endAngle);
  ctx.strokeStyle='#161E2E'; ctx.lineWidth=14; ctx.lineCap='round'; ctx.stroke();
  const grad = ctx.createLinearGradient(cx-r,0,cx+r,0);
  grad.addColorStop(0,'#FFB840'); grad.addColorStop(1,'#FF4B6B');
  ctx.beginPath(); ctx.arc(cx,cy,r,startAngle,valAngle);
  ctx.strokeStyle=grad; ctx.lineWidth=14; ctx.lineCap='round'; ctx.stroke();
  const nx=cx+r*Math.cos(valAngle), ny=cy+r*Math.sin(valAngle);
  ctx.beginPath(); ctx.arc(nx,ny,5,0,Math.PI*2);
  ctx.fillStyle='#fff'; ctx.fill();
  ctx.fillStyle='#3A4A60'; ctx.font='10px DM Mono';
  ctx.textAlign='left';  ctx.fillText('0',cx-r-4,cy+14);
  ctx.textAlign='right'; ctx.fillText('{t_pro_c:.0f}g',cx+r+4,cy+14);
}})();
</script>
"""
        components.html(pro_gauge_html, height=240)

    st.divider()
    frequent = get_frequent_foods(st.session_state.current_user_id)
    if frequent:
        rows_html = ""
        for i, f in enumerate(frequent, 1):
            avg_cal_f = round(f["avg_calories"])
            avg_pro_f = round(f["avg_protein"], 1)
            rows_html += f"""
    <tr>
      <td><div style="width:22px;height:22px;border-radius:50%;background:#111826;
                      border:1px solid #1C2738;display:flex;align-items:center;
                      justify-content:center;font-size:10px;font-weight:700;
                      color:#7E8FA8;">{i}</div></td>
      <td style="font-size:13px;font-weight:600;color:#E2E8F6;">
        {f['food_name'].title()}
      </td>
      <td>
        <span style="font-size:11px;padding:3px 10px;border-radius:20px;font-weight:600;
                     background:rgba(77,168,255,0.12);color:#4DA8FF;
                     border:1px solid rgba(77,168,255,0.3);">
          {f['count']}×
        </span>
      </td>
      <td style="font-size:12px;color:#7E8FA8;font-family:monospace;">
        {avg_cal_f} kcal
      </td>
      <td style="font-size:12px;color:#FFB840;font-family:monospace;font-weight:600;">
        {avg_pro_f}g
      </td>
    </tr>"""

        freq_html = f"""
<div style="background:#0D1420;border:1px solid #1C2738;border-radius:12px;
            padding:16px 18px;">
  <div style="font-size:10px;font-weight:700;letter-spacing:1px;text-transform:uppercase;
              color:#00E5A0;display:flex;align-items:center;gap:6px;margin-bottom:14px;">
    <span style="width:6px;height:6px;border-radius:50%;background:#00E5A0;
                 display:inline-block;"></span>
    Most Logged Foods
  </div>
  <table style="width:100%;border-collapse:collapse;">
    <thead>
      <tr>
        <th style="font-size:10px;font-weight:600;color:#3A4A60;text-transform:uppercase;
                   letter-spacing:.8px;padding:0 8px 10px;text-align:left;">#</th>
        <th style="font-size:10px;font-weight:600;color:#3A4A60;text-transform:uppercase;
                   letter-spacing:.8px;padding:0 8px 10px;text-align:left;">Food</th>
        <th style="font-size:10px;font-weight:600;color:#3A4A60;text-transform:uppercase;
                   letter-spacing:.8px;padding:0 8px 10px;text-align:left;">Logged</th>
        <th style="font-size:10px;font-weight:600;color:#3A4A60;text-transform:uppercase;
                   letter-spacing:.8px;padding:0 8px 10px;text-align:left;">Avg Cal</th>
        <th style="font-size:10px;font-weight:600;color:#3A4A60;text-transform:uppercase;
                   letter-spacing:.8px;padding:0 8px 10px;text-align:left;">Avg Protein</th>
      </tr>
    </thead>
    <tbody>{rows_html}</tbody>
  </table>
</div>
<style>
  tbody tr td {{ padding: 9px 8px; border-bottom: 1px solid #1C2738; vertical-align: middle; }}
  tbody tr:last-child td {{ border-bottom: none; }}
  tbody tr:hover td {{ background: #111826; }}
</style>
"""
        components.html(freq_html, height=60 + len(frequent) * 52)

    # ── Chat with your Coach ──
    st.divider()

    # Init chat history in session state
    coach_key = f"chat_history_{st.session_state.current_user_id}"
    if coach_key not in st.session_state:
        # Seed with a personalised opening message from the coach
        t_cal_chat = user["target_calories"]
        t_pro_chat = user["target_protein"]
        today_meals_chat = get_today_meals(st.session_state.current_user_id)
        today_cal_chat = sum(m["calories"] for m in today_meals_chat)
        today_pro_chat = sum(m["protein"] for m in today_meals_chat)
        logged_n = sum(1 for d in daily_logs_list
                       if (d.get("total_calories") or 0) > 0)
        avg_pro_chat = (sum(d.get("total_protein") or 0
                            for d in daily_logs_list) / logged_n
                        if logged_n else 0)
        opening = (
            f"Hi {user['name']}! I've reviewed your week. "
            f"You've logged {logged_n}/7 days — "
            f"avg protein {avg_pro_chat:.0f}g vs your {t_pro_chat:.0f}g target. "
            f"Today you're at {today_cal_chat:.0f} kcal and {today_pro_chat:.0f}g protein. "
            f"What would you like to work on? 💪"
        )
        st.session_state[coach_key] = [
            {"role": "assistant", "content": opening}
        ]

    history = st.session_state[coach_key]

    # Build the chat UI as an HTML component
    msgs_html = ""
    for msg in history:
        if msg["role"] == "user":
            msgs_html += f"""
      <div style="display:flex;justify-content:flex-end;margin-bottom:10px;">
        <div style="max-width:78%;padding:10px 14px;border-radius:12px 12px 4px 12px;
                    font-size:13px;line-height:1.6;
                    background:rgba(0,229,160,0.1);
                    border:1px solid rgba(0,229,160,0.2);
                    color:#E2E8F6;">
          {msg['content']}
        </div>
      </div>"""
        else:
            msgs_html += f"""
      <div style="display:flex;justify-content:flex-start;margin-bottom:10px;">
        <div style="max-width:78%;padding:10px 14px;border-radius:12px 12px 12px 4px;
                    font-size:13px;line-height:1.6;
                    background:#111826;border:1px solid #1C2738;
                    color:#E2E8F6;">
          {msg['content']}
        </div>
      </div>"""

    chat_display = f"""
<div style="background:#0D1420;border:1px solid #1C2738;border-radius:12px;padding:16px 18px;">
  <div style="font-size:10px;font-weight:700;letter-spacing:1px;text-transform:uppercase;
              color:#8B72FF;display:flex;align-items:center;gap:6px;margin-bottom:14px;">
    <span style="width:6px;height:6px;border-radius:50%;background:#8B72FF;
                 display:inline-block;"></span>
    Chat with your Coach
  </div>
  <div style="max-height:320px;overflow-y:auto;padding:4px 0;
              scrollbar-width:thin;scrollbar-color:#1C2738 #0D1420;"
       id="chatMessages">
    {msgs_html}
  </div>
</div>
<script>
  const el = document.getElementById('chatMessages');
  if(el) el.scrollTop = el.scrollHeight;
</script>
"""
    components.html(chat_display, height=100 + min(len(history) * 65, 380))

    # ── Suggestion chips + text input ──
    goal_chips = {
        "Muscle Gain": [
            "What should I eat to hit my protein target today?",
            "Which meals are giving me the most protein?",
            "How can I improve my calorie consistency?",
        ],
        "Weight Loss": [
            "Am I in a calorie deficit this week?",
            "Which foods are adding the most calories?",
            "How can I reduce carbs without feeling hungry?",
        ],
        "Manage Diabetes": [
            "Which foods spiked my carbs the most this week?",
            "What can I eat instead of rice for lunch?",
            "How is my protein intake affecting blood sugar?",
        ],
        "Maintenance": [
            "How balanced is my macro split this week?",
            "Am I hitting my targets consistently?",
            "What's one thing I can improve next week?",
        ],
    }
    chips = goal_chips.get(user["goal"], goal_chips["Maintenance"])

    st.markdown(
        "<div style='font-size:11px;color:#3A4A60;margin:10px 0 6px;'>"
        "Suggested questions:</div>",
        unsafe_allow_html=True
    )

    user_input = None

    # Chips — each one directly sets user_input when clicked
    chip_cols = st.columns(len(chips))
    for ci, (col, chip) in enumerate(zip(chip_cols, chips)):
        with col:
            if st.button(chip, key=f"chip_{ci}_{user['id']}",
                         use_container_width=True):
                user_input = chip

    # Text input row — only used if no chip was clicked
    input_key = f"chat_text_{user['id']}"
    clear_key  = f"chat_clear_{user['id']}"

    # If previous run flagged a clear, wipe the value before the widget renders
    if st.session_state.get(clear_key):
        st.session_state[input_key] = ""
        st.session_state[clear_key] = False

    ti_col, btn_col = st.columns([5, 1])
    with ti_col:
        typed = st.text_input(
            "message",
            placeholder="Ask your coach anything...",
            label_visibility="collapsed",
            key=input_key
        )
    with btn_col:
        send = st.button("Send ➤", key=f"send_{user['id']}",
                         use_container_width=True)

    if send and typed.strip() and not user_input:
        user_input = typed.strip()
        # Flag for clearing on the next rerun (can't modify key mid-run)
        st.session_state[clear_key] = True

    if user_input:
        history.append({"role": "user", "content": user_input})

        # Build system context for Gemini
        logged_n2 = sum(1 for d in daily_logs_list
                        if (d.get("total_calories") or 0) > 0)
        avg_cal2 = (sum(d.get("total_calories") or 0
                        for d in daily_logs_list) / logged_n2
                    if logged_n2 else 0)
        avg_pro2 = (sum(d.get("total_protein") or 0
                        for d in daily_logs_list) / logged_n2
                    if logged_n2 else 0)
        freq_chat = get_frequent_foods(
            st.session_state.current_user_id, limit=5)
        freq_str2 = ", ".join(
            f"{f['food_name']} (×{f['count']})"
            for f in freq_chat) if freq_chat else "none"

        system_ctx = (
            f"You are a concise, friendly nutrition coach for {user['name']}. "
            f"Goal: {user['goal']}. Targets: {user['target_calories']:.0f} kcal, "
            f"{user['target_protein']:.0f}g protein. "
            f"This week ({logged_n2} days): avg {avg_cal2:.0f} kcal/day, "
            f"avg {avg_pro2:.0f}g protein/day. "
            f"Most logged foods: {freq_str2}. "
            f"Keep replies to 2-4 sentences. Be specific with numbers. "
            f"Suggest Indian foods when recommending meals."
        )

        gemini_prompt = system_ctx + "\n\n"
        for m in history[:-1]:
            role = "User" if m["role"] == "user" else "Coach"
            gemini_prompt += f"{role}: {m['content']}\n"
        gemini_prompt += f"User: {user_input}\nCoach:"

        with st.spinner("Thinking..."):
            try:
                model = GenerativeModel("gemini-2.5-flash")
                response = model.generate_content([gemini_prompt])
                reply = response.text.strip()
                if reply.lower().startswith("coach:"):
                    reply = reply[6:].strip()
            except Exception:
                reply = ("I couldn't connect right now. "
                         "Check your Gemini API connection and try again.")

        history.append({"role": "assistant", "content": reply})
        st.session_state[coach_key] = history
        st.rerun()

