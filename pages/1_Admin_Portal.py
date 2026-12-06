import streamlit as st
import pandas as pd
from github import Github
import json
import base64

st.title("SFA Admin Portal - Database, Images & Analytics")

# Password check
admin_password = st.secrets.get("ADMIN_PASSWORD", "")
password_input = st.text_input("Enter Admin Password", type="password")

if password_input == admin_password:
    st.success("Authenticated successfully.")
    
    tab1, tab2, tab3 = st.tabs([
        "📊 Master Product List", 
        "🖼️ Image Knowledge Base (Pictures)", 
        "📈 Usage Analytics"
    ])
    
    token = st.secrets.get("GITHUB_TOKEN", "")
    repo_name = st.secrets.get("GITHUB_REPO", "")
    
    # --- TAB 1: MASTER PRODUCT LIST ---
    with tab1:
        st.subheader("Update Master Product List")
        uploaded_file = st.file_uploader(
            "Upload Master Spreadsheet (Any filename accepted, e.g., HS and Product code list for FV.xlsx)", 
            type=["xlsx"],
            key="master_uploader"
        )
        
        if uploaded_file is not None:
            try:
                df = pd.read_excel(uploaded_file)
                st.write(f"**Uploaded File:** `{uploaded_file.name}`")
                st.write(f"**Rows detected:** {len(df)}")
                
                with st.expander("Preview uploaded data"):
                    st.dataframe(df.head())
                
                if st.button("Commit & Sync Master List to GitHub"):
                    with st.spinner("Syncing with GitHub repository..."):
                        g = Github(token)
                        repo = g.get_repo(repo_name)
                        target_path = "data/vegetables_master.xlsx"
                        
                        uploaded_file.seek(0)
                        file_content = uploaded_file.read()
                        
                        try:
                            file_info = repo.get_contents(target_path)
                            repo.update_file(
                                path=target_path,
                                message=f"Admin update master list from {uploaded_file.name}",
                                content=file_content,
                                sha=file_info.sha
                            )
                        except Exception:
                            repo.create_file(
                                path=target_path,
                                message=f"Initial create master list from {uploaded_file.name}",
                                content=file_content
                            )
                            
                        st.success(f"Successfully committed {uploaded_file.name} to GitHub as vegetables_master.xlsx!")
                        st.info("Your live Streamlit app will update automatically within 30 seconds.")
                        
            except Exception as e:
                st.error(f"Error processing file: {e}")

    # --- TAB 2: IMAGE KNOWLEDGE BASE (PICTURES) ---
    with tab2:
        st.subheader("Manage Image Knowledge Base & Metadata")
        
        sub_tab_a, sub_tab_b = st.tabs(["📁 Upload Reference Images", "📋 Upload Image Metadata Mapping"])
        
        # Sub-tab A: Bulk upload reference image files
        with sub_tab_a:
            st.write("Upload reference vegetable images directly to the repository's image knowledge base (`data/images/`).")
            uploaded_images = st.file_uploader(
                "Upload Reference Image(s)", 
                type=["png", "jpg", "jpeg", "webp"], 
                accept_multiple_files=True,
                key="image_kb_uploader"
            )
            
            if uploaded_images:
                st.write(f"**Selected Images:** {len(uploaded_images)} file(s)")
                if st.button("Commit & Sync Images to GitHub"):
                    with st.spinner("Pushing reference images to GitHub..."):
                        g = Github(token)
                        repo = g.get_repo(repo_name)
                        
                        success_count = 0
                        for img_file in uploaded_images:
                            target_img_path = f"data/images/{img_file.name}"
                            img_file.seek(0)
                            content = img_file.read()
                            
                            try:
                                try:
                                    f_info = repo.get_contents(target_img_path)
                                    repo.update_file(
                                        path=target_img_path,
                                        message=f"Update reference image {img_file.name}",
                                        content=content,
                                        sha=f_info.sha
                                    )
                                except Exception:
                                    repo.create_file(
                                        path=target_img_path,
                                        message=f"Add reference image {img_file.name}",
                                        content=content
                                    )
                                success_count += 1
                            except Exception as err:
                                st.error(f"Failed to upload {img_file.name}: {err}")
                        
                        st.success(f"Successfully committed {success_count} reference image(s) to `data/images/` on GitHub!")
        
        # Sub-tab B: Upload image metadata spreadsheet
        with sub_tab_b:
            st.write("Upload your image metadata spreadsheet linking image filenames to product codes and descriptions.")
            uploaded_img_meta = st.file_uploader(
                "Upload Image Metadata File (`image_metadata.xlsx`)", 
                type=["xlsx"],
                key="img_meta_uploader"
            )
            
            if uploaded_img_meta is not None:
                try:
                    img_df = pd.read_excel(uploaded_img_meta)
                    st.write(f"**Uploaded File:** `{uploaded_img_meta.name}`")
                    st.write(f"**Rows detected:** {len(img_df)}")
                    
                    with st.expander("Preview image metadata"):
                        st.dataframe(img_df.head())
                    
                    if st.button("Commit & Sync Image Metadata to GitHub"):
                        with st.spinner("Syncing image metadata with GitHub repository..."):
                            g = Github(token)
                            repo = g.get_repo(repo_name)
                            
                            target_meta_path = "data/image_metadata.xlsx"
                            uploaded_img_meta.seek(0)
                            meta_content = uploaded_img_meta.read()
                            
                            try:
                                meta_info = repo.get_contents(target_meta_path)
                                repo.update_file(
                                    path=target_meta_path,
                                    message=f"Admin update image metadata from {uploaded_img_meta.name}",
                                    content=meta_content,
                                    sha=meta_info.sha
                                )
                            except Exception:
                                repo.create_file(
                                    path=target_meta_path,
                                    message=f"Initial create image metadata from {uploaded_img_meta.name}",
                                    content=meta_content
                                )
                                
                            st.success(f"Successfully committed {uploaded_img_meta.name} to GitHub as image_metadata.xlsx!")
                except Exception as e:
                    st.error(f"Error processing image metadata: {e}")

    # --- TAB 3: USAGE ANALYTICS ---
    with tab3:
        st.subheader("App Usage & Search Analytics")
        st.write("Track user search trends and query histories across the application.")
        
        try:
            g = Github(token)
            repo = g.get_repo(repo_name)
            file_content = repo.get_contents("data/usage_logs.json")
            logs_json = base64.b64decode(file_content.content).decode("utf-8")
            logs = json.loads(logs_json)
            
            if logs:
                logs_df = pd.DataFrame(logs)
                st.metric("Total Recorded Searches", len(logs_df))
                
                col1, col2 = st.columns(2)
                with col1:
                    st.write("### Searches by Type")
                    st.bar_chart(logs_df["type"].value_counts())
                
                with col2:
                    st.write("### Recent Activity Log")
                    st.dataframe(logs_df.sort_values(by="timestamp", ascending=False).head(20), use_container_width=True)
            else:
                st.info("No search logs recorded yet.")
        except Exception:
            st.info("No usage log file found on GitHub yet. It will appear automatically after the first public search is made.")

elif password_input:
    st.error("Incorrect password.")