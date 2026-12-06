import os
import glob
import json
import base64
import requests
import pandas as pd
import streamlit as st
from PIL import Image
from rapidfuzz import process, fuzz
from google import genai
from google.genai import types
from datetime import datetime, timezone, timedelta

# --- PAGE CONFIG ---
st.set_page_config(
    page_title="SFA Vegetable Product Code Assistant",
    page_icon="🥬",
    layout="centered"
)

MASTER_PATH = "data/vegetables_master.xlsx"
IMAGE_META_PATH = "data/image_metadata.xlsx"
LOGS_PATH = "data/usage_logs.json"
CONFIDENCE_THRESHOLD = 40  # Flexible threshold for broader matching

# --- GITHUB LOGGING HELPER (SG TIME) ---
def log_usage_to_github(query_type: str, details: str):
    """Pushes a usage event log to data/usage_logs.json on GitHub with Singapore time."""
    token = st.secrets.get("GITHUB_TOKEN")
    repo = st.secrets.get("GITHUB_REPO")
    if not token or not repo:
        return

    url = f"https://api.github.com/repos/{repo}/contents/{LOGS_PATH}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json"
    }
    
    # 1. Fetch existing logs
    get_res = requests.get(url, headers=headers)
    logs = []
    sha = None
    if get_res.status_code == 200:
        data = get_res.json()
        sha = data.get("sha")
        try:
            content_decoded = base64.b64decode(data["content"]).decode("utf-8")
            logs = json.loads(content_decoded)
        except Exception:
            logs = []
            
    # 2. Append new event with Singapore Time (UTC+8)
    sg_timezone = timezone(timedelta(hours=8))
    current_time_sg = datetime.now(sg_timezone).strftime("%Y-%m-%d %H:%M:%S")
    
    new_event = {
        "timestamp": current_time_sg,
        "type": query_type,
        "details": details
    }
    logs.append(new_event)
    logs = logs[-500:]
    
    # 3. Push back to GitHub
    updated_bytes = json.dumps(logs, indent=2).encode("utf-8")
    encoded_content = base64.b64encode(updated_bytes).decode("utf-8")
    
    payload = {
        "message": f"Log search event at {new_event['timestamp']}",
        "content": encoded_content,
    }
    if sha:
        payload["sha"] = sha
        
    requests.put(url, headers=headers, json=payload)

# --- LOAD DATA (CACHED) ---
@st.cache_data
def load_master_data():
    file_to_read = None
    if os.path.exists(MASTER_PATH):
        file_to_read = MASTER_PATH
    else:
        xlsx_files = glob.glob("data/*.xlsx")
        if xlsx_files:
            file_to_read = xlsx_files[0]
            
    if not file_to_read or not os.path.exists(file_to_read):
        return pd.DataFrame()
        
    df = pd.read_excel(file_to_read)
    df.columns = df.columns.str.strip()
    df["_product_code"] = df["Product Code"].astype(str).fillna("")
    df["_hs_code"] = df["HS Code"].astype(str).fillna("")
    df["_display_desc"] = df["Product Code Description"].fillna("")
    df["_unit"] = df.get("Unit", "").fillna("") if "Unit" in df.columns else ""
    return df

@st.cache_data
def load_image_metadata():
    if os.path.exists(IMAGE_META_PATH):
        return pd.read_excel(IMAGE_META_PATH)
    return None

# --- AI SEMANTIC SEARCH & MATCHER ---
def ai_find_matching_codes(user_query: str, df: pd.DataFrame, top_n: int = 5) -> list:
    client = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])
    records = [{"idx": idx, "code": row["_product_code"], "desc": row["_display_desc"]} for idx, row in df.iterrows()]
    
    prompt = f"""
    You are an expert SFA trade and agricultural classification assistant.
    User Search Query: "{user_query}"
    Here is the complete list of available product codes and official descriptions:
    {json.dumps(records)}
    Task: Identify up to {top_n} most relevant matching records.
    Respond ONLY in valid JSON with this exact schema:
    [
        {{"idx": index_number, "match_reason": "reason", "score": confidence_score_0_to_100}}
    ]
    If no match exists, return `[]`.
    """
    try:
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
            config=types.GenerateContentConfig(temperature=0.1)
        )
        raw_text = response.text.strip().removeprefix("```json").removesuffix("```").strip()
        matches_meta = json.loads(raw_text)
        results = []
        for item in matches_meta:
            idx = item.get("idx")
            if idx is not None and 0 <= idx < len(df):
                row = df.iloc[idx]
                results.append({
                    "product_code": str(row["_product_code"]),
                    "hs_code": str(row["_hs_code"]),
                    "description": str(row["_display_desc"]),
                    "unit": str(row["_unit"]),
                    "score": int(item.get("score", 85))
                })
        return results
    except Exception:
        return []

def identify_vegetable_from_image(image: Image.Image, df: pd.DataFrame) -> dict:
    client = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])
    prompt = """
    You are a botanical and agricultural produce identification assistant for Singapore food imports.
    Inspect the vegetable image. Respond ONLY in valid JSON with this exact schema:
    {
        "search_query": "descriptive text",
        "common_name": "Primary English name",
        "is_confident": true
    }
    """
    try:
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=[image, prompt],
            config=types.GenerateContentConfig(tools=[{"google_search": {}}], temperature=0.1)
        )
        raw_text = response.text.strip().removeprefix("```json").removesuffix("```").strip()
        return json.loads(raw_text)
    except Exception as e:
        return {"error": str(e), "is_confident": False}

# --- PUBLIC SEARCH ASSISTANT UI ---
st.title("🥬 SFA Vegetable Product Code Assistant")
st.caption("Upload a photo and/or enter the vegetable name to find the corresponding official SFA product code.")

master_df = load_master_data()
image_meta_df = load_image_metadata()

if master_df.empty:
    st.error("⚠️ Master product code list not found. Please ensure an Excel file is placed inside the `data/` folder.")
    st.stop()

col1, col2 = st.columns(2)
with col1:
    uploaded_file = st.file_uploader("Upload Vegetable Photo (Optional)", type=["jpg", "jpeg", "png", "webp"])
with col2:
    camera_file = st.camera_input("Or Take a Photo (Mobile/Webcam)")

user_text = st.text_input(
    "Vegetable Name / Descriptor (Optional if photo is uploaded)",
    placeholder="e.g., Cai Xin, cai xin, CAIXIN, Kangkong..."
)

active_image_file = camera_file if camera_file is not None else uploaded_file

if st.button("🔍 Find Product Code", type="primary", use_container_width=True):
    if not active_image_file and not user_text.strip():
        st.warning("Please provide a photo, a vegetable name, or both.")
        st.stop()

    vision_matches = []
    text_matches = []
    vision_result = None

    if active_image_file is not None:
        img = Image.open(active_image_file)
        with st.spinner("Analyzing photo & verifying botanical identity..."):
            vision_result = identify_vegetable_from_image(img, master_df)
        if vision_result.get("is_confident"):
            vision_matches = ai_find_matching_codes(vision_result.get("search_query", ""), master_df)

    if user_text.strip():
        with st.spinner("Analyzing terminology against SFA master records..."):
            text_matches = ai_find_matching_codes(user_text, master_df)

    # Log search event in background (Singapore Time UTC+8)
    search_type = "Image & Text" if (active_image_file and user_text.strip()) else ("Image Search" if active_image_file else "Text Search")
    log_details = f"Query: '{user_text}' | Identified: {vision_result.get('common_name') if vision_result else 'N/A'}"
    log_usage_to_github(search_type, log_details)

    st.divider()

    active_matches = vision_matches if active_image_file and not user_text.strip() else text_matches
    if active_image_file and user_text.strip():
        combined = {m["product_code"]: m for m in (vision_matches + text_matches)}
        valid_matches = sorted(list(combined.values()), key=lambda x: x["score"], reverse=True)
    else:
        valid_matches = [m for m in active_matches if m["score"] >= CONFIDENCE_THRESHOLD]

    if valid_matches:
        if active_image_file and vision_result and not vision_result.get("error"):
            st.info(f"🌿 **Visual Identification:** {vision_result.get('common_name')}")
        elif user_text.strip():
            st.info(f"🔎 **Search Query:** {user_text}")
            
        st.success("### ✅ Potential Product Codes Identified")
        for idx, m in enumerate(valid_matches[:5], 1):
            unit_display = f" | Unit: `{m['unit']}`" if m['unit'] else ""
            st.markdown(f"**{idx}. Product Code: `{m['product_code']}`** (HS: `{m['hs_code']}`)\n* {m['description']}{unit_display} | Match Score: **{m['score']}%**")
        st.markdown("👉 *Verify codes directly on the official [SFA Product Code Search](https://www.sfa.gov.sg/tools-and-resources/product-code-search) portal.*")
    else:
        st.error("### ⚠️ Verification Inconclusive\nWe could not match this vegetable to official records with sufficient confidence.")

st.divider()
st.caption(
    "**⚖️ SFA Legal Disclaimer:** *The product code suggestions provided by this tool are generated for advisory "
    "and reference purposes only. The Singapore Food Agency (SFA) assumes no liability for incorrect product declarations.*"
)