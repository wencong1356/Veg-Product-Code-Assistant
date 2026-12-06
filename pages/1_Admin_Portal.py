import os
import streamlit as st
import pandas as pd

st.set_page_config(page_title="SFA Admin Portal", page_icon="🛡️")

MASTER_PATH = "data/HS and Product code list for FV 2.xlsx"
IMAGE_META_PATH = "data/image_metadata.xlsx"
REF_IMG_DIR = "data/reference_images"

os.makedirs("data", exist_ok=True)
os.makedirs(REF_IMG_DIR, exist_ok=True)

st.title("🛡️ SFA Officer Admin Portal")
st.markdown("Update the live Master Product Code List and optional reference photo library.")

pwd = st.text_input("Enter Officer Passcode", type="password")

if pwd == st.secrets["ADMIN_PASSWORD"]:
    st.success("Authenticated as SFA Administrator")
    st.divider()

    # 1. Master List Upload
    st.subheader("1. Update Master Product Code List (`HS and Product code list for FV 2.xlsx`)")
    st.caption("Required columns: `Product Code`, `Product Code Description`, `HS Code`")
    master_upload = st.file_uploader("Upload Master List (.xlsx)", type=["xlsx"], key="master")
    
    if master_upload:
        preview_df = pd.read_excel(master_upload)
        required_cols = {"Product Code", "Product Code Description", "HS Code"}
        if required_cols.issubset(set(preview_df.columns)):
            master_upload.seek(0)
            with open(MASTER_PATH, "wb") as f:
                f.write(master_upload.getbuffer())
            st.cache_data.clear()
            st.success(f"✅ Master List updated ({len(preview_df)} records) and cache refreshed!")
        else:
            st.error(f"❌ Missing required columns. Found: {list(preview_df.columns)}")

    st.divider()

    # 2. Optional Image Metadata & Photos Upload
    st.subheader("2. Update Optional Photo Reference Library")
    meta_upload = st.file_uploader("Upload Image Metadata Map (`image_metadata.xlsx`)", type=["xlsx"], key="meta")
    if meta_upload:
        with open(IMAGE_META_PATH, "wb") as f:
            f.write(meta_upload.getbuffer())
        st.cache_data.clear()
        st.success("✅ Image metadata map updated!")

    img_uploads = st.file_uploader(
        "Upload Reference Photos (.jpg, .png, .webp)",
        type=["jpg", "jpeg", "png", "webp"],
        accept_multiple_files=True
    )
    if img_uploads:
        for img in img_uploads:
            with open(os.path.join(REF_IMG_DIR, img.name), "wb") as f:
                f.write(img.getbuffer())
        st.success(f"✅ Saved {len(img_uploads)} reference image(s)!")

    st.divider()
    if st.button("🔄 Force Clear App Cache"):
        st.cache_data.clear()
        st.toast("Cache cleared!")

elif pwd:
    st.error("Invalid passcode.")