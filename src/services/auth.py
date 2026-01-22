import requests
import streamlit as st
import os

class FirebaseAuth:
    def __init__(self):
        # Intentamos leer la clave de secrets (nube) o os.getenv (local)
        # We check streamlit secrets first, then environment variable
        if "FIREBASE_API_KEY" in st.secrets:
             self.api_key = st.secrets["FIREBASE_API_KEY"]
        else:
             self.api_key = os.getenv("FIREBASE_API_KEY")

    def login(self, email, password):
        """Intenta loguear al usuario con Email y Contraseña."""
        if not self.api_key:
            return {"success": False, "error": "FIREBASE_API_KEY not found in secrets or environment variables."}

        url = f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key={self.api_key}"
        payload = {
            "email": email,
            "password": password,
            "returnSecureToken": True
        }
        
        response = requests.post(url, json=payload)
        
        if response.status_code == 200:
            return {"success": True, "data": response.json()}
        else:
            error_msg = response.json().get("error", {}).get("message", "Unknown error")
            return {"success": False, "error": error_msg}

    def register_user(self, email, password):
        """Registra un nuevo usuario en Firebase."""
        if not self.api_key:
             return {"success": False, "error": "FIREBASE_API_KEY missing."}
        
        url = f"https://identitytoolkit.googleapis.com/v1/accounts:signUp?key={self.api_key}"
        payload = {
            "email": email,
            "password": password,
            "returnSecureToken": True
        }
        
        response = requests.post(url, json=payload)
        
        if response.status_code == 200:
            return {"success": True, "data": response.json()}
        else:
            error_msg = response.json().get("error", {}).get("message", "Unknown error")
            return {"success": False, "error": error_msg}

    def reset_password(self, email):
        """Envía un correo de recuperación de contraseña."""
        if not self.api_key:
            return {"success": False, "error": "FIREBASE_API_KEY not found in secrets or environment variables."}

        url = f"https://identitytoolkit.googleapis.com/v1/accounts:sendOobCode?key={self.api_key}"
        payload = {
            "requestType": "PASSWORD_RESET",
            "email": email
        }
        
        response = requests.post(url, json=payload)
        
        if response.status_code == 200:
            return {"success": True}
        else:
            error_msg = response.json().get("error", {}).get("message", "Unknown error")
            return {"success": False, "error": error_msg}
