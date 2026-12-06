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

# --- PAGE CONFIG ---
st.set_page_config(
    page_title="SFA Vegetable Product Code Assistant",
    page_icon="🥬",
    layout="centered"
)

MASTER_PATH = "data/vegetables_master.xlsx"
IMAGE_META_PATH = "data/image_metadata.xlsx"
CONFIDENCE_THRESHOLD = 40  # Flexible threshold for broader matching

# --- LOAD DATA (CACHED) ---
@st.cache_data
def load_master_data():
    # 1. Check for standard GitHub sync path first (production / post-admin upload)
    file_to_read = None
    if os.path.exists(MASTER_PATH):
        file_to_read = MASTER_PATH
    else:
        # 2. Fallback: Automatically detect any versioned .xlsx file in the data folder (local setup)
        xlsx_files = glob.glob("data/*.xlsx")
        if xlsx_files:
            file_to_read = xlsx_files[0]
            
    if not file_to_read or not os.path.exists(file_to_read):
        return pd.DataFrame()
        
    df = pd.read_excel(file_to_read)
    
    # Clean up column names (strip whitespace)
    df.columns = df.columns.str.strip()
    
    # Standardize column mappings based on your exact schema
    df["_product_code"] = df["Product Code"].astype(str).fillna("")
    df["_hs_code"] = df["HS Code"].astype(str).fillna("")
    df["_display_desc"] = df["Product Code Description"].fillna("")
    df["_unit"] = df.get("Unit", "").fillna("") if "Unit" in df.columns else ""
    
    # Build lowercased searchable blob for rapid local fallbacks if needed
    df["search_blob"] = (
        df["_display_desc"] + " | " +
        df["_product_code"] + " | " +
        df["_hs_code"]
    ).str.lower()
    
    return df

@st.cache_data
def load_image_metadata():
    if os.path.exists(IMAGE_META_PATH):
        return pd.read_excel(IMAGE_META_PATH)
    return None

# --- GITHUB AUTO-SYNC HELPER (FOR ADMIN PORTAL) ---
def push_file_to_github(file_bytes, file_path, commit_message):
    """Pushes an uploaded file directly to GitHub via API so updates persist permanently."""
    token = st.secrets.get("GITHUB_TOKEN")
    repo = st.secrets.get("GITHUB_REPO")
    
    if not token or not repo:
        return False, "GitHub credentials (GITHUB_TOKEN or GITHUB_REPO) not configured in secrets."
    
    url = f"https://api.github.com/repos/{repo}/contents/{file_path}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json"
    }
    
    # Get current file sha (required by GitHub API to update an existing file)
    get_res = requests.get(url, headers=headers)
    sha = get_res.json().get("sha") if get_res.status_code == 200 else None
    
    # Encode content to base64
    encoded_content = base64.b64encode(file_bytes).decode("utf-8")
    
    payload = {
        "message": commit_message,
        "content": encoded_content,
    }
    if sha:
        payload["sha"] = sha
        
    put_res = requests.put(url, headers=headers, json=payload)
    
    if put_res.status_code in [200, 201]:
        return True, "Successfully committed and pushed to GitHub!"
    else:
        return False, f"GitHub API error: {put_res.json().get('message', 'Unknown error')}"

# --- AI SEMANTIC SEARCH & MATCHER ---
def ai_find_matching_codes(user_query: str, df: pd.DataFrame, top_n: int = 5) -> list:
    """
    Uses Gemini 3.5 Flash-Lite to intelligently evaluate the user query against 
    the master spreadsheet descriptions.
    """
    client = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])
    
    records = []
    for idx, row in df.iterrows():
        records.append({
            "idx": idx,
            "code": row["_product_code"],
            "desc": row["_display_desc"]
        })
    
    prompt = f"""
    You are an expert SFA trade and agricultural classification assistant.
    User Search Query: "{user_query}"
    
    Here is the complete list of available product codes and official descriptions from the master spreadsheet:
    {json.dumps(records)}
    
    Task:
    Analyze the user query (which might use local colloquial terms like 'cai xin', 'kangkong', abbreviations, or spacing variations) 
    and identify up to {top_n} most relevant matching records from the list above based on agricultural and trade equivalence.
    
    Respond ONLY in valid JSON with this exact schema:
    [
        {{
            "idx": index_number_from_list,
            "match_reason": "brief explanation why this matches",
            "score": estimated_confidence_score_0_to_100
        }}
    ]
    If no reasonable match exists, return an empty list `[]`.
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
                    "description": row["_display_desc"],
                    "unit": row["_unit"],
                    "score": int(item.get("score", 85))
                })
        return results
    except Exception:
        return []

def identify_vegetable_from_image(image: Image.Image, df: pd.DataFrame) -> dict:
    """
    Uses Gemini with Google Search Grounding to identify the vegetable from an image.
    """
    client = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])
    
    prompt = """
    You are a botanical and agricultural produce identification assistant for Singapore food imports.
    Inspect the uploaded vegetable image. Use Google Search grounding if needed to verify regional produce.
    
    STRICT RULES:
1. Identify the vegetable's common name, botanical name, and trade descriptors.
2. NEVER invent, guess, or output any government import/export product codes.
3. Respond ONLY in valid JSON with this exact schema:
    {
        "search_query": "optimal descriptive text to search in agricultural product databases",
        "common_name": "Primary English name",
        "is_confident": true
    }
    If the image does not show a recognizable vegetable, set "is_confident" to false.
    """
    
    try:
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=[image, prompt],
            config=types.GenerateContentConfig(
                tools=[{"google_search": {}}],
                temperature=0.1,
            )
        )
        raw_text = response.text.strip().removeprefix("```json").removesuffix("```").strip()
        return json.loads(raw_text)
    except Exception as e:
        return {"error": str(e), "is_confident": False}

# --- SIDEBAR NAVIGATION & AUTHENTICATION ---
st.sidebar.title("🧭 Navigation")
app_mode = st.sidebar.selectbox("Select Mode", ["Public Search Assistant", "Admin Portal"])

if app_mode == "Admin Portal":
    st.sidebar.divider()
    st.sidebar.subheader("🔒 Admin Authentication")
    admin_password = st.sidebar.text_input("Enter Admin Password", type="password")
    
    correct_password = st.secrets.get("ADMIN_PASSWORD", "sfa12345")
    
    if admin_password != correct_password:
        if admin_password:
            st.sidebar.error("❌ Incorrect Password")
        else:
            st.warning("🔒 Please enter the admin password in the sidebar to access the Admin Portal.")
        st.stop()
    else:
        st.sidebar.success("✅ Authenticated")
        
        # --- ADMIN INTERFACE ---
        st.title("🛠️ SFA Admin Control Panel")
        st.caption("Manage master reference data directly through the browser. Updates sync straight to GitHub.")
        
        master_df_check = load_master_data()
        st.metric(label="Currently Loaded Product Codes", value=len(master_df_check))
        
        st.divider()
        st.subheader("📤 Update Master Product Code List")
        uploaded_new_excel = st.file_uploader("Upload updated spreadsheet (e.g., HS and Product code list for FV 3.xlsx)", type=["xlsx"])
        
        if uploaded_new_excel is not None:
            st.write(f"**Selected File:** `{uploaded_new_excel.name}`")
            if st.button("🚀 Push Update to GitHub & Production", type="primary"):
                with st.spinner("Committing new master list to GitHub..."):
                    file_bytes = uploaded_new_excel.getvalue()
                    # Always commit to the fixed standard path so app.py reads it reliably
                    success, msg = push_file_to_github(
                        file_bytes=file_bytes,
                        file_path="data/vegetables_master.xlsx",
                        commit_message=f"Admin portal update from {uploaded_new_excel.name}"
                    )
                    if success:
                        st.success("✅ " + msg)
                        st.info("Streamlit will automatically pick up the new file as it rebuilds in the background.")
                        st.cache_data.clear()
                    else:
                        st.error("❌ " + msg)
        st.stop() # Stops execution so admins don't see the public search UI when in admin mode

# --- PUBLIC SEARCH ASSISTANT UI ---
st.title("🥬 SFA Vegetable Product Code Assistant")
st.caption("Upload a photo and/or enter the vegetable name to find the corresponding official SFA product code.")

master_df = load_master_data()
image_meta_df = load_image_metadata()

if master_df.empty:
    st.error("⚠️ Master product code list not found. Please ensure an Excel file is placed inside the `data/` folder.")
    st.stop()

# User Inputs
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

    # 1. Process Photo if provided
    if active_image_file is not None:
        img = Image.open(active_image_file)
        with st.spinner("Analyzing photo & verifying botanical identity..."):
            vision_result = identify_vegetable_from_image(img, master_df)
        
        if vision_result.get("error"):
            st.error(f"⚠️ Image analysis error: {vision_result.get('error')}")
        elif vision_result.get("is_confident"):
            v_query = vision_result.get("search_query", "")
            vision_matches = ai_find_matching_codes(v_query, master_df)

    # 2. Process Text if provided
    if user_text.strip():
        with st.spinner("Analyzing terminology against SFA master records..."):
            text_matches = ai_find_matching_codes(user_text, master_df)

    st.divider()

    # 3. Present Results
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
        st.error(
            "### ⚠️ Verification Inconclusive\n"
            "We could not match this vegetable to official records with sufficient confidence. "
            "Please check the official [SFA Product Code Search](https://www.sfa.gov.sg/tools-and-resources/product-code-search) portal."
        )

# --- MANDATORY LEGAL DISCLAIMER FOOTER ---
st.divider()
st.caption(
    "**⚖️ SFA Legal Disclaimer:** *The product code suggestions provided by this tool are generated for advisory "
    "and reference purposes only. The Singapore Food Agency (SFA) assumes no liability for incorrect product declarations. "
    "The final responsibility for verifying and ensuring the accuracy of all permit declarations rests entirely with the importer.*"
)