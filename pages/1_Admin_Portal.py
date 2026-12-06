import streamlit as st
import pandas as pd
from github import Github

st.title("SFA Admin Portal - Database Sync")

# Password check
admin_password = st.secrets.get("ADMIN_PASSWORD", "")
password_input = st.text_input("Enter Admin Password", type="password")

if password_input == admin_password:
    st.success("Authenticated successfully.")
    
    # Accept any filename
    uploaded_file = st.file_uploader(
        "Upload updated spreadsheet (e.g., HS and Product code list for FV 2.xlsx)", 
        type=["xlsx"]
    )
    
    if uploaded_file is not None:
        try:
            # Read into pandas to validate structure
            df = pd.read_excel(uploaded_file)
            
            st.write(f"**Uploaded File:** `{uploaded_file.name}`")
            st.write(f"**Rows detected:** {len(df)}")
            
            # Optional: Preview data
            with st.expander("Preview uploaded data"):
                st.dataframe(df.head())
            
            if st.button("Commit & Sync to GitHub"):
                with st.spinner("Syncing with GitHub repository..."):
                    token = st.secrets["GITHUB_TOKEN"]
                    repo_name = st.secrets["GITHUB_REPO"]
                    
                    g = Github(token)
                    repo = g.get_repo(repo_name)
                    
                    # Fixed target path in repository so app.py never breaks
                    target_path = "data/vegetables_master.xlsx"
                    
                    # Read bytes from the uploaded file
                    uploaded_file.seek(0)
                    file_content = uploaded_file.read()
                    
                    try:
                        # Fetch existing file to get its SHA (required for updating files in GitHub API)
                        file_info = repo.get_contents(target_path)
                        repo.update_file(
                            path=target_path,
                            message=f"Admin update from {uploaded_file.name}",
                            content=file_content,
                            sha=file_info.sha
                        )
                    except Exception:
                        # Create file if it doesn't exist yet
                        repo.create_file(
                            path=target_path,
                            message=f"Initial create from {uploaded_file.name}",
                            content=file_content
                        )
                        
                    st.success(f"Successfully committed {uploaded_file.name} to GitHub as vegetables_master.xlsx!")
                    st.info("Your live Streamlit app will update automatically within 30 seconds.")
                    
        except Exception as e:
            st.error(f"Error processing file: {e}")
elif password_input:
    st.error("Incorrect password.")