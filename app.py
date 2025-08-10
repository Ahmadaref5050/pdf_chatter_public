import streamlit as st
import google.generativeai as genai
import fitz  # PyMuPDF
import os

# --- Helper Functions for PDF Processing ---

def extract_text_from_pdf(pdf_file):
    """Extracts text from an uploaded PDF file."""
    try:
        pdf_file.seek(0) # Ensure we start from the beginning of the file
        doc = fitz.open(stream=pdf_file.read(), filetype="pdf")
        
        if doc.is_encrypted:
            st.warning(f"Skipping '{pdf_file.name}': it's password-protected.", icon="🔒")
            return None

        text = "".join(page.get_text() for page in doc)
        doc.close()
        
        if not text.strip():
            st.warning(f"Skipping '{pdf_file.name}': no text could be extracted.", icon="⚠️")
            return None
        return text
    except Exception as e:
        st.error(f"Error processing {pdf_file.name}: {e}")
        return None

# --- Context Management ---

def update_chat_context():
    """Rebuilds the chat context from selected PDFs and resets the chat."""
    full_context = ""
    selected_docs = []
    for doc_id, doc_info in st.session_state.pdf_docs.items():
        if doc_info["selected"]:
            full_context += f"--- Content from: {doc_info['name']} ---\n{doc_info['text']}\n\n"
            selected_docs.append(doc_info['name'])
    
    st.session_state.pdf_context = full_context
    # Reset the chat whenever the context changes
    st.session_state.gemini_chat = None 
    if selected_docs:
        st.toast(f"Context updated. Now chatting with: {', '.join(selected_docs)}", icon="👍")
    else:
        st.toast("No PDFs selected.", icon="ℹ️")


# --- Streamlit App ---

st.set_page_config(page_title="PDF Chatter", page_icon="📄", layout="wide")

# --- State Management ---
if "api_key_configured" not in st.session_state:
    st.session_state.api_key_configured = "GOOGLE_API_KEY" in os.environ
if "pdf_docs" not in st.session_state:
    st.session_state.pdf_docs = {}
if "chat_history" not in st.session_state:
    st.session_state.chat_history = []
if "gemini_chat" not in st.session_state:
    st.session_state.gemini_chat = None
if 'pdf_context' not in st.session_state:
    st.session_state.pdf_context = ""

# --- Sidebar ---
with st.sidebar:
    st.title("📄 PDF Chatter")
    st.markdown("Chat with your PDF documents using Google's Gemini model.")
    
    # --- API Key Configuration ---
    if not st.session_state.api_key_configured:
        st.error("Google AI API Key is not configured.", icon="❌")
        api_key = st.text_input("Enter your API Key to continue", type="password", key="api_key_input")
        if st.button("Configure API Key"):
            if api_key:
                try:
                    genai.configure(api_key=api_key)
                    st.session_state.api_key_configured = True
                    st.success("API Key configured! Refreshing...", icon="✅")
                    st.experimental_rerun()
                except Exception as e:
                    st.error(f"API Key configuration failed: {e}", icon="❌")
            else:
                st.warning("Please enter a valid API Key.", icon="⚠️")
        st.markdown("[Get your API key here](https://aistudio.google.com/app/apikey)")
    else:
        st.success("API Key is configured.", icon="✅")

    st.divider()

    # --- PDF Upload and Management ---
    uploaded_files = st.file_uploader(
        "Upload your PDF(s)", 
        type="pdf", 
        accept_multiple_files=True,
        disabled=not st.session_state.api_key_configured,
        help="Upload one or more PDFs. Each file will be processed and listed below."
    )

    if uploaded_files:
        with st.spinner("Processing new files..."):
            for uploaded_file in uploaded_files:
                # Use file_id as a unique key
                if uploaded_file.file_id not in st.session_state.pdf_docs:
                    text = extract_text_from_pdf(uploaded_file)
                    if text:
                        st.session_state.pdf_docs[uploaded_file.file_id] = {
                            "name": uploaded_file.name,
                            "text": text,
                            "selected": True # Select new files by default
                        }
        # Initial context update after processing new files
        update_chat_context()

    if st.session_state.pdf_docs:
        st.divider()
        st.markdown("**Select PDFs for Chat:**")
        # Using a form to batch checkbox changes
        with st.form(key='pdf_selection_form'):
            for doc_id, doc_info in st.session_state.pdf_docs.items():
                st.session_state.pdf_docs[doc_id]['selected'] = st.checkbox(
                    doc_info['name'], 
                    value=doc_info['selected'],
                    key=f"chk_{doc_id}"
                )
            
            submitted = st.form_submit_button(label='Update Context')
            if submitted:
                update_chat_context()

    st.divider()
    st.markdown("Made with [Streamlit](https://streamlit.io) & [Gemini](https://ai.google.dev/)")

# --- Main Chat Interface ---
st.header("Chat Window")

# Display Chat History
for message in st.session_state.chat_history:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

# User Input
if prompt := st.chat_input("Ask a question about the selected PDFs...", disabled=not st.session_state.pdf_context):
    st.session_state.chat_history.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    # Get AI response
    with st.chat_message("assistant"):
        with st.spinner("Thinking..."):
            try:
                if not st.session_state.api_key_configured:
                    if "GOOGLE_API_KEY" in os.environ:
                        genai.configure(api_key=os.environ["GOOGLE_API_KEY"])
                    else:
                        st.error("API Key not configured.")
                        st.stop()

                if st.session_state.gemini_chat is None:
                    model = genai.GenerativeModel(model_name="gemini-1.5-flash")
                    system_instruction = f"""
                    You are an expert assistant. You will be given context from one or more PDF documents. 
                    Your task is to answer questions based *only* on the provided document content.
                    Do not use any external knowledge. If the answer is not found in the text, state that clearly.
                    Here is the document content:

                    {st.session_state.pdf_context}
                    """
                    st.session_state.gemini_chat = model.start_chat(history=[
                        {"role": "user", "parts": [system_instruction]},
                        {"role": "model", "parts": ["Okay, I have read the document(s). I will only use the information provided to answer your questions. I am ready."]}
                    ])
                
                response = st.session_state.gemini_chat.send_message(prompt)
                st.markdown(response.text)
                st.session_state.chat_history.append({"role": "assistant", "content": response.text})

            except Exception as e:
                error_message = f"An error occurred: {e}"
                st.error(error_message)
                st.session_state.chat_history.append({"role": "assistant", "content": error_message})

# Initial message
if not st.session_state.pdf_docs:
    st.info("Upload one or more PDFs to begin.")
elif not st.session_state.pdf_context:
    st.warning("Select at least one PDF from the sidebar to start chatting.")